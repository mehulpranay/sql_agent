"""
schema_profile.py  --  per-column row / distinct / null counts, and the ForeignKeys text that shows them.

Why: the agent can only choose between a plain SELECT, DISTINCT and GROUP BY if it knows whether a
column repeats. This module measures that once, on the original Spider database, and writes it
into the schema lookup:

  * every column dict gets  rows, distinct, nulls, unique, profile
        profile examples:  'PK, 34 rows'   'no repeats, 15 rows'   '85 rows, 50 distinct'
                           '85 rows, 50 distinct, 3 null'
  * the schema text shown in the prompt carries both sides of every join:
        Has_Pet.StuID (85 rows / 50 distinct) = Student.StuID (PK)

'PK' is a declared constraint. 'no repeats' is only an observation: no value repeated in the original data,
which says nothing about the test-suite variants (the prompt legend tells the model to judge from the column's meaning).
The counts come from the ORIGINAL database only. The test-suite variants contain repeated names and
NULLs that the original data does not, so this signal helps only where the original data shows it.

No heavy imports on purpose: preprocessing.py and upgrade_pickle.py both use it.
"""

import os
import sqlite3


def compute_profile(col_dicts, db_id, db_base_path):
    """Adds rows / distinct / nulls / unique / profile to every column dict, in place."""
    db_path = os.path.join(db_base_path, db_id, f'{db_id}.sqlite')
    if not os.path.isfile(db_path):
        raise FileNotFoundError(db_path)      # sqlite3.connect would silently create an empty file here
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    by_table = {}
    for col in col_dicts:
        by_table.setdefault(col['table_name'], []).append(col)

    for table, cols in by_table.items():
        exprs = ['COUNT(*)']
        for col in cols:
            c = col['column_name']
            exprs.append(f'COUNT(`{c}`)')            # non-null values
            exprs.append(f'COUNT(DISTINCT `{c}`)')   # distinct non-null values
        try:
            row = cursor.execute(f'SELECT {", ".join(exprs)} FROM `{table}`').fetchone()
        except Exception:
            row = None

        for i, col in enumerate(cols):
            if row is None:
                col.update(rows=None, distinct=None, nulls=None, unique=None, profile='N/A')
                continue
            rows, non_null, distinct = row[0], row[1 + 2 * i], row[2 + 2 * i]
            col['rows'] = rows
            col['distinct'] = distinct
            col['nulls'] = rows - non_null
            col['unique'] = non_null > 0 and distinct == non_null     # no value repeats (NULLs ignored)
            col['profile'] = profile_text(col)

    conn.close()
    return col_dicts


def profile_text(col):
    """The text search_column shows for one column."""
    if col.get('rows') is None:
        return 'N/A'
    pk = col.get('is_primary_key')
    parts = []
    if pk:
        parts.append('PK')
    elif col['unique']:
        parts.append('no repeats')
    if pk or col['unique']:
        parts.append(f"{col['rows']} rows")
    else:
        parts.append(f"{col['rows']} rows, {col['distinct']} distinct")
    if col['nulls']:
        parts.append(f"{col['nulls']} null")
    return ', '.join(parts)


def side_text(col):
    """Short description of one side of a join, e.g. 'PK', 'no repeats' or '85 rows / 50 distinct'."""
    if col is None or col.get('rows') is None:
        return ''
    if col.get('is_primary_key'):
        s = 'PK'
    elif col['unique']:
        s = 'no repeats'
    else:
        s = f"{col['rows']} rows / {col['distinct']} distinct"
    if col['nulls']:
        s += f", {col['nulls']} null"
    return f' ({s})'


def build_schema_v2(col_dicts):
    """Same 'Tables / ForeignKeys' text as preprocessing.build_schema, with the counts on both sides of each join."""
    by_name = {(c['table_name'].lower(), c['column_name'].lower()): c for c in col_dicts}

    tables = []
    fk_lines = []
    for col in col_dicts:
        if col['table_name'] not in tables:
            tables.append(col['table_name'])
        fk = col['foreign_key']
        if fk:
            ref = by_name.get((fk['ref_table'].lower(), fk['ref_column'].lower()))
            fk_lines.append(
                f"{col['table_name']}.{col['column_name']}{side_text(col)} = "
                f"{fk['ref_table']}.{fk['ref_column']}{side_text(ref)}"
            )
    return f"Tables: {', '.join(tables)}\nForeignKeys:\n" + '\n'.join(fk_lines)
