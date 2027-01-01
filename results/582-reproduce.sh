#!/bin/sh
set -eu
.venv/bin/python - <<'PYTEST'
from pathlib import Path
import os, subprocess as sp, sys, tarfile, tempfile

source = '49a36d7b450b8f146618f6f240d7ba27dfef876b'
test = 'tests/test_background_recovery.py::test_drive_uses_the_display_name_reported_for_an_opened_app'
revisions = [
    ('b015caacb838178b6cb7855e0b2e413e052725a5', 1),
    ('49a36d7b450b8f146618f6f240d7ba27dfef876b', 0),
    ('fa158a33c32015ba89e0bc81e23e38678ca09824', 0),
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
        marker = "assert 'computer.commands' != 'computer.commands'" if expected else '1 passed'
        if run.returncode != expected or marker not in run.stdout:
            raise SystemExit(f'Unexpected result at {rev}')
PYTEST
