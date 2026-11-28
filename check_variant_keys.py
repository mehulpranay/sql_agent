"""
check_variant_keys.py  --  do the profile labels hold on the test-suite variants?

For each database (default: the databases of the questions in a run's official_per_question.csv), compare the
ORIGINAL sqlite file with every variant file in the same folder and report:

  1. PK violations: a declared primary key (PRAGMA table_info pk > 0) that has repeated or NULL values in a variant.
     The prompt legend says "PK: a declared primary key. Always unique." This checks that claim.
  2. 'no repeats' columns (non-PK columns with no repeated value in the original): how often do they repeat in a
     variant? This is the real risk behind the label.

Nothing is changed; files are opened read-only.

    python check_variant_keys.py --run runs_eval/v2b_1
    python check_variant_keys.py --dbs "student_transcripts_tracking|dog_kennels"
Writes key_check.csv (one row per column) in the current folder.
"""

import os
import csv
import glob
import argparse
import sqlite3
from collections import defaultdict


def q(name):
    return '"' + name.replace('"', '""') + '"'


def columns(conn):
    """{table: [(column, pk_position)]} from the sqlite file itself."""
    out = {}
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    for t in tables:
        out[t] = [(r[1], r[5]) for r in conn.execute(f'PRAGMA table_info({q(t)})')]
    return out


def stats(conn, table, cols):
    """rows, then (non_null, distinct) per column, in one query."""
    exprs = ['COUNT(*)']
    for c in cols:
        exprs += [f'COUNT({q(c)})', f'COUNT(DISTINCT {q(c)})']
    row = conn.execute(f'SELECT {", ".join(exprs)} FROM {q(table)}').fetchone()
    return row[0], [(row[1 + 2 * i], row[2 + 2 * i]) for i in range(len(cols))]


def pk_ok(conn, table, pk_cols):
    """True if the declared key is unique and has no NULLs in this file."""
    cols = ', '.join(q(c) for c in pk_cols)
    nulls = ' OR '.join(f'{q(c)} IS NULL' for c in pk_cols)
    dup = conn.execute(f'SELECT COUNT(*) FROM (SELECT 1 FROM {q(table)} GROUP BY {cols} HAVING COUNT(*) > 1)').fetchone()[0]
    nul = conn.execute(f'SELECT COUNT(*) FROM {q(table)} WHERE {nulls}').fetchone()[0]
    return dup == 0 and nul == 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run', default=os.path.join('runs_eval', 'v2b_1'))
    ap.add_argument('--eval-dir', default=r'C:\Users\mehul\Desktop\test-suite-sql-eval')
    ap.add_argument('--db', default=None, help='test-suite database folder (default: <eval-dir>/database)')
    ap.add_argument('--dbs', default=None, help='db ids separated by |  (default: the run\'s databases)')
    ap.add_argument('--out', default='key_check.csv')
    args = ap.parse_args()

    db_dir = args.db or os.path.join(args.eval_dir, 'database')
    if args.dbs:
        db_ids = [d for d in args.dbs.split('|') if d]
    else:
        with open(os.path.join(args.run, 'official_per_question.csv'), encoding='utf-8-sig') as f:
            db_ids = sorted({r['db_id'] for r in csv.DictReader(f)})

    out_rows = []
    pk_bad = defaultdict(list)          # db -> [(file, table, columns)]
    for db_id in db_ids:
        folder = os.path.join(db_dir, db_id)
        original = os.path.join(folder, f'{db_id}.sqlite')
        if not os.path.isfile(original):
            print(f'skip {db_id}: {original} not found')
            continue
        variants = [p for p in sorted(glob.glob(os.path.join(folder, '*.sqlite'))) if p != original]

        conn0 = sqlite3.connect(original)
        schema = columns(conn0)
        no_repeat = {}                   # (table, column) -> [variants where it repeats, variants checked]
        pk_tables = {}
        for t, cols in schema.items():
            pks = [c for c, p in sorted(cols, key=lambda x: x[1]) if p > 0]
            if pks:
                pk_tables[t] = pks
            rows, st = stats(conn0, t, [c for c, _ in cols])
            for (c, p), (nn, dist) in zip(cols, st):
                if p == 0 and rows >= 2 and nn > 0 and dist == nn:
                    no_repeat[(t, c)] = [0, 0]
        conn0.close()

        for v in variants:
            try:
                conn = sqlite3.connect(v)
                for t, pks in pk_tables.items():
                    try:
                        if not pk_ok(conn, t, pks):
                            pk_bad[db_id].append((os.path.basename(v), t, ','.join(pks)))
                    except sqlite3.Error:
                        pass
                for (t, c), cnt in no_repeat.items():
                    try:
                        nn, dist = conn.execute(f'SELECT COUNT({q(c)}), COUNT(DISTINCT {q(c)}) FROM {q(t)}').fetchone()
                    except sqlite3.Error:
                        continue
                    cnt[1] += 1
                    if nn != dist:
                        cnt[0] += 1
                conn.close()
            except sqlite3.Error as e:
                print(f'  {os.path.basename(v)}: {e}')

        for (t, c), (rep, n) in no_repeat.items():
            out_rows.append({'db_id': db_id, 'table': t, 'column': c, 'variants': n, 'variants_where_it_repeats': rep,
                             'repeat_rate': round(rep / n, 3) if n else ''})
        print(f'{db_id}: {len(variants)} variants, {len(pk_tables)} tables with a PK, '
              f'{len(pk_bad[db_id])} PK violations, {len(no_repeat)} "no repeats" columns')

    with open(args.out, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['db_id', 'table', 'column', 'variants', 'variants_where_it_repeats', 'repeat_rate'])
        w.writeheader()
        w.writerows(out_rows)

    print('\n' + '=' * 70)
    n_viol = sum(len(v) for v in pk_bad.values())
    print(f'PRIMARY KEYS: {n_viol} violations in {len(pk_bad)} databases')
    for db_id, items in pk_bad.items():
        for fname, t, cols in items[:3]:
            print(f'   {db_id}: {fname}  table {t}  key ({cols}) repeats or is NULL')
        if len(items) > 3:
            print(f'   {db_id}: ... and {len(items) - 3} more')

    pairs = sum(r['variants'] for r in out_rows)
    reps = sum(r['variants_where_it_repeats'] for r in out_rows)
    cols_ever = sum(1 for r in out_rows if r['variants_where_it_repeats'])
    print(f'\n"NO REPEATS" COLUMNS: {len(out_rows)} columns; {cols_ever} of them repeat in at least one variant; '
          f'{reps} of {pairs} (column, variant) pairs repeat ({reps / pairs:.1%})' if pairs else '\nno columns checked')
    worst = sorted((r for r in out_rows if r['variants_where_it_repeats']), key=lambda r: -r['repeat_rate'])[:12]
    for r in worst:
        print(f"   {r['db_id']}.{r['table']}.{r['column']}: repeats in {r['variants_where_it_repeats']}/{r['variants']} variants")
    print(f'\nwritten: {args.out}')


if __name__ == '__main__':
    main()
