"""
variant_diff.py  --  why does a prediction pass on the original database but fail on a test-suite variant?

For each selected question it runs the gold SQL and the agent's SQL on every .sqlite file in the
question's database folder (the original plus the extra test-suite variants), using the evaluator's
own matching code, and prints the first variants where they disagree: row counts, the rows only
gold returns, the rows only the agent returns, and a heuristic hint.

Nothing is changed. Gold and agent SQL are processed exactly as score_per_question.py does:
postprocess(), the word "value" -> "1" in the prediction, DISTINCT kept, order matters only if gold has ORDER BY.

Default selection: questions with original_db_only = 1 and official_keep_distinct = 0 in
<run>/official_per_question.csv (the "variant-only" failures).

Usage:
    python variant_diff.py --run runs_eval/baseline --eval-dir C:\\Users\\mehul\\Desktop\\test-suite-sql-eval
    python variant_diff.py --run runs_eval/baseline --ids "90|505|901"        # pick questions yourself
    python variant_diff.py --run runs_eval/baseline --show 3 --rows 8         # more variants / rows per question

Writes <run>/variant_diff.csv and <run>/variant_diff.txt

The hint is a guess from the rows, not a proof:
    pred_error / timeout       the agent's SQL failed on that variant
    column_count_differs       different number of columns
    duplicates_differ          same distinct rows, different counts (a bag/set or DISTINCT difference)
    order_only                 same rows, different order, and gold has ORDER BY
    values_differ + NULL       the differing rows contain NULL
    values_differ + NOT IN ... the agent used NOT IN and got nothing back (a NULL in the subquery makes NOT IN return no rows)
    values_differ + tie        gold has ORDER BY ... LIMIT and both return the same number of rows (possible tie)
    values_differ              different rows (a different key, join, filter or boundary)
"""

import os
import re
import sys
import csv
import asyncio
import argparse
from collections import Counter


def parse_ids(text):
    return [int(x) for x in re.split(r'[|,\s]+', text.strip()) if x]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run', default=os.path.join('runs_eval', 'baseline'))
    ap.add_argument('--eval-dir', default=r'C:\Users\mehul\Desktop\test-suite-sql-eval')
    ap.add_argument('--db', default=None, help='test-suite database folder (default: <eval-dir>/database)')
    ap.add_argument('--ids', default=None, help='question indices separated by | , or spaces (default: the variant-only failures)')
    ap.add_argument('--show', type=int, default=2, help='how many failing variants to print per question (default 2)')
    ap.add_argument('--rows', type=int, default=5, help='how many differing rows to print per side (default 5)')
    args = ap.parse_args()

    sys.path.insert(0, args.eval_dir)
    import exec_eval
    db_dir = args.db or os.path.join(args.eval_dir, 'database')

    def read_lines(name):
        with open(os.path.join(args.run, name), encoding='utf-8') as f:
            return [ln.rstrip('\n') for ln in f]

    gold = [ln.split('\t') for ln in read_lines('gold.txt')]
    pred = read_lines('pred.txt')
    order = [int(x) for x in read_lines('order.txt')]
    assert len(gold) == len(pred) == len(order), 'gold, pred and order must have the same number of lines'
    by_idx = {idx: (g[0], g[1], p) for idx, g, p in zip(order, gold, pred)}

    if args.ids:
        ids = parse_ids(args.ids)
    else:
        path = os.path.join(args.run, 'official_per_question.csv')
        if not os.path.exists(path):
            sys.exit(f'{path} not found. Run score_per_question.py first, or pass --ids.')
        with open(path, encoding='utf-8-sig') as f:
            sc = list(csv.DictReader(f))
        ids = [int(r['idx']) for r in sc
               if str(r['original_db_only']).strip() in ('1', '1.0', 'True') and str(r['official_keep_distinct']).strip() in ('0', '0.0', 'False')]
        print(f'variant-only failures selected from official_per_question.csv: {len(ids)}')
    missing = [i for i in ids if i not in by_idx]
    if missing:
        sys.exit(f'these indices are not in this run: {missing}')

    def run(db_path, sql):
        flag, out = asyncio.run(exec_eval.exec_on_db(db_path, sql))
        return flag, out

    def key(row):                       # column-order-insensitive row key, for display only
        return tuple(sorted(repr(v) for v in row))

    def fmt_row(row, width=70):
        s = repr(tuple(row))
        return s if len(s) <= width else s[:width] + '...'

    out_rows, report = [], []

    def emit(line=''):
        print(line)
        report.append(line)

    for idx in ids:
        g_sql, db_id, p_sql = by_idx[idx]
        g_eval = exec_eval.postprocess(g_sql)
        p_eval = exec_eval.postprocess(p_sql.replace('value', '1'))
        order_matters = 'order by' in g_eval.lower()
        folder = os.path.join(db_dir, db_id)
        files = sorted(b for b in os.listdir(folder) if '.sqlite' in b)
        files.sort(key=lambda b: (b != db_id + '.sqlite', b))          # original first
        emit('=' * 100)
        emit(f'[{idx}] {db_id}   ({len(files)} database files)')
        emit(f'  gold: {" ".join(g_sql.split())}')
        emit(f'  pred: {" ".join(p_sql.split())}')

        fails, orig_info = [], ''
        for n, fname in enumerate(files):
            path = os.path.join(folder, fname)
            gf, gd = run(path, g_eval)
            pf, pd_ = run(path, p_eval)
            if gf == 'exception':
                emit(f'  ! gold failed on {fname}: {gd}')
                continue
            if n == 0:
                orig_info = f'original: gold {len(gd)} rows, pred {len(pd_) if pf != "exception" else "error"} rows'
            if pf == 'exception':
                fails.append((fname, 'timeout' if pd_ is TimeoutError else 'pred_error', gd, None, str(pd_)[:120]))
                continue
            if exec_eval.result_eq(gd, pd_, order_matters=order_matters):
                continue
            fails.append((fname, None, gd, pd_, ''))

        trivial = ''
        if orig_info:
            m = re.match(r'original: gold (\d+) rows, pred (\d+) rows', orig_info)
            if m and m.group(1) == '0' and m.group(2) == '0':
                trivial = '  <- both EMPTY on the original: the pass there is trivial'
            elif m and m.group(1) == m.group(2) == '1':
                trivial = '  <- single-row result on the original (a pass can be luck)'
        emit(f'  {orig_info}{trivial}')
        emit(f'  fails on {len(fails)} of {len(files)} database files' + (f': {", ".join(f[0] for f in fails[:6])}{" ..." if len(fails) > 6 else ""}' if fails else ''))
        if not fails:
            emit('  (no failing variant: this question passes everywhere with the settings used here)')
            out_rows.append({'idx': idx, 'db_id': db_id, 'n_files': len(files), 'n_fail': 0, 'hint': 'passes_here', 'first_fail_file': '',
                             'gold_rows': '', 'pred_rows': '', 'only_in_gold': '', 'only_in_pred': '', 'original': orig_info,
                             'gold_sql': ' '.join(g_sql.split()), 'pred_sql': ' '.join(p_sql.split())})
            continue

        first_hint = ''
        for k, (fname, err, gd, pd_, msg) in enumerate(fails[:args.show]):
            emit(f'  -- {fname}')
            if err:
                hint = err
                emit(f'     agent SQL failed: {msg}')
                g_only, p_only = [], []
            else:
                gc = len(gd[0]) if gd else None
                pc = len(pd_[0]) if pd_ else None
                emit(f'     gold {len(gd)} rows x {gc if gc is not None else "-"} cols, pred {len(pd_)} rows x {pc if pc is not None else "-"} cols')
                gk = [key(r) for r in gd]
                pk = [key(r) for r in pd_]
                if gc is not None and pc is not None and gc != pc:
                    hint = 'column_count_differs'
                    g_only = [fmt_row(r) for r in gd[:args.rows]]
                    p_only = [fmt_row(r) for r in pd_[:args.rows]]
                    g_label, p_label = 'gold first rows', 'pred first rows'
                else:
                    cg, cp = Counter(gk), Counter(pk)
                    g_extra, p_extra = cg - cp, cp - cg
                    by_key_g, by_key_p = {}, {}
                    for r, kk in zip(gd, gk):
                        by_key_g.setdefault(kk, r)
                    for r, kk in zip(pd_, pk):
                        by_key_p.setdefault(kk, r)
                    g_only = [f'{fmt_row(by_key_g[kk])}  x{c}' for kk, c in list(g_extra.items())[:args.rows]]
                    p_only = [f'{fmt_row(by_key_p[kk])}  x{c}' for kk, c in list(p_extra.items())[:args.rows]]
                    g_label, p_label = 'only in gold (x = how many more times)', 'only in pred'
                    if not g_extra and not p_extra:
                        hint = 'order_only' if order_matters else 'column_alignment'
                    elif set(cg) == set(cp):
                        hint = 'duplicates_differ'
                    else:
                        if not pd_ and gd and re.search(r'\bnot\s+in\b', p_eval.lower()):
                            hint = 'values_differ + NOT IN returned nothing (NULL in the subquery?)'
                            has_null = None
                        else:
                            has_null = any(v is None for r in list(g_extra) + list(p_extra) for v in
                                           (by_key_g.get(r) or by_key_p.get(r) or ()))
                        if has_null is None:
                            pass
                        elif has_null:
                            hint = 'values_differ + NULL'
                        elif order_matters and 'limit' in g_eval.lower() and len(gd) == len(pd_):
                            hint = 'values_differ + tie'
                        else:
                            hint = 'values_differ'
                emit(f'     hint: {hint}')
                emit(f'     {g_label}:')
                for s in g_only:
                    emit(f'        {s}')
                emit(f'     {p_label}:')
                for s in p_only:
                    emit(f'        {s}')
            if k == 0:
                first_hint = hint
                out_rows.append({'idx': idx, 'db_id': db_id, 'n_files': len(files), 'n_fail': len(fails), 'hint': hint,
                                 'first_fail_file': fname, 'gold_rows': '' if err else len(gd), 'pred_rows': '' if err else len(pd_),
                                 'only_in_gold': ' || '.join(g_only), 'only_in_pred': ' || '.join(p_only), 'original': orig_info + trivial.strip(),
                                 'gold_sql': ' '.join(g_sql.split()), 'pred_sql': ' '.join(p_sql.split())})

    emit('=' * 100)
    emit('hints: ' + ', '.join(f'{h} {c}' for h, c in Counter(r['hint'] for r in out_rows).most_common()))

    cols = ['idx', 'db_id', 'n_files', 'n_fail', 'hint', 'first_fail_file', 'gold_rows', 'pred_rows', 'only_in_gold', 'only_in_pred',
            'original', 'gold_sql', 'pred_sql']
    csv_path = os.path.join(args.run, 'variant_diff.csv')
    with open(csv_path, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(out_rows)
    txt_path = os.path.join(args.run, 'variant_diff.txt')
    with open(txt_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(report) + '\n')
    print(f'\nwritten: {csv_path}\n         {txt_path}')


if __name__ == '__main__':
    main()
