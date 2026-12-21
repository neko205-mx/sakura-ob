#!/usr/bin/env python3
"""Run the full fixture and a disposable browser site, stopping it even on test failure."""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / 'tests/fixture/run.sh'


def main():
    env = dict(os.environ, SAKURA_SERVE='0')
    subprocess.run([FIXTURE], env=env, check=True)
    site = {}
    with subprocess.Popen([FIXTURE], env=dict(env, SAKURA_SERVE='1'), text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as fixture:
        try:
            for line in fixture.stdout:
                if line.startswith('SAKURA_'):
                    key, value = line.strip().split('=', 1)
                    site[key] = value
                    if key == 'SAKURA_STOP':
                        break
                else:
                    print(line, end='')
            if not {'SAKURA_URL', 'SAKURA_POST', 'SAKURA_STOP'} <= site.keys():
                raise RuntimeError('fixture did not report a complete browser site')
            subprocess.run([sys.executable, '-u', ROOT / 'tests/browser/verify.py'],
                           env={**env, **site}, check=True)
        finally:
            if 'SAKURA_STOP' in site:
                Path(site['SAKURA_STOP']).touch()
            if fixture.wait(timeout=30):
                raise RuntimeError('browser fixture failed')


if __name__ == '__main__':
    main()
