"""
upgrade_pickle.py  --  add the v2 column profile and the annotated ForeignKeys text to an EXISTING schema pickle.

It does not touch embeddings, graphs or anything else, and needs no network and no embedding model.
Only these change, for every database:
    each column dict gets  rows, distinct, nulls, unique, profile
    schema_lookup[db_id]['schema'] is rebuilt with the counts on both sides of every foreign key

Usage (Git Bash, from the sql_agent folder; SPIDER_DB_PATH must point to Spider's `database` folder):

    python upgrade_pickle.py

By default it reads and overwrites spider_schema_lookup.pkl (or $SCHEMA_PKL_PATH). It refuses to overwrite
unless a backup named spider_schema_lookup_v1.pkl sits next to it (use --force to skip that check).
Use --dst to write to a different file instead.
"""

import os
import sys
import pickle
import argparse

from schema_profile import compute_profile, build_schema_v2

DEFAULT_DB = os.environ.get('SPIDER_DB_PATH', '/kaggle/input/datasets/jeromeblanchet/yale-universitys-spider-10-nlp-dataset/spider/database')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', default=os.environ.get('SCHEMA_PKL_PATH', 'spider_schema_lookup.pkl'))
    ap.add_argument('--dst', default=None, help='default: overwrite --src')
    ap.add_argument('--db', default=DEFAULT_DB, help="Spider's database folder (default: $SPIDER_DB_PATH)")
    ap.add_argument('--force', action='store_true', help='overwrite without a spider_schema_lookup_v1.pkl backup next to it')
    args = ap.parse_args()
    dst = args.dst or args.src

    if not os.path.isdir(args.db):
        sys.exit(f"Spider database folder not found: {args.db}\nSet SPIDER_DB_PATH or pass --db.")
    if not os.path.isfile(args.src):
        sys.exit(f'{args.src} not found')
    if os.path.abspath(dst) == os.path.abspath(args.src) and not args.force:
        backup = os.path.join(os.path.dirname(os.path.abspath(args.src)), 'spider_schema_lookup_v1.pkl')
        if not os.path.isfile(backup):
            sys.exit(f'No backup at {backup}. Copy the current pickle there first, or use --dst / --force.')

    with open(args.src, 'rb') as f:
        schema_lookup = pickle.load(f)

    failed = []
    for i, (db_id, entry) in enumerate(schema_lookup.items(), 1):
        col_dicts = entry['col_dicts']
        try:
            compute_profile(col_dicts, db_id, args.db)
        except Exception as e:                      # e.g. database file missing
            failed.append((db_id, f'{type(e).__name__}: {e}'))
            continue
        entry['schema'] = build_schema_v2(col_dicts)
        if i % 40 == 0:
            print(f'{i}/{len(schema_lookup)}')

    if failed:
        print(f'\n{len(failed)} databases could not be profiled and were left unchanged:')
        for db_id, msg in failed[:10]:
            print(f'  {db_id}: {msg}')
        if len(failed) == len(schema_lookup):
            sys.exit('nothing was profiled; not writing anything')

    tmp = dst + '.tmp'
    with open(tmp, 'wb') as f:
        pickle.dump(schema_lookup, f)
    os.replace(tmp, dst)

    n_cols = sum(len(e['col_dicts']) for e in schema_lookup.values())
    n_na = sum(1 for e in schema_lookup.values() for c in e['col_dicts'] if c.get('profile') in (None, 'N/A'))
    print(f'\nwrote {dst}: {len(schema_lookup) - len(failed)} databases profiled, {n_cols} columns, {n_na} without a profile')
    for db_id, table in (('pets_1', 'Has_Pet'), ('car_1', 'car_makers')):
        if db_id in schema_lookup:
            print(f'\n--- {db_id} schema as the agent will see it')
            print(schema_lookup[db_id]['schema'])
            for c in schema_lookup[db_id]['col_dicts']:
                if c['table_name'] == table:
                    print(f"    {c['table_name']}.{c['column_name']}: {c.get('profile')}")


if __name__ == '__main__':
    main()
