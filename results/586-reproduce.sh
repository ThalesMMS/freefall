#!/bin/sh
set -eu
.venv/bin/python - <<'PYTEST'
from pathlib import Path
import os, subprocess as sp, sys, tarfile, tempfile

source = 'b5caa0b9f7109d252d7e46754ddd43feefd28d13'
test = 'tests/test_custom_connection_cli.py::test_check_speech_credentials_then_retry_without_contacting_vision'
revisions = [
    ('fa158a33c32015ba89e0bc81e23e38678ca09824', 1),
    ('5257824db80dc44bff79bb77fc9a93e247342c01', 1),
    ('b5caa0b9f7109d252d7e46754ddd43feefd28d13', 0),
]
case = test.split('::')[0]
test_bytes = sp.check_output(['git', 'show', f'{source}:{case}'])
for rev, expected in revisions:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        tree = folder / 'tree'
        tree.mkdir()
        archive = folder / 'src.tar'
        sp.run(['git', 'archive', '-o', archive, rev, 'src', 'tests', 'pyproject.toml'], check=True)
        with tarfile.open(archive) as files:
            files.extractall(tree, filter='data')
        (tree / case).write_bytes(test_bytes)
        env = dict(PATH=os.environ['PATH'], HOME=tmp, TMPDIR=tmp, PYTHONPATH='src',
                   PYTEST_DISABLE_PLUGIN_AUTOLOAD='1', PYTHONNOUSERSITE='1',
                   PYTHONDONTWRITEBYTECODE='1', LANG='en_US.UTF-8', NO_COLOR='1')
        run = sp.run([sys.executable, '-m', 'pytest', '--tb=short', '--color=no',
                      '-o', 'addopts=', '-q', test], cwd=tree, env=env,
                     capture_output=True, text=True)
        print(rev, run.stdout, run.stderr, 'pytest exit', run.returncode, sep='\n')
        marker = "invalid choice: 'test-connection'" if expected else '1 passed'
        if run.returncode != expected or marker not in run.stdout:
            raise SystemExit(f'Unexpected result at {rev}')
PYTEST
