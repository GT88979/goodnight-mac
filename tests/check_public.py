"""Inspect the Git index, including the actual blobs that will enter an archive."""
from pathlib import Path
import re
import subprocess
import sys


def git(*args):
    return subprocess.check_output(['git', *args], cwd=Path(__file__).resolve().parents[1])


TOP_LEVEL = {'.gitignore', '.gitattributes', 'README.md', 'README.en.md', 'CONTRIBUTING.md',
             'SECURITY.md', 'LICENSE', 'LICENSE.md', 'client/winjob', 'examples/ssh_config.example',
             'windows/settings.example.json', 'windows/requirements.txt', '.github/workflows/check.yml'}
FORMATS = {'windows': {'.py', '.ps1', '.sh'}, 'docs': {'.md'}, 'tests': {'.py', '.ps1'}}
PATTERNS = {
    'private key': rb'-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----',
    'SSH public key': rb'(?i)\bssh-(?:rsa|ed25519)\s+[a-z0-9+/]{40,}',
    'common token': rb'\b(?:gh[pousr]_|github_pat_|sk-(?:proj-)?)[a-zA-Z0-9_-]{20,}',
    'home directory': rb'(?i)(?:/Users[/]|[a-z]:[\\/]Users[\\/]|/home[/])[^\\/\s]+',
    'desktop name': rb'(?i)\bDESKTOP-[A-Z0-9]{7}\b',
    'internal IP address': (rb'(?<![\d.])(?:10\.\d+|192\.168|172\.(?:1[6-9]|2\d|3[01])|'
                            rb'100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7]))\.\d+\.\d+(?![\d.])'),
    'URL with credentials': rb'(?i)https?://[^/\s@:]+:[^/\s@]+@',
}


def issues():
    entries = git('ls-files', '--stage', '-z').split(b'\0')
    if len(entries) < 2:
        yield 'No indexed files'
    for record in filter(None, entries):
        meta, raw = record.split(b'\t', 1)
        mode, oid, stage = meta.split()
        name = raw.decode('utf8')
        parts = name.split('/')
        if mode not in (b'100644', b'100755') or stage != b'0':
            yield f'{name}: unsupported entry'
            continue
        if name not in TOP_LEVEL and not (
            len(parts) == 2 and Path(name).suffix in FORMATS.get(parts[0], set())
        ):
            yield f'{name}: unexpected release path'
        content = git('cat-file', 'blob', oid.decode('ascii'))
        if b'\0' in content:
            yield f'{name}: unexpected binary'
        for label, pattern in PATTERNS.items():
            if re.search(pattern, content):
                yield f'{name}: possible {label}'


if __name__ == '__main__':
    errors = list(issues())
    if errors:
        print('\n'.join(errors), file=sys.stderr)
        sys.exit(1)
    print('Indexed file types, paths and privacy patterns passed.')
