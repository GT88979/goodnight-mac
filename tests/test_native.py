"""Test recovery decisions using synthetic Codex events and a local RPC stub."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import uuid
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'windows'))
import watch_remote as watch


class Stub:
    def __init__(self, thread):
        self.thread = thread
        self.started = []
        self.network = False

    def call(self, method, **params):
        if method == 'thread/loaded/list':
            return {'data': [self.thread['id']]}
        if method == 'thread/read':
            return {'thread': self.thread}
        if method == 'thread/resume':
            self.thread['status'] = {'type': 'idle'}
            return {'thread': self.thread, 'approvalPolicy': 'on-request',
                    'sandbox': {'type': 'workspaceWrite', 'networkAccess': self.network}}
        if method == 'turn/start':
            self.started.append(params)
            return {}
        raise AssertionError(method)


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        project = base / 'workspace'
        project.mkdir()
        sessions = base / 'sessions'
        sessions.mkdir()
        for p in (patch.object(watch, 'sessions', sessions),
                  patch.dict(os.environ, WINSSH_ROOTS=json.dumps([str(project)]))):
            p.start()
            self.addCleanup(p.stop)
        self.tid = str(uuid.uuid4())
        self.turn = str(uuid.uuid4())
        self.path = sessions / ('rollout-' + self.tid + '.jsonl')
        self.api = Stub({'id': self.tid, 'cwd': str(project), 'path': str(self.path),
                         'source': 'vscode', 'status': {'type': 'active', 'activeFlags': []}})
        self.add('task_started')
        self.add('context', sandbox_policy={'type': 'workspace-write'})
        self.add('item_completed', item={'type': 'UserMessage'})

    def add(self, kind, **extra):
        record = {'type': 'turn_context' if kind == 'context' else 'event_msg',
                  'payload': {'type': kind, 'turn_id': self.turn, **extra}}
        with self.path.open('a', encoding='utf8') as out:
            out.write(json.dumps(record) + '\n')

    def interrupt(self):
        snapshot = watch.observe(self.api, {})[self.tid]
        self.api.thread['status'] = {'type': 'notLoaded'}
        return snapshot

    def test_recovery_starts_one_bounded_turn(self):
        old = self.interrupt()
        self.assertEqual(watch.recover(self.api, self.tid, old), 'resumed')
        self.add('task_complete')
        self.assertEqual(watch.recover(self.api, self.tid, old), 'skipped')
        self.assertEqual(len(self.api.started), 1)
        request = self.api.started[0]
        self.assertEqual(request['approvalPolicy'], 'on-request')
        self.assertEqual(request['sandboxPolicy']['writableRoots'], [old['cwd']])
        self.assertFalse(request['sandboxPolicy']['networkAccess'])

    def test_abort_approval_and_error_skip(self):
        old = self.interrupt()
        initial = self.path.read_bytes()
        for kind in ('turn_aborted', 'exec_approval_request', 'error', 'request_user_input'):
            self.path.write_bytes(initial)
            self.add(kind)
            self.assertEqual(watch.recover(self.api, self.tid, old), 'skipped')
        self.assertFalse(self.api.started)

    def test_new_turn_missing_user_request(self):
        old = self.interrupt()
        self.turn = str(uuid.uuid4())
        self.add('task_started')
        self.assertEqual(watch.recover(self.api, self.tid, old), 'skipped')

    def test_unexpected_permissions_block_turn(self):
        old = self.interrupt()
        self.api.network = True
        self.assertEqual(watch.recover(self.api, self.tid, old), 'review')
        self.assertFalse(self.api.started)

    def test_waiting_and_child_threads_not_observed(self):
        self.api.thread['status']['activeFlags'] = ['waitingOnApproval']
        self.assertEqual(watch.observe(self.api, {}), {})
        self.api.thread['status']['activeFlags'] = []
        self.api.thread['parentThreadId'] = str(uuid.uuid4())
        self.assertEqual(watch.observe(self.api, {}), {})

    def test_readonly_not_promoted(self):
        self.path.write_bytes(b'')
        self.add('task_started')
        self.add('context', sandbox_policy={'type': 'read-only'})
        self.add('item_completed', item={'type': 'UserMessage'})
        self.assertEqual(watch.observe(self.api, {}), {})
