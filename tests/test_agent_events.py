"""
Tests for the on_event hook of run_agent: a scripted model (no network) drives the real loop and the
real tools over a tiny database, and we check what the hook reports and that it changes nothing.
"""

import json
import sqlite3
from types import SimpleNamespace

import pytest

from agent_demo import run_agent
from tests.conftest import make_lookup_entry


def tool_call(name, arguments, call_id):
    return SimpleNamespace(id=call_id, function=SimpleNamespace(name=name, arguments=json.dumps(arguments)))


def reply(thought, call):
    message = SimpleNamespace(content=thought, tool_calls=[call])
    message.model_dump = lambda exclude_none=True: {
        'role': 'assistant', 'content': thought,
        'tool_calls': [{'id': call.id, 'type': 'function',
                        'function': {'name': call.function.name, 'arguments': call.function.arguments}}]}
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


class ScriptedClient:
    """Answers each model call with the next scripted reply."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        return self.replies.pop(0)


@pytest.fixture
def world(tmp_path):
    db_dir = tmp_path / 'databases' / 'shop'
    db_dir.mkdir(parents=True)
    conn = sqlite3.connect(db_dir / 'shop.sqlite')
    conn.execute('CREATE TABLE t (c0 TEXT, c1 TEXT, c2 TEXT)')
    conn.execute("INSERT INTO t VALUES ('apple', 'x', 'y')")
    conn.commit()
    conn.close()
    return {'shop': make_lookup_entry('shop')}, str(tmp_path / 'databases')


def script():
    return [
        reply('Look for the value.', tool_call('search_value', {'query': 'apple', 'table': '', 'column': ''}, 'a')),
        reply('Try a wrong column.', tool_call('ExecuteSQL', {'sql': 'SELECT nope FROM t'}, 'b')),
        reply('Fix it.', tool_call('ExecuteSQL', {'sql': 'SELECT c0 FROM t'}, 'c')),
        reply('Finished.', tool_call('Done', {}, 'd')),
    ]


def test_events_follow_every_turn(world):
    lookup, base = world
    events = []
    run = run_agent(ScriptedClient(script()), 'which fruit?', 'shop', lookup, base, on_event=events.append)

    assert [e['type'] for e in events] == ['turn', 'tool', 'result'] * 4
    assert [e['tool'] for e in events if e['type'] == 'tool'] == ['search_value', 'ExecuteSQL', 'ExecuteSQL', 'Done']
    assert [e['turn'] for e in events if e['type'] == 'turn'] == [0, 1, 2, 3]
    tool = events[1]
    assert tool['thought'] == 'Look for the value.' and tool['args']['query'] == 'apple'
    results = [e for e in events if e['type'] == 'result']
    assert [r['sql_status'] for r in results] == [None, 'Unsuccessful', 'Successful', None]
    assert results[1]['observation'].startswith('SQL Error')
    assert run['predicted_sql'] == 'SELECT c0 FROM t' and run['turns_used'] == 4


def test_the_hook_changes_nothing_about_the_run(world):
    lookup, base = world
    plain = run_agent(ScriptedClient(script()), 'which fruit?', 'shop', lookup, base)
    watched = run_agent(ScriptedClient(script()), 'which fruit?', 'shop', lookup, base, on_event=lambda e: None)
    for key in ('predicted_sql', 'sql_status', 'turns_used', 'hit_max_turns', 'hit_time_limit', 'trace'):
        assert plain[key] == watched[key]


def test_a_broken_hook_cannot_break_the_run(world):
    lookup, base = world

    def explode(event):
        raise RuntimeError('page went away')

    run = run_agent(ScriptedClient(script()), 'which fruit?', 'shop', lookup, base, on_event=explode)
    assert run['predicted_sql'] == 'SELECT c0 FROM t' and run['sql_status'] == 'Successful'


def test_a_tool_call_with_unreadable_arguments_still_reports_both_events(world):
    lookup, base = world
    bad = reply('Oops.', SimpleNamespace(id='x', function=SimpleNamespace(name='ExecuteSQL', arguments='{not json')))
    events = []
    run_agent(ScriptedClient([bad, reply('End.', tool_call('Done', {}, 'y'))]), 'q?', 'shop', lookup, base,
              on_event=events.append)
    assert [e['type'] for e in events[:3]] == ['turn', 'tool', 'result']
    assert events[1]['args'] is None and events[2]['observation'].startswith('Tool call failed')
