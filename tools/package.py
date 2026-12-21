#!/usr/bin/env python3
"""Build a theme-only ZIP and SHA256SUMS from a committed git tree."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ref = sys.argv[1] if len(sys.argv) == 2 else 'HEAD'


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


tree = git('rev-parse', '--verify', '--end-of-options', ref + '^{commit}').decode().strip()
version = json.loads(git('show', f'{tree}:sakura-ob/theme.json'))['version']
if ref.startswith('v') and ref != 'v' + version:
    sys.exit('Tag and theme manifest version do not match')
out = ROOT / 'dist' / ('v' + version)
out.mkdir(parents=True, exist_ok=True)
archive = out / f'sakura-ob-v{version}.zip'
git('archive', '--format=zip', '-o', str(archive), tree, 'sakura-ob')
with zipfile.ZipFile(archive) as z:
    files = {n for n in z.namelist() if not n.endswith('/')}
    expected = set(git('ls-tree', '-r', '--name-only', tree, 'sakura-ob').decode().splitlines())
    if files != expected or z.testzip() or 'sakura-ob/theme.json' not in files:
        sys.exit('Incomplete or invalid archive')
checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
(out / 'SHA256SUMS').write_text(f'{checksum}  {archive.name}\n')
print(f'{archive.name}: {len(files)} files, {checksum}')
