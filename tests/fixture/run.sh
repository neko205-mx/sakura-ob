#!/usr/bin/env bash
# Run the sakura-ob integration test against the obblog framework via a Go
# build overlay, so no file is written into the obblog repository.
#   tests/fixture/run.sh            run the test once
#   SAKURA_SERVE=1 tests/fixture/run.sh   keep a disposable public site open
set -euo pipefail
export GOPROXY=off GOWORK=off GOFLAGS=-buildvcs=false
here=$(cd -- "$(dirname -- "$0")" && pwd -P)
export SAKURA_THEME_DIR="${SAKURA_THEME_DIR:-$here/../../sakura-ob}"
export OBBLOG_DIR="${OBBLOG_DIR:-$here/../../../obblog}"
python3 - "$here" <<'PY'
import json, os, pathlib, subprocess, sys, tempfile
fixture = pathlib.Path(sys.argv[1]) / 'sakura_test.go'
repo = pathlib.Path(os.environ['OBBLOG_DIR']).resolve(strict=True)
theme = pathlib.Path(os.environ['SAKURA_THEME_DIR']).resolve(strict=True)
os.environ['SAKURA_THEME_DIR'] = str(theme)
with tempfile.TemporaryDirectory(prefix='sakura-ob-overlay-') as tmp:
    overlay = pathlib.Path(tmp) / 'overlay.json'
    target = repo / 'internal/web/sakura_ob_integration_test.go'
    if target.exists():
        sys.exit(f'Overlay destination exists: {target}')
    overlay.write_text(json.dumps({'Replace': {str(target): str(fixture)}}))
    cmd = ['go', 'test', '-mod=readonly', '-overlay', str(overlay), '-count=1', '-v', '-run', '^TestSakuraOB$',
           '-timeout', '0' if os.getenv('SAKURA_SERVE') == '1' else '3m', './internal/web']
    try:
        sys.exit(subprocess.call(cmd, cwd=repo))
    except KeyboardInterrupt:
        sys.exit(130)
PY
