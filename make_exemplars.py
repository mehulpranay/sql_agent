"""
make_exemplars.py  --  rebuild the two few-shot exemplars for the v2 schema format.

exemplar_2 (activity_1): the agent answers the SAME question zero-shot (no exemplars) on the v2 schema,
    using the v2 pickle, the real database and the real tools. If its final SQL returns the same rows as the
    old exemplar's SQL, the whole conversation becomes the new exemplar_2. Nothing is typed by hand, so the
    schema, profile fields and observations look exactly as the agent will see them.

exemplar_1 (academic, empty tables): it cannot be re-run, so it is converted mechanically:
    every table is empty, so every FK side shows '0 rows / 0 distinct', the referenced primary keys show
    'PK', and every search_column result gets a 'profile' ('PK, 0 rows' or '0 rows, 0 distinct').

Writes a NEW file (default exemplars_new.py). Read it, then replace exemplars.py yourself.

Needs: DEEPSEEK_API_KEY, SPIDER_DB_PATH, and a v2 pickle (python upgrade_pickle.py) at SCHEMA_PKL_PATH.

    python make_exemplars.py                 # writes exemplars_new.py
    python make_exemplars.py --force         # write even if the new SQL does not match the old exemplar's
"""

import argparse
import ast
import copy
import json
import pickle
import pprint
import sys

DB_ID = 'activity_1'

# primary keys of the academic DB that exemplar_1 refers to (every referenced side of its ForeignKeys)
ACADEMIC_PKS = {('author', 'aid'), ('domain', 'did'), ('conference', 'cid'), ('journal', 'jid'),
                ('keyword', 'kid'), ('publication', 'pid'), ('organization', 'oid')}


# ----------------------------------------------------------------------------
# exemplar_1: mechanical conversion
# ----------------------------------------------------------------------------

def upgrade_exemplar_1(exemplar):
    ex = copy.deepcopy(exemplar)

    head, question = ex[0]['content'].split('\n\nQuestion: ', 1)
    lines = head.split('\n')
    start = lines.index('ForeignKeys:') + 1
    new_lines = lines[:start]
    for line in lines[start:]:
        left, right = line.split(' = ')
        r_table, r_col = right.split('.')
        right_side = 'PK' if (r_table, r_col) in ACADEMIC_PKS else '0 rows / 0 distinct'
        new_lines.append(f'{left} (0 rows / 0 distinct) = {right} ({right_side})')
    ex[0]['content'] = '\n'.join(new_lines) + '\n\nQuestion: ' + question

    for m in ex:
        if m['role'] != 'tool':
            continue
        try:
            obs = ast.literal_eval(m['content'])
        except Exception:
            continue
        if not isinstance(obs, dict):
            continue
        for entries in obs.values():
            if not isinstance(entries, list):
                continue
            for e in entries:
                if isinstance(e, dict) and 'column' in e and 'table' in e:
                    pk = (e['table'], e['column']) in ACADEMIC_PKS
                    e['profile'] = 'PK, 0 rows' if pk else '0 rows, 0 distinct'
        m['content'] = str(obs)
    return ex


# ----------------------------------------------------------------------------
# exemplar_2: clean up a real conversation
# ----------------------------------------------------------------------------

def conversation_to_exemplar(conversation, notes=None):
    """
    Drops the system message, renumbers tool call ids, keeps only the fields the exemplars use.

    The loop runs only the FIRST tool call of a message and answers the rest with 'Skipped: ...'. An exemplar
    should not show that, so extra calls and their 'Skipped' replies are dropped. The model usually repeats the
    skipped call next turn, often with no thought text; for search_value that thought is filled in from the
    call's own arguments. Every such change is appended to `notes`.
    """
    notes = notes if notes is not None else []
    ids = {}
    out = []
    for m in conversation[1:]:
        role = m['role']
        if role == 'user':
            out.append({'role': 'user', 'content': m['content']})
        elif role == 'assistant':
            calls = m.get('tool_calls') or []
            if not calls:
                raise ValueError('assistant message without a tool call; edit by hand')
            if len(calls) > 1:
                notes.append(f'dropped {len(calls) - 1} extra tool call(s) in one message (only the first was run)')
            c = calls[0]
            ids[c['id']] = f'call_{len(ids) + 1:03d}'
            name = c['function']['name']
            arguments = c['function']['arguments'] or '{}'
            content = (m.get('content') or '').strip()
            if not content and name == 'search_value':
                a = json.loads(arguments)
                where = f" in {a['table']}.{a['column']}" if a.get('table') and a.get('column') else ''
                content = f"Thought: Now let me verify the value '{a.get('query')}'{where}."
                notes.append(f'empty thought before search_value filled in: {content}')
            elif content and not content.startswith('Thought:'):
                content = 'Thought: ' + content
            out.append({'role': 'assistant', 'content': content,
                        'tool_calls': [{'id': ids[c['id']], 'type': 'function',
                                        'function': {'name': name, 'arguments': arguments}}]})
        elif role == 'tool':
            if m['tool_call_id'] not in ids:        # reply to a dropped call
                continue
            out.append({'role': 'tool', 'content': m['content'], 'tool_call_id': ids[m['tool_call_id']]})
    return out


def check_shape(exemplar):
    """Returns (blockers, warnings)."""
    blockers, warnings = [], []
    assistants = [m for m in exemplar if m['role'] == 'assistant']
    if not assistants or assistants[-1]['tool_calls'][0]['function']['name'] != 'Done':
        blockers.append('does not end with Done')
    for i, m in enumerate(assistants):
        if not m['content']:
            blockers.append(f'assistant turn {i} has an empty thought; write one by hand')
    if any('SQL Error' in m['content'] for m in exemplar if m['role'] == 'tool'):
        warnings.append('contains an SQL error (fine for teaching recovery, but check it reads well)')
    return blockers, warnings


def sql_rows(sql, ExecuteSQL, db_base_path):
    status, rows = ExecuteSQL(sql=sql, db_id=DB_ID, db_base_path=db_base_path)
    if status != 'Successful':
        raise RuntimeError(f'SQL failed: {rows}\n{sql}')
    return sorted(map(repr, rows))


def last_sql(exemplar):
    sqls = [json.loads(m['tool_calls'][0]['function']['arguments'])['sql']
            for m in exemplar if m['role'] == 'assistant'
            and m['tool_calls'][0]['function']['name'] == 'ExecuteSQL']
    return sqls[-1]


def write_file(path, ex1, ex2):
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('"""\nexemplars.py  --  the two few-shot examples shown to the agent before every question (v2 format).\n\n'
                '    exemplar_1 : academic DB (empty tables), converted mechanically by make_exemplars.py\n'
                '    exemplar_2 : activity_1, a real zero-shot run on the v2 schema, produced by make_exemplars.py\n"""\n\n')
        f.write('exemplar_1 = ' + pprint.pformat(ex1, width=110, sort_dicts=False) + '\n\n')
        f.write('exemplar_2 = ' + pprint.pformat(ex2, width=110, sort_dicts=False) + '\n')


# ----------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='exemplars_new.py')
    ap.add_argument('--force', action='store_true', help='write even if the checks fail')
    args = ap.parse_args()

    import agent_demo                                  # heavy imports only here
    from runtime_tools import ExecuteSQL, DB_BASE_PATH, SCHEMA_PKL_PATH
    from exemplars import exemplar_1 as old_1, exemplar_2 as old_2

    with open(SCHEMA_PKL_PATH, 'rb') as f:
        schema_lookup = pickle.load(f)
    if DB_ID not in schema_lookup:
        sys.exit(f'{DB_ID} is not in {SCHEMA_PKL_PATH}')
    cols = schema_lookup[DB_ID]['col_dicts']
    if not all('profile' in c for c in cols):
        sys.exit('this pickle has no column profiles; run upgrade_pickle.py first')
    if any('unique' in str(c['profile']) or 'PRIMARY KEY' in str(c['profile']) for c in cols):
        sys.exit('this pickle still has the old labels (unique / PRIMARY KEY); run upgrade_pickle.py again')

    question = old_2[0]['content'].split('Question: ', 1)[1]
    reference_sql = last_sql(old_2)
    print(f'DB: {DB_ID}\nQUESTION: {question}\n')

    # zero-shot: same code path as every other run, with both exemplars switched off
    agent_demo.exemplar_1 = []
    agent_demo.exemplar_2 = []
    run = agent_demo.run_agent(agent_demo.make_client(), question, DB_ID, schema_lookup, DB_BASE_PATH)

    blockers, warnings = [], []
    try:
        same = (sql_rows(run['predicted_sql'], ExecuteSQL, DB_BASE_PATH)
                == sql_rows(reference_sql, ExecuteSQL, DB_BASE_PATH))
    except Exception as e:
        same = False
        blockers.append(str(e))
    if not same:
        blockers.append('the final SQL does not return the same rows as the old exemplar')
    agent_demo.print_run(run, reference_sql, same)      # 'Execution match' below = same rows as the old exemplar

    notes = []
    new_2 = conversation_to_exemplar(run['conversation'], notes)
    b, w = check_shape(new_2)
    blockers += b
    warnings += w

    new_1 = upgrade_exemplar_1(old_1)

    print('\n' + '=' * 70)
    for n in notes:
        print('  changed:', n)
    for w_ in warnings:
        print('  warning:', w_)
    if blockers:
        print('PROBLEMS:')
        for p in blockers:
            print('  -', p)
        if not args.force:
            sys.exit('not written. Rerun, or use --force after reading the trace above.')
    write_file(args.out, new_1, new_2)
    print(f'wrote {args.out}. Read it, then replace exemplars.py with it.')


if __name__ == '__main__':
    main()
