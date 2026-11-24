"""
score_per_question.py  --  per-question results from the official test-suite evaluator.

evaluation.py only prints totals. This script uses the same matching code (eval_exec_match from
test-suite-sql-eval) on each question and writes one row per question, so you can see exactly
which questions pass and which fail. It also records two diagnostics for failures:

  official_keep_distinct   what `evaluation.py --etype exec --keep_distinct` gives for the question (the number you reported)
  official_no_distinct     the same, but with DISTINCT ignored (the evaluator's default)
  original_db_only         the same as official_keep_distinct, but checked on the original Spider database only,
                           not on the extra test-suite variants

Usage (from anywhere; the evaluator folder is only read, never changed):

    python score_per_question.py --run runs_eval/baseline --eval-dir C:\\Users\\mehul\\Desktop\\test-suite-sql-eval

Writes <run>/official_per_question.csv
"""

import os
import sys
import csv
import json
import asyncio
import argparse


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run', default=os.path.join('runs_eval', 'baseline'), help='folder with gold.txt, pred.txt, order.txt, results.jsonl')
    ap.add_argument('--eval-dir', default=r'C:\Users\mehul\Desktop\test-suite-sql-eval', help='your test-suite-sql-eval folder')
    ap.add_argument('--db', default=None, help='test-suite database folder (default: <eval-dir>/database)')
    args = ap.parse_args()

    sys.path.insert(0, args.eval_dir)
    import exec_eval
    from exec_eval import eval_exec_match

    db_dir = args.db or os.path.join(args.eval_dir, 'database')

    def read_lines(name):
        with open(os.path.join(args.run, name), encoding='utf-8') as f:
            return [ln.rstrip('\n') for ln in f]

    gold = [ln.split('\t') for ln in read_lines('gold.txt')]      # [sql, db_id]
    pred = read_lines('pred.txt')
    order = [int(x) for x in read_lines('order.txt')]
    assert len(gold) == len(pred) == len(order), 'gold, pred and order must have the same number of lines'

    quick = {}                                    # read the .jsonl, not the .csv: the csv may have been reformatted by an editor
    with open(os.path.join(args.run, 'results.jsonl'), encoding='utf-8') as f:
        for line in f:
            if line.strip():
                r = json.loads(line)
                quick[int(r['idx'])] = bool(r['quick_match'])

    def original_only(db_path, p_str, g_str, keep_distinct):
        """Same comparison as eval_exec_match, but on one database file only."""
        p_str, g_str = exec_eval.postprocess(p_str), exec_eval.postprocess(g_str)
        if not keep_distinct:
            p_str, g_str = exec_eval.remove_distinct(p_str), exec_eval.remove_distinct(g_str)
        order_matters = 'order by' in g_str.lower()
        g_flag, g_den = asyncio.run(exec_eval.exec_on_db(db_path, g_str))
        p_flag, p_den = asyncio.run(exec_eval.exec_on_db(db_path, p_str))
        if g_flag == 'exception':
            raise RuntimeError('gold query failed on the original database')
        if p_flag == 'exception':
            return 0
        return int(exec_eval.result_eq(g_den, p_den, order_matters=order_matters))

    rows = []
    for n, ((g_sql, db_id), p_sql, idx) in enumerate(zip(gold, pred, order), 1):
        db_path = os.path.join(db_dir, db_id, db_id + '.sqlite')
        p_sql_eval = p_sql.replace('value', '1')       # evaluation.py does this to every prediction before scoring
        out = {'idx': idx, 'db_id': db_id, 'quick_match': quick.get(idx), 'error': ''}
        try:
            out['official_keep_distinct'] = eval_exec_match(db_path, p_sql_eval, g_sql, False, True, False)
            out['official_no_distinct'] = eval_exec_match(db_path, p_sql_eval, g_sql, False, False, False)
            out['original_db_only'] = original_only(db_path, p_sql_eval, g_sql, True)
        except Exception as e:
            out['error'] = f'{type(e).__name__}: {e}'[:200]
            out.setdefault('official_keep_distinct', 0)
            out.setdefault('official_no_distinct', 0)
            out.setdefault('original_db_only', 0)
        rows.append(out)
        if n % 20 == 0:
            print(f'scored {n}/{len(gold)}')

    cols = ['idx', 'db_id', 'quick_match', 'official_keep_distinct', 'official_no_distinct', 'original_db_only', 'error']
    path = os.path.join(args.run, 'official_per_question.csv')
    with open(path, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)

    n = len(rows)
    s = lambda k: sum(1 for r in rows if r[k])
    print(f'\nquestions                                   : {n}')
    print(f'official, keep_distinct (your reported mode) : {s("official_keep_distinct")}  ({s("official_keep_distinct") / n:.3f})')
    print(f'official, DISTINCT ignored                   : {s("official_no_distinct")}  ({s("official_no_distinct") / n:.3f})')
    print(f'original database only, keep_distinct        : {s("original_db_only")}  ({s("original_db_only") / n:.3f})')
    print(f'own quick check                              : {sum(1 for r in rows if r["quick_match"])}')
    print(f'rows that raised an error                    : {sum(1 for r in rows if r["error"])}')
    print(f'\nquick says yes, official keep_distinct says no : {[r["idx"] for r in rows if r["quick_match"] and not r["official_keep_distinct"]]}')
    print(f'quick says no, official keep_distinct says yes : {[r["idx"] for r in rows if not r["quick_match"] and r["official_keep_distinct"]]}')
    print(f'\nwritten: {path}')


if __name__ == '__main__':
    main()
