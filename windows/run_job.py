"""Run a single durable Codex job. Scheduler limits instances, lock covers stale workers."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import time
import uuid

# -I omits both the current working directory and the script directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from runtime import allowed_project, connected, persist


def read_events(path):
    """Recover the exact session and terminal event even if the last line was torn."""
    thread, terminal = None, None
    if path.is_file():
        with path.open('rb') as f:
            for line in f:
                try:
                    data = json.loads(line)
                    if data['type'] == 'thread.started':
                        thread = str(uuid.UUID(data['thread_id']))
                    elif data['type'] in ('turn.completed', 'turn.failed'):
                        terminal = data['type']
                except (KeyError, TypeError, ValueError, AttributeError):
                    continue
    return thread, terminal


def run(folder: Path, cli: Path):
    state = folder / 'state.txt'
    progress = folder / 'checkpoint.json'
    stop = folder / 'stopped'
    result = folder / 'result.txt'
    log = folder / 'log.txt'

    def record(message):
        with log.open('a', encoding='utf-8') as f:
            print(time.strftime('%Y-%m-%d %H:%M:%S'), message, file=f)

    def status(value):
        persist(state, 'stopped' if stop.exists() else value)

    def event_stream(n):
        return folder / ('events-%02d.jsonl' % n)

    if stop.exists() or state.read_text() not in ('queued', 'waiting', 'running'):
        return
    project = Path((folder / 'project.txt').read_text(encoding='utf-8'))
    if not allowed_project(project) or not cli.is_file():
        raise RuntimeError('Check project roots and Codex installation')
    ck = json.loads(progress.read_text()) if progress.exists() else {'attempt': 0}
    n = ck['attempt']
    recorded, terminal = read_events(event_stream(n))
    saved = ck.get('session')
    if recorded and saved and recorded != saved:
        status('needs-review')
        record('Conflicting session IDs. No automatic restart.')
        return
    if terminal or (result.exists() and result.stat().st_size):
        ok = (terminal == 'turn.completed' and result.exists() and result.stat().st_size
              and not result.read_text(encoding='utf-8-sig').lstrip().startswith('NEEDS_REVIEW'))
        status('done' if ok else 'needs-review')
        return
    thread = recorded or saved
    if n and (not thread or n >= 4):
        status('needs-review')
        record('No reliable session id or retry limit reached. Review the saved files.')
        return
    if thread:
        thread = str(uuid.UUID(thread))
    status('waiting')
    record('Checking model connectivity before startup')
    env = os.environ.copy()
    while not stop.exists():
        if connected():
            break
        for _ in range(30):
            if stop.exists():
                return
            time.sleep(1)
    if stop.exists():
        return
    cmd = [str(cli)]
    if os.environ.get('WINJOB_SESSION_ID') == '0':
        cmd.extend(['-c', 'windows.sandbox=mxc'])
    cmd += ['exec', '--sandbox', 'workspace-write',
           '--skip-git-repo-check', '--color', 'never', '--json', '-o', str(result)]
    marker = 'WINJOB-' + folder.name + '.md'
    instructions = (
        'This is a background job on Windows. PowerShell may be unavailable after a reboot. '
        'Use the available file tools for file edits. For multistep jobs keep a short checkpoint in '
        + marker + ' in the project directory unless the task forbids such files. '
        'Record verified outputs and the next unfinished step. Never record credentials. '
        'Stay inside the project. Do not change permissions or publish anything. '
        'If completion cannot be verified or requires approval, start your final reply with NEEDS_REVIEW. ')
    if thread:
        cmd.extend(['resume', thread])
        instructions += (
            'The previous execution was interrupted. Continue the original request in this session. '
            'First verify the saved checkpoint, existing files and logs. Preserve finished steps, '
            'resume from the latest valid application checkpoint. Do not repeat external, destructive, '
            'expensive or non-idempotent actions. If uncertain, stop with NEEDS_REVIEW. ')
    else:
        instructions += '\nUser request:\n' + (folder / 'prompt.txt').read_text(encoding='utf-8')
    cmd.append('-')
    n += 1
    ck = {'attempt': n, 'session': thread}
    persist(progress, json.dumps(ck))
    status('running')
    record('Attempt %d, %s' % (n, 'resume ' + thread if thread else 'new session'))
    if stop.exists():
        return
    with event_stream(n).open('xb', buffering=0) as events, log.open('ab', buffering=0) as errors:
        child = sp.Popen(cmd, cwd=project, env=env, stdin=sp.PIPE, stdout=events, stderr=errors)
        try:
            child.stdin.write(instructions.encode('utf-8'))
            child.stdin.close()
            while child.poll() is None:
                if stop.exists():
                    sp.run([str(Path(os.environ['SystemRoot']) / 'System32' / 'taskkill.exe'), '/T', '/F', '/PID', str(child.pid)], capture_output=True)
                    child.wait(timeout=5)
                    return
                if not ck['session']:
                    ck['session'], _ = read_events(event_stream(n))
                    if ck['session']:
                        persist(progress, json.dumps(ck))
                time.sleep(0.5)
        finally:
            if child.poll() is None:
                child.terminate()
    final_id, terminal = read_events(event_stream(n))
    if final_id and not ck['session']:
        ck['session'] = final_id
        persist(progress, json.dumps(ck))
    if child.returncode or terminal == 'turn.failed' or not result.exists() or not result.stat().st_size:
        status('failed: see log')
        record('Codex exit %s. No automatic retry after an explicit error.' % child.returncode)
    elif terminal != 'turn.completed' or not final_id or final_id != ck['session']:
        status('needs-review')
        record('Missing or conflicting completion evidence.')
    elif result.read_text(encoding='utf-8-sig').lstrip().startswith('NEEDS_REVIEW'):
        status('needs-review')
        record('Review result.txt before continuing.')
    else:
        status('done')
        record('Completed')


if __name__ == '__main__':
    import msvcrt

    job = Path(sys.argv[1])
    with (job / 'worker.lock').open('ab') as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            sys.exit(0)
        try:
            run(job, Path(sys.argv[2]))
        except Exception as exc:
            with (job / 'log.txt').open('a', encoding='utf8') as f:
                print(str(exc), file=f)
            persist(job / 'state.txt', 'stopped' if (job / 'stopped').exists() else 'failed: see log')
            raise
