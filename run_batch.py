"""
run_batch.py  --  run the agent in agent_demo.py on a list of dev questions, unchanged,
and record everything needed to judge the run: the predicted SQL, turns, real token counts
from DeepSeek, cost, and the files the official test-suite evaluator needs.

It does not edit agent_demo.py. It wraps the API client so every model call's `usage`
(the token counts DeepSeek returns) is recorded.

Examples (run from the sql_agent folder, in a terminal where DEEPSEEK_API_KEY, SPIDER_DB_PATH
and, if needed, SPIDER_DEV_JSON are set):

    python run_batch.py --tag baseline --sample 20      # 20 questions, spread over the list
    python run_batch.py --tag baseline                  # every remaining question in the list

Re-running with the same --tag skips questions that are already done, so the second command
only runs the questions the first one did not.

Output goes to  runs_eval/<tag>/ :
    results.jsonl     one line per question (the source of truth, safe to resume from)
    results.csv       the same, as a table
    traces/<idx>.json the full turn-by-turn trace and every model call's token usage
    gold.txt          gold SQL <tab> db_id           (for the official evaluator, from dev.json)
    pred.txt          predicted SQL, one per line    (SELECT 1 where the agent produced nothing)
    order.txt         the dev index of each line in gold.txt / pred.txt
"""

import os
import re
import csv
import json
import time
import pickle
import argparse
import datetime as dt

import agent_demo as A

# ---------------------------------------------------------------------------
# prices (USD per 1M tokens, off-peak). Peak is exactly double. Update here if DeepSeek changes them.
# ---------------------------------------------------------------------------
PRICE_PER_M = {'hit': 0.003, 'miss': 0.15, 'out': 0.60}


def is_peak(now_utc):
    """Peak: Mon-Fri, 01:00-04:00 and 06:00-10:00 UTC. (Chinese public holidays are not modelled.)"""
    if now_utc.weekday() >= 5:
        return False
    h = now_utc.hour
    return 1 <= h < 4 or 6 <= h < 10


def call_cost(hit, miss, out, peak):
    usd = (hit * PRICE_PER_M['hit'] + miss * PRICE_PER_M['miss'] + out * PRICE_PER_M['out']) / 1e6
    return usd * (2 if peak else 1)


class UsageRecorder:
    """Looks like the OpenAI client to run_agent, but remembers each response's token usage."""

    def __init__(self, client):
        self._client = client
        self.calls = []
        self.chat = self            # so recorder.chat.completions.create(...) reaches create() below
        self.completions = self

    def reset(self):
        self.calls = []

    def create(self, **kwargs):
        resp = self._client.chat.completions.create(**kwargs)
        now = dt.datetime.now(dt.timezone.utc)
        u = resp.usage.model_dump() if getattr(resp, 'usage', None) else {}
        prompt = u.get('prompt_tokens') or 0
        out = u.get('completion_tokens') or 0
        hit = u.get('prompt_cache_hit_tokens')
        miss = u.get('prompt_cache_miss_tokens')
        cache_reported = hit is not None and miss is not None
        if not cache_reported:                 # be conservative: price everything as a cache miss
            hit, miss = 0, prompt
        peak = is_peak(now)
        self.calls.append({
            'time_utc': now.isoformat(timespec='seconds'),
            'prompt_tokens': prompt, 'cache_hit': hit, 'cache_miss': miss,
            'completion_tokens': out, 'cache_reported': cache_reported, 'peak': peak,
            'cost_usd': call_cost(hit, miss, out, peak),
        })
        return resp


def one_line(sql):
    """The evaluator reads one query per line: turn newlines and tabs into spaces (nothing else changes)."""
    return (sql or '').replace('\r', ' ').replace('\n', ' ').replace('\t', ' ').strip()


def load_ids(path):
    text = open(path, encoding='utf-8').read()
    return sorted({int(x) for x in re.findall(r'\d+', text)})


def pick_sample(ids, n):
    """n questions spread evenly over the sorted list (so they come from different databases)."""
    if n >= len(ids):
        return ids
    step = len(ids) // n
    return ids[::step][:n]


def read_done(path):
    done = {}
    if os.path.isfile(path):
        with open(path, encoding='utf-8') as f:
            for line in f:
                if line.strip():
                    row = json.loads(line)
                    done[row['idx']] = row
    return done


def write_outputs(out_dir, done, examples):
    rows = [done[i] for i in sorted(done)]

    cols = ['idx', 'db_id', 'question', 'gold_sql', 'predicted_sql', 'sql_status', 'turns_used',
            'hit_max_turns', 'hit_time_limit', 'quick_match', 'n_calls', 'prompt_tokens', 'cache_hit',
            'cache_miss', 'completion_tokens', 'cost_usd', 'seconds', 'error']
    with open(os.path.join(out_dir, 'results.csv'), 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)

    with open(os.path.join(out_dir, 'gold.txt'), 'w', encoding='utf-8', newline='\n') as g, \
         open(os.path.join(out_dir, 'pred.txt'), 'w', encoding='utf-8', newline='\n') as p, \
         open(os.path.join(out_dir, 'order.txt'), 'w', encoding='utf-8', newline='\n') as o:
        for r in rows:
            g.write(f"{one_line(examples[r['idx']]['query'])}\t{r['db_id']}\n")
            p.write((one_line(r['predicted_sql']) or 'SELECT 1') + '\n')    # a blank line would break the evaluator
            o.write(f"{r['idx']}\n")


def summarise(done):
    rows = list(done.values())
    n = len(rows)
    if not n:
        return
    tot = lambda k: sum(r[k] for r in rows)
    print('\n' + '=' * 70)
    print(f'questions done          : {n}')
    print(f'own quick check matched : {sum(1 for r in rows if r["quick_match"])} / {n}   (agent_demo.py checker, NOT the official one)')
    print(f'no SQL produced         : {sum(1 for r in rows if not r["predicted_sql"])}')
    print(f'hit the turn limit      : {sum(1 for r in rows if r["hit_max_turns"])}')
    print(f'errors in the run       : {sum(1 for r in rows if r["error"])}')
    print(f'average turns           : {tot("turns_used") / n:.1f}')
    print(f'model calls             : {tot("n_calls")}')
    print(f'tokens                  : prompt {tot("prompt_tokens")}  (cache hit {tot("cache_hit")}, miss {tot("cache_miss")})  output {tot("completion_tokens")}')
    print(f'cost (calculated)       : ${tot("cost_usd"):.4f}   average ${tot("cost_usd") / n:.4f} per question')
    print('=' * 70)


def main():
    ap = argparse.ArgumentParser(description='Run agent_demo.py on a list of dev questions and log everything.')
    ap.add_argument('--ids-file', default='failed_149.txt', help='file with the dev indices (numbers separated by | or spaces)')
    ap.add_argument('--tag', default='baseline', help='name of this experiment; output goes to runs_eval/<tag>/')
    ap.add_argument('--sample', type=int, default=None, help='run only N questions, spread evenly over the list')
    ap.add_argument('--max-cost', type=float, default=None, help='optional: stop when the calculated cost passes this many dollars')
    args = ap.parse_args()

    # create the output folder and subfolder for traces
    out_dir = os.path.join('runs_eval', args.tag)
    os.makedirs(os.path.join(out_dir, 'traces'), exist_ok=True)

    # load the dev indices, optionally pick a sample, and skip any already done
    ids = load_ids(args.ids_file)
    if args.sample:
        ids = pick_sample(ids, args.sample)

    results_path = os.path.join(out_dir, 'results.jsonl')
    done = read_done(results_path)
    todo = [i for i in ids if i not in done]
    print(f'{len(ids)} questions selected, {len(ids) - len(todo)} already done, {len(todo)} to run  ->  {out_dir}')


    now = dt.datetime.now(dt.timezone.utc)
    print(f'now (UTC): {now:%a %Y-%m-%d %H:%M}   peak pricing right now: {is_peak(now)}   model: {A.MODEL}   temperature 0')


    with open(A.SCHEMA_PKL_PATH, 'rb') as f:
        schema_lookup = pickle.load(f)
    examples = A.load_dev_examples()
    if len(examples) != 1034:
        print(f'WARNING: dev.json has {len(examples)} questions, expected 1034')

    client = UsageRecorder(A.make_client())
    spent = sum(r['cost_usd'] for r in done.values())

    for k, idx in enumerate(todo, 1):
        if args.max_cost is not None and spent >= args.max_cost:
            print(f'Stopped: calculated cost ${spent:.4f} reached the --max-cost limit.')
            break

        ex = examples[idx]
        client.reset()
        t0 = time.monotonic()
        run, error = None, None
        try:
            run = A.run_agent(client, ex['question'], ex['db_id'], schema_lookup, A.DB_BASE_PATH)
        except Exception as e:                       # one bad question must not stop the batch
            error = f'{type(e).__name__}: {e}'

        quick = False
        if run and run['predicted_sql']:
            try:
                quick = bool(A.execution_match(run['predicted_sql'], ex['query'], ex['db_id'], A.DB_BASE_PATH))
            except Exception as e:
                error = (error or '') + f' | quick check failed: {e}'

        calls = client.calls
        row = {
            'idx': idx, 'db_id': ex['db_id'], 'question': ex['question'], 'gold_sql': ex['query'],
            'predicted_sql': run['predicted_sql'] if run else None,
            'sql_status': run['sql_status'] if run else None,
            'turns_used': run['turns_used'] if run else 0,
            'hit_max_turns': run['hit_max_turns'] if run else False,
            'hit_time_limit': run['hit_time_limit'] if run else False,
            'quick_match': quick,
            'n_calls': len(calls),
            'prompt_tokens': sum(c['prompt_tokens'] for c in calls),
            'cache_hit': sum(c['cache_hit'] for c in calls),
            'cache_miss': sum(c['cache_miss'] for c in calls),
            'completion_tokens': sum(c['completion_tokens'] for c in calls),
            'cost_usd': sum(c['cost_usd'] for c in calls),
            'seconds': round(time.monotonic() - t0, 1),
            'error': error,
        }
        spent += row['cost_usd']
        done[idx] = row

        with open(results_path, 'a', encoding='utf-8') as f:          # saved as we go, so a crash loses nothing
            f.write(json.dumps(row, default=str) + '\n')
        with open(os.path.join(out_dir, 'traces', f'{idx}.json'), 'w', encoding='utf-8') as f:
            json.dump({'idx': idx, 'question': ex['question'], 'gold_sql': ex['query'],
                       'trace': run['trace'] if run else None, 'model_calls': calls, 'error': error},
                      f, indent=1, default=str)

        print(f'[{k}/{len(todo)}] idx {idx:>4} {ex["db_id"]:<22} turns {row["turns_used"]:>2}  '
              f'tokens in {row["prompt_tokens"]:>6} out {row["completion_tokens"]:>4}  '
              f'${row["cost_usd"]:.4f}  quick:{"yes" if quick else "no "}  total ${spent:.4f}'
              + (f'  ERROR {error}' if error else ''))

    write_outputs(out_dir, done, examples)
    summarise(done)

    here = os.path.abspath(out_dir)
    print('\nTo score with the official evaluator, open a terminal in your test-suite-sql-eval folder and run:\n')
    print(f'python evaluation.py --gold "{os.path.join(here, "gold.txt")}" --pred "{os.path.join(here, "pred.txt")}" '
          f'--db database --table tables.json --etype exec --keep_distinct')


if __name__ == '__main__':
    main()
