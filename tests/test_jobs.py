"""All examples are synthetic. No SSH sessions, Codex calls or network requests."""
import base64
import io
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
import uuid
from unittest.mock import patch
from contextlib import redirect_stderr, redirect_stdout

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'windows'))
import run_job
import runtime

client = runpy.run_path(str(ROOT / 'client' / 'winjob'))


class Client(unittest.TestCase):
    def invoke(self, *args):
        with patch.object(sys, 'argv', ['winjob', *args]), patch('subprocess.run') as ssh, \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            ssh.return_value.returncode = 0
            self.assertEqual(client['main'](), 0)
            return ssh.call_args

    def test_utf8_request_is_only_on_stdin(self):
        secret = '整理文本 "A" $HOME\n第二行'
        sent = self.invoke('--host', 'example-box', 'run', '--folder', 'E:/Projects/demo', secret)
        self.assertNotIn(secret, ' '.join(sent.args[0]))
        self.assertIn('example-box', sent.args[0])
        self.assertIn('StrictHostKeyChecking=yes', sent.args[0])
        payload = json.loads(base64.b64decode(sent.kwargs['input']))
        self.assertEqual(payload['prompt'], secret)
        self.assertNotIn('host', payload)
        self.assertNotIn('worker', payload)
        self.assertRegex(payload['id'], r'^\d{8}-\d{6}-[0-9a-f]{6}$')

    def test_rejects_unsafe_input_before_ssh(self):
        for args in [('status', '../bad'), ('run', '--project', 'NUL', 'hello'),
                     ('run', '--project', 'x/y', 'hello'), ('run', '  '),
                     ('--host=-invalid', 'list')]:
            with self.subTest(args=args), self.assertRaises(SystemExit):
                self.invoke(*args)


class Jobs(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name).resolve()
        self.project = self.root / 'projects' / 'demo'
        self.project.mkdir(parents=True)
        self.folder = self.root / 'job'
        self.folder.mkdir()
        self.state = self.folder / 'state.txt'
        self.state.write_text('queued')
        (self.folder / 'project.txt').write_text(str(self.project), encoding='utf8')
        (self.folder / 'prompt.txt').write_text('First request', encoding='utf8')
        self.event = self.folder / 'events-01.jsonl'
        self.tid = str(uuid.uuid4())
        env = patch.dict(os.environ, WINSSH_ROOTS=json.dumps([str(self.project.parent)]))
        env.start()
        self.addCleanup(env.stop)

    def checkpoint(self, n=1, session=None):
        (self.folder / 'checkpoint.json').write_text(json.dumps({'attempt': n, 'session': session}))
        self.state.write_text('running')

    def run_fake(self, answer='OK'):
        def launch(cmd, **kwargs):
            self.cmd = cmd
            self.assertEqual(kwargs['cwd'], self.project)
            kwargs['stdout'].write((json.dumps(dict(type='thread.started', thread_id=self.tid))
                                    + '\n{"type":"turn.completed"}\n').encode())
            (self.folder / 'result.txt').write_text(answer)
            return type('Completed', (), {'stdin': io.BytesIO(), 'poll': lambda self: 0, 'returncode': 0})()
        with patch.object(run_job, 'connected', return_value=True), \
                patch.object(run_job.sp, 'Popen', side_effect=launch) as child:
            run_job.run(self.folder, Path(sys.executable))
            return child.call_count

    def test_exact_id_resume_from_interrupted_event_log(self):
        self.checkpoint()
        self.event.write_text(json.dumps(dict(type='thread.started', thread_id=self.tid)) + '\n{"t')
        self.assertEqual(self.run_fake(), 1)
        self.assertEqual(self.cmd[-3:], ['resume', self.tid, '-'])
        self.assertIn('workspace-write', self.cmd)
        self.assertEqual(self.state.read_text(), 'done')
        self.assertEqual(self.run_fake(), 0)

    def test_new_job_saves_session(self):
        self.assertEqual(self.run_fake(), 1)
        self.assertNotIn('resume', self.cmd)
        self.assertEqual(json.loads((self.folder / 'checkpoint.json').read_text())['session'], self.tid)

    def test_missing_session_and_limit_are_not_replayed(self):
        for attempt, sid in [(1, None), (4, self.tid)]:
            self.checkpoint(attempt, sid)
            self.assertEqual(self.run_fake(), 0)
            self.assertEqual(self.state.read_text(), 'needs-review')

    def test_partial_result_not_treated_as_success(self):
        self.checkpoint(1, self.tid)
        (self.folder / 'result.txt').write_text('Partial')
        self.assertEqual(self.run_fake(), 0)
        self.assertEqual(self.state.read_text(), 'needs-review')

    def test_stop_and_failure_are_terminal(self):
        self.state.write_text('failed: see log')
        self.assertEqual(self.run_fake(), 0)
        self.checkpoint(1, self.tid)
        (self.folder / 'stopped').touch()
        self.assertEqual(self.run_fake(), 0)

    def test_requested_review(self):
        self.assertEqual(self.run_fake('NEEDS_REVIEW missing data'), 1)
        self.assertEqual(self.state.read_text(), 'needs-review')

    def test_sibling_prefix_is_not_inside_project(self):
        outside = self.root / 'projects-other'
        outside.mkdir()
        self.assertFalse(runtime.allowed_project(outside))
        self.assertFalse(runtime.allowed_project(self.project / '..'))
        self.assertTrue(runtime.allowed_project(self.project))
