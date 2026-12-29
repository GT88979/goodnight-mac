"""Small shared checks for the Windows worker and optional recovery monitor."""
import json
import os
from pathlib import Path
import subprocess
import stat


def allowed_project(path: Path) -> bool:
    """Only use real local directories under the roots resolved by Settings.ps1."""
    if not path.is_absolute() or path == Path(path.anchor) or '..' in path.parts:
        return False
    if os.name == 'nt' and (not path.drive.endswith(':') or ':' in str(path)[2:]):
        return False
    roots = json.loads(os.environ.get('WINSSH_ROOTS', '[]'))
    if not any(path.is_relative_to(Path(root)) for root in roots):
        return False
    try:
        if not path.is_dir() or path.resolve(strict=True) != path:
            return False
        for part in (path, *path.parents):
            if getattr(part.lstat(), 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                return False
    except (OSError, RuntimeError):
        return False
    return True


def connected() -> bool:
    """Check HTTPS reachability using the process environment, without sending credentials."""
    curl = Path(os.environ['SystemRoot']) / 'System32' / 'curl.exe'
    test = subprocess.run([str(curl), '-q', '--silent', '--max-time', '8', '-o', 'NUL',
                           '-w', '%{http_code}', 'https://chatgpt.com/'], capture_output=True)
    return test.returncode == 0 and test.stdout[:1] in (b'2', b'3', b'4')


def persist(path: Path, value: str) -> None:
    tmp = path.with_suffix('.writing')
    with tmp.open('w', encoding='utf-8') as out:
        out.write(value)
        out.flush()
        os.fsync(out.fileno())
    os.replace(tmp, path)
