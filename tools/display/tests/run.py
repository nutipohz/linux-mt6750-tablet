#!/usr/bin/env python3
"""Run the retained synthetic handover/owned-session cases; never contact hardware."""
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest

source = Path(__file__).resolve().parents[1]
values = json.loads((source / 'example-values.json').read_text())
with tempfile.TemporaryDirectory(prefix='display-source-tests-') as directory:
    root = Path(directory)
    for path in (source / 'templates').glob('*.in'):
        def substitute(match):
            return values[match[1]]
        text = re.sub(r'@([A-Z][A-Z0-9_]*)@', substitute, path.read_text())
        name = path.name[:-3].replace('namespace', values['LCD_NAMESPACE'])
        (root / name).write_text(text)
    shutil.copytree(source / 'tests', root / 'tests', ignore=shutil.ignore_patterns('__pycache__'))
    sys.path.insert(0, str(root / 'tests'))
    suite = unittest.defaultTestLoader.discover(str(root / 'tests'), pattern='test_*.py')
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(not result.wasSuccessful())
