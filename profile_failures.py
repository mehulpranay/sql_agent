"""
profile_failures.py  --  a compact, mostly objective profile of each failed question.

For every selected question it records three kinds of facts:

  A. How the agent's answer differs from the gold answer, on the real Spider database
     (it runs both queries): column counts, row counts, and a single `shape` label.
  B. Retrieval: for every table/column the gold SQL uses, was it ever shown to the agent by a tool
     (search_column / search_value / FindShortestPath), and did the agent's final SQL use it?
        used_ok       shown and used
        ignored       shown but not used
        missed        never shown, not used
        ungrounded    used but never shown (a guess)
  C. Tool use: which tools were called, whether FindShortestPath was called, how many probes and
     errors, search_value misses, string literals the agent used that no tool ever showed it, and how
     the agent's joins differ from the gold's (tables and join keys).

It does NOT decide the cause. It gives each question a one-line trace digest so the cause can be read
quickly. It makes no API calls and changes nothing.

Usage (from the sql_agent folder; SPIDER_DB_PATH must point at the Spider `database` folder):

    python profile_failures.py --run runs_eval/baseline                 # the 69 that fail even on the original DB
    python profile_failures.py --run runs_eval/baseline --which all     # all 85 official failures
    python profile_failures.py --run runs_eval/baseline --which every   # every question in the run

Needs in <run>: results.jsonl, traces/<idx>.json, official_per_question.csv (from score_per_question.py).
Writes:         <run>/profile.csv  and  <run>/profile.jsonl

Approximations (read them before trusting a label):
  * Tables and columns are found by matching identifier words against the real schema, so a column that
    shares its name with a SQL word or with a column in another table in the same query can be over-counted.
  * Join keys are read from `a.x = b.y` conditions only (not USING, not bare column names).
  * `shape` compares values on the original database only. It does not know about the test-suite variants.
"""

import os
import re
import csv
import json
import sqlite3
import argparse
import itertools
import collections

NOT_ALIASES = {
    'where', 'on', 'join', 'inner', 'left', 'right', 'full', 'outer', 'cross', 'natural', 'group', 'order',
    'having', 'limit', 'union', 'intersect', 'except', 'using', 'as', 'select', 'from', 'and', 'or', 'not',
    'in', 'is', 'null', 'by', 'distinct', 'all', 'offset', 'between', 'like', 'exists',
}
ROW_CAP = 50000


# ----------------------------------------------------------------------------- schema and SQL text helpers

def load_schema(db_path):
    """{table_lower: [column_lower, ...]} read from the sqlite file itself."""
    conn = sqlite3.connect(f'file:{db_path}?mode=ro', uri=True)
    try:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        schema = {}
        for t in tables:
            cols = [r[1] for r in conn.execute(f'PRAGMA table_info("{t}")')]
            schema[t.lower()] = [c.lower() for c in cols]
        return schema
    finally:
        conn.close()


def strip_literals(sql):
    return re.sub(r"'(?:[^']|'')*'|\"[^\"]*\"", ' ', sql or '')


def words(sql):
    return {w.lower() for w in re.findall(r'[A-Za-z_][A-Za-z_0-9]*', strip_literals(sql))}


def tables_and_columns(sql, schema):
    ws = words(sql)
    tables = {t for t in schema if t in ws}
    cols = {(t, c) for t in tables for c in schema[t] if c in ws}
    return tables, cols


def alias_map(sql, schema):
    m = {}
    # the alias group must not swallow a SQL keyword (e.g. the JOIN in "FROM a JOIN b"), or the next table is lost
    not_alias = '|'.join(sorted(NOT_ALIASES))
    pattern = rf'\b(?:from|join)\s+([A-Za-z_]\w*)(?:\s+(?:as\s+)?(?!(?:{not_alias})\b)([A-Za-z_]\w*))?'
    for tbl, alias in re.findall(pattern, sql or '', re.I):
        t = tbl.lower()
        if t in schema:
            m[t] = t
            if alias and alias.lower() not in NOT_ALIASES:
                m[alias.lower()] = t
    return m


def join_keys(sql, schema):
    am = alias_map(sql, schema)
    keys = set()
    for a, b, c, d in re.findall(r'([A-Za-z_]\w*)\.([A-Za-z_]\w*)\s*=\s*([A-Za-z_]\w*)\.([A-Za-z_]\w*)', sql or ''):
        left, right = am.get(a.lower()), am.get(c.lower())
        if left and right:
            keys.add(frozenset({(left, b.lower()), (right, d.lower())}))
    return keys


def string_literals(sql):
    out = re.findall(r"'((?:[^']|'')*)'", sql or '')
    out += re.findall(r'"([^"]*)"', sql or '')
    return [s.replace("''", "'") for s in out if s.strip()]


# ----------------------------------------------------------------------------- executing and comparing answers

def run_sql(db_path, sql):
    conn = sqlite3.connect(f'file:{db_path}?mode=ro', uri=True)
    conn.text_factory = lambda b: b.decode('utf-8', 'replace')
    steps = {'n': 0}

    def stop():
        steps['n'] += 1
        return 1 if steps['n'] > 3000 else 0      # about a few seconds of work; then the query is abandoned

    conn.set_progress_handler(stop, 10000)
    try:
        cur = conn.execute(sql)
        n_cols = len(cur.description) if cur.description else 0
        rows = cur.fetchmany(ROW_CAP + 1)
        if len(rows) > ROW_CAP:
            raise RuntimeError('result too large')
        return n_cols, rows
    finally:
        conn.close()


def norm(v):
    if v is None:
        return ('z', 0)
    if isinstance(v, (int, float)):
        return ('n', round(float(v), 5))
    return ('s', str(v))


def col_vectors(rows, n):
    return [tuple(sorted(norm(r[j]) for r in rows)) for j in range(n)]


def distinct_vectors(rows, n):
    return [tuple(sorted({norm(r[j]) for r in rows})) for j in range(n)]


def find_mappings(g_vecs, p_vecs, limit=200):
    """All ways to map each gold column to a distinct predicted column with an equal value vector."""
    cands = [[i for i, pv in enumerate(p_vecs) if pv == gv] for gv in g_vecs]
    out = []

    def rec(j, used, cur):
        if len(out) >= limit:
            return
        if j == len(g_vecs):
            out.append(list(cur))
            return
        for i in cands[j]:
            if i not in used:
                rec(j + 1, used | {i}, cur + [i])

    rec(0, frozenset(), [])
    return out


def compare_answers(g_rows, g_nc, p_rows, p_nc, order_matters):
    res = {'gold_cols': g_nc, 'pred_cols': p_nc, 'gold_rows': len(g_rows), 'pred_rows': len(p_rows)}
    g_norm = [tuple(norm(x) for x in r) for r in g_rows]

    if g_nc == p_nc:
        gv, pv = col_vectors(g_rows, g_nc), col_vectors(p_rows, p_nc)
        for mp in find_mappings(gv, pv):
            p_norm = [tuple(norm(r[i]) for i in mp) for r in p_rows]
            if collections.Counter(g_norm) == collections.Counter(p_norm):
                res['shape'] = 'equal' if (not order_matters or g_norm == p_norm) else 'order_only'
                return res
        if len(g_rows) != len(p_rows):
            gd, pd_ = distinct_vectors(g_rows, g_nc), distinct_vectors(p_rows, p_nc)
            for mp in find_mappings(gd, pd_):
                p_set = {tuple(norm(r[i]) for i in mp) for r in p_rows}
                if set(g_norm) == p_set:
                    res['shape'] = 'duplicates_differ'
                    return res
            res['shape'] = 'row_count_differs'
            return res
        res['shape'] = 'values_differ'
        return res

    gv, pv = collections.Counter(col_vectors(g_rows, g_nc)), collections.Counter(col_vectors(p_rows, p_nc))
    if p_nc > g_nc and not (gv - pv) and len(g_rows) == len(p_rows):
        res['shape'] = 'extra_columns'
    elif p_nc < g_nc and not (pv - gv) and len(g_rows) == len(p_rows):
        res['shape'] = 'missing_columns'
    else:
        res['shape'] = 'col_count_differs_other'
    return res


# ----------------------------------------------------------------------------- reading the trace

def surfaced_columns(trace):
    seen = set()
    for step in trace or []:
        tool, obs = step.get('tool'), str(step.get('observation', ''))
        if tool == 'search_column':
            for c, t in re.findall(r"'column': '([^']*)', 'format': '[^']*', 'table': '([^']*)'", obs):
                seen.add((t.lower(), c.lower()))
        elif tool == 'search_value':
            for t, c in re.findall(r"'table': '([^']*)', 'column': '([^']*)'", obs):
                seen.add((t.lower(), c.lower()))
        elif tool == 'FindShortestPath':
            for t, c in re.findall(r'([A-Za-z_]\w*)\.([A-Za-z_]\w*)', obs):
                seen.add((t.lower(), c.lower()))
    return seen


def all_observation_text(trace):
    return ' '.join(str(s.get('observation', '')) for s in (trace or []))


def digest(trace, width=70):
    parts = []
    for s in trace or []:
        args = s.get('args') or {}
        a = args.get('sql') or args.get('query') or args.get('start') or ''
        if s.get('tool') == 'search_value':
            a = f"{args.get('query')}@{args.get('table') or '*'}.{args.get('column') or '*'}"
        parts.append(f"{s.get('tool')}({str(a)[:width]}) -> {str(s.get('observation', ''))[:width]}")
    return ' || '.join(p.replace('\n', ' ') for p in parts)


def fmt_cols(cols):
    return '; '.join(f'{t}.{c}' for t, c in sorted(cols))


# ----------------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run', default=os.path.join('runs_eval', 'baseline'))
    ap.add_argument('--db', default=os.environ.get('SPIDER_DB_PATH'), help='Spider database folder (default: $SPIDER_DB_PATH)')
    ap.add_argument('--which', default='69', choices=['69', 'all', 'every'],
                    help='69 = fail officially AND on the original DB; all = every official failure; every = whole run')
    args = ap.parse_args()
    if not args.db:
        raise SystemExit('Set SPIDER_DB_PATH or pass --db')

    results = {}
    with open(os.path.join(args.run, 'results.jsonl'), encoding='utf-8') as f:
        for line in f:
            if line.strip():
                r = json.loads(line)
                results[r['idx']] = r

    official = {}
    with open(os.path.join(args.run, 'official_per_question.csv'), encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            r = {k.strip(): (v or '').strip() for k, v in r.items()}
            official[int(r['idx'])] = (r['official_keep_distinct'] in ('1', 'True'), r['original_db_only'] in ('1', 'True'))

    def selected(i):
        passed_official, passed_original = official[i]
        if args.which == 'every':
            return True
        if args.which == 'all':
            return not passed_official
        return (not passed_official) and (not passed_original)

    ids = sorted(i for i in results if i in official and selected(i))
    print(f'{len(ids)} questions selected ({args.which})')

    rows_out = []
    schemas = {}
    for n, idx in enumerate(ids, 1):
        r = results[idx]
        db_id = r['db_id']
        db_path = os.path.join(args.db, db_id, db_id + '.sqlite')
        if db_id not in schemas:
            schemas[db_id] = load_schema(db_path)
        schema = schemas[db_id]
        gold, pred = r['gold_sql'], r['predicted_sql'] or ''

        trace_path = os.path.join(args.run, 'traces', f'{idx}.json')
        trace = json.load(open(trace_path, encoding='utf-8')).get('trace') if os.path.isfile(trace_path) else None

        # A. how the answers differ
        shape, cmp_ = 'pred_error', {}
        err = ''
        try:
            g_nc, g_rows = run_sql(db_path, gold)
        except Exception as e:
            shape, err = 'gold_error', f'gold: {e}'
        else:
            try:
                p_nc, p_rows = run_sql(db_path, pred)
                cmp_ = compare_answers(g_rows, g_nc, p_rows, p_nc, 'order by' in gold.lower())
                shape = cmp_['shape']
            except Exception as e:
                shape, err = 'pred_error', f'pred: {e}'

        # B. retrieval, judged against what the agent was actually shown
        g_tables, g_cols = tables_and_columns(gold, schema)
        p_tables, p_cols = tables_and_columns(pred, schema)
        surfaced = surfaced_columns(trace)
        state = {'used_ok': set(), 'ignored': set(), 'missed': set(), 'ungrounded': set()}
        for col in g_cols:
            shown, used = col in surfaced, col in p_cols
            state['used_ok' if shown and used else 'ignored' if shown else 'ungrounded' if used else 'missed'].add(col)

        # C. tool use, joins, literals
        tools = [s.get('tool') for s in trace or []]
        obs_text = all_observation_text(trace)
        literals = [s for s in string_literals(pred) if s not in obs_text]
        g_keys, p_keys = join_keys(gold, schema), join_keys(pred, schema)

        row = {
            'idx': idx, 'db_id': db_id, 'question': r['question'],
            'gold_sql': ' '.join(gold.split()), 'pred_sql': ' '.join(pred.split()),
            'shape': shape, 'gold_cols': cmp_.get('gold_cols'), 'pred_cols': cmp_.get('pred_cols'),
            'gold_rows': cmp_.get('gold_rows'), 'pred_rows': cmp_.get('pred_rows'), 'exec_error': err,
            'gold_cols_used_ok': fmt_cols(state['used_ok']), 'gold_cols_ignored': fmt_cols(state['ignored']),
            'gold_cols_missed': fmt_cols(state['missed']), 'gold_cols_ungrounded': fmt_cols(state['ungrounded']),
            'pred_cols_not_in_gold': fmt_cols(p_cols - g_cols),
            'tables_missing': '; '.join(sorted(g_tables - p_tables)), 'tables_extra': '; '.join(sorted(p_tables - g_tables)),
            'join_keys_gold_not_pred': len(g_keys - p_keys), 'join_keys_pred_not_gold': len(p_keys - g_keys),
            'tool_sequence': ' > '.join(t or '?' for t in tools),
            'called_find_path': 'FindShortestPath' in tools,
            'n_execute_sql': tools.count('ExecuteSQL'),
            'n_sql_errors': sum(1 for s in trace or [] if s.get('tool') == 'ExecuteSQL' and s.get('sql_status') not in ('Successful', None)),
            'n_search_value': tools.count('search_value'),
            'n_value_misses': sum(1 for s in trace or [] if s.get('tool') == 'search_value' and str(s.get('observation', '')).startswith('No matching')),
            'literals_never_shown': ' | '.join(literals),
            'turns': r.get('turns_used'), 'trace_digest': digest(trace),
        }
        rows_out.append(row)
        if n % 20 == 0:
            print(f'profiled {n}/{len(ids)}')

    cols = list(rows_out[0].keys()) if rows_out else []
    with open(os.path.join(args.run, 'profile.csv'), 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows_out)
    with open(os.path.join(args.run, 'profile.jsonl'), 'w', encoding='utf-8') as f:
        for row in rows_out:
            f.write(json.dumps(row, default=str) + '\n')

    n = len(rows_out)
    print(f'\n=== {n} questions ===')
    print('how the answers differ (on the original database):')
    for k, v in collections.Counter(r['shape'] for r in rows_out).most_common():
        print(f'   {k:<26}{v}')
    print('retrieval (questions with at least one gold column in each state):')
    for key, name in [('gold_cols_missed', 'never shown to the agent'), ('gold_cols_ignored', 'shown but not used'),
                      ('gold_cols_ungrounded', 'used but never shown')]:
        print(f'   {name:<26}{sum(1 for r in rows_out if r[key])}')
    print('tools and joins:')
    print(f'   FindShortestPath not called   {sum(1 for r in rows_out if not r["called_find_path"])}')
    print(f'   some SQL errors during run    {sum(1 for r in rows_out if r["n_sql_errors"])}')
    print(f'   search_value found nothing    {sum(1 for r in rows_out if r["n_value_misses"])}')
    print(f'   used literals never shown     {sum(1 for r in rows_out if r["literals_never_shown"])}')
    print(f'   gold table missing in answer  {sum(1 for r in rows_out if r["tables_missing"])}')
    print(f'   answer joins extra table      {sum(1 for r in rows_out if r["tables_extra"])}')
    print(f'\nwritten: {os.path.join(args.run, "profile.csv")}')


if __name__ == '__main__':
    main()
