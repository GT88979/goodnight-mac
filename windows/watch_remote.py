"""Resume only observed, still-unfinished SSH turns on the next Windows boot."""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
from runtime import allowed_project, connected, persist

directory = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'CodexWinSSH'
snapshot = directory / 'active-ssh.json'
sessions = (Path.home() / '.codex' / 'sessions').resolve()
recovery_text = (
    'Windows restarted during the last turn. Continue the original request in this conversation. '
    'Honor user restrictions on tools and files. If relevant, check outputs, logs and checkpoints. '
    'Preserve completed work. Do not repeat destructive operations, external actions or expensive '
    'steps without evidence they are unfinished and safe. If uncertain, ask the user first. '
    'Stay inside this project. This is a non-interactive Windows session. PowerShell may be unavailable.'
)


def log(message):
    with (directory / 'recovery.log').open('a', encoding='utf8') as out:
        print(time.strftime('%Y-%m-%d %H:%M:%S'), message, file=out)


def save(data):
    persist(snapshot, json.dumps(data))


class Pipe:
    """Adapt Codex's own proxy to websocket-client without listening on a network port."""
    def __init__(self, cli, sock=None):
        import websocket

        cmd = [cli, 'app-server', 'proxy']
        if sock:
            cmd.extend(['--sock', sock])
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL)
        self.ws = websocket.WebSocket()
        self.seq = 0
        self.busy = None
        try:
            self.busy = time.monotonic()
            threading.Thread(target=self.guard, daemon=True).start()
            self.ws.connect('ws://codex-app-server/rpc', socket=self)
            self.call('initialize', clientInfo={'name': 'winjob_watch', 'version': '1.0.0'},
                      capabilities={'experimentalApi': True})
            self.ws.send('{"method":"initialized"}')
        except Exception:
            self.close()
            raise

    def guard(self):
        while self.p.poll() is None:
            since = self.busy
            if since and time.monotonic() - since > 45:
                self.p.kill()
                return
            time.sleep(3)

    def gettimeout(self):
        return None

    def send(self, data):
        n = self.p.stdin.write(data)
        self.p.stdin.flush()
        return n

    def recv(self, n):
        return self.p.stdout.read1(n)

    def close(self):
        if self.p.poll() is None:
            self.p.terminate()
        self.p.wait(timeout=4)

    def call(self, method, **params):
        self.busy = time.monotonic()
        self.seq += 1
        self.ws.send(json.dumps(dict(method=method, id=self.seq, params=params)))
        while True:
            packet = json.loads(self.ws.recv())
            if packet.get('id') != self.seq or 'method' in packet:
                continue
            self.busy = None
            if 'error' in packet:
                raise ValueError(method)
            return packet['result']


def project(t):
    path = Path(t.get('cwd') or '')
    return (t.get('source') == 'vscode' and not t.get('ephemeral')
            and not t.get('parentThreadId') and not t.get('attachedToThreadId')
            and allowed_project(path))


def latest_start(t):
    """Fail closed when the rollout has an abort, completion, error or no start marker."""
    raw = t.get('path') or ''
    if raw.startswith('\\\\?\\') and raw[5:7] == ':\\':
        raw = raw[4:]
    path = Path(raw).resolve()
    if not path.is_relative_to(sessions) or not path.name.endswith(t['id'] + '.jsonl'):
        return None
    with path.open('rb') as f:
        f.seek(max(0, path.stat().st_size - 8 * 1024 * 1024))
        lines = f.read().splitlines()
    user_turn = context_turn = None
    for line in reversed(lines):
        prefix = line[:150]
        if b'"event_msg"' not in prefix and b'"turn_context"' not in prefix:
            continue
        row = json.loads(line)
        payload = row['payload']
        if row['type'] == 'turn_context':
            policy = (payload.get('sandbox_policy') or {}).get('type')
            if policy in ('workspace-write', 'danger-full-access'):
                context_turn = payload.get('turn_id')
            continue
        kind = payload.get('type')
        if kind == 'item_completed' and payload.get('item', {}).get('type') == 'UserMessage':
            user_turn = payload.get('turn_id')
        if kind in ('turn_aborted', 'task_complete', 'turn_complete', 'error',
                    'request_user_input', 'exec_approval_request', 'apply_patch_approval_request'):
            return None
        if kind == 'task_started':
            if user_turn and user_turn == context_turn == payload.get('turn_id'):
                return str(uuid.UUID(user_turn))
            return None
    return None


def observe(api, cache):
    active = {}
    loaded = api.call('thread/loaded/list', limit=100)['data']
    for tid in loaded:
        old = cache.get(tid)
        try:
            if old and old[0].stat().st_mtime_ns == old[1] and time.monotonic() < old[2]:
                continue
            t = api.call('thread/read', threadId=tid, includeTurns=False)['thread']
            status = t['status']
            if status['type'] != 'active':
                if t.get('path'):
                    path = Path(t['path'])
                    cache[tid] = (path, path.stat().st_mtime_ns, time.monotonic() + 90)
                continue
            cache.pop(tid, None)
            if not project(t) or status.get('activeFlags'):
                continue
            turn = latest_start(t)
            if turn:
                active[tid] = {'turn': turn, 'cwd': t['cwd']}
        except (ValueError, OSError, KeyError):
            cache.pop(tid, None)
    return active


def recover(api, tid, old):
    tid = str(uuid.UUID(tid))
    t = api.call('thread/read', threadId=tid, includeTurns=False)['thread']
    if (not project(t) or t['cwd'] != old['cwd'] or t['status']['type'] not in ('idle', 'notLoaded')
            or latest_start(t) != old['turn'] or not old['turn']):
        return 'skipped'
    cwd = t['cwd']
    r = api.call('thread/resume', threadId=tid, cwd=cwd, sandbox='workspace-write',
                 approvalPolicy='on-request')
    if (r['thread']['id'] != tid or r['sandbox']['type'] != 'workspaceWrite'
            or r['approvalPolicy'] != 'on-request' or r['sandbox'].get('networkAccess')
            or latest_start(t) != old['turn']):
        return 'review'
    current = api.call('thread/read', threadId=tid, includeTurns=False)['thread']
    if current['status']['type'] != 'idle' or latest_start(current) != old['turn']:
        return 'skipped'
    api.call('turn/start', threadId=tid, cwd=cwd, approvalPolicy='on-request',
             sandboxPolicy={'type': 'workspaceWrite', 'networkAccess': False, 'writableRoots': [cwd]},
             input=[{'type': 'text', 'text': recovery_text}])
    return 'resumed'


def main(cli, boot):
    previous = json.loads(snapshot.read_text()) if snapshot.exists() else {}
    pending = previous.get('active', {}) if previous.get('boot') != boot else {}
    log('started; pending=%d' % len(pending))
    api = None
    cache = {}
    last = None
    failures = 0
    while True:
        try:
            if not api:
                api = Pipe(cli)
                log('connected')
            if pending:
                if not connected():
                    time.sleep(30)
                    continue
                # Consume the previous boot's claim before starting even one new turn.
                save({'boot': boot, 'active': {}})
                tasks, pending = pending, {}
                for tid, old in tasks.items():
                    try:
                        log(tid + ' ' + recover(api, tid, old))
                    except Exception as exc:
                        log(tid + ' review ' + type(exc).__name__)
            active = observe(api, cache)
            if last != active:
                save({'boot': boot, 'active': active})
                log('observed=%d' % len(active))
                last = active
            failures = 0
            time.sleep(12)
        except Exception as exc:
            if not failures or failures % 60 == 0:
                log('waiting ' + type(exc).__name__)
            failures += 1
            if api:
                api.close()
                api = None
            if failures > 60:
                raise
            time.sleep(15)


if __name__ == '__main__':
    main(*sys.argv[1:])
