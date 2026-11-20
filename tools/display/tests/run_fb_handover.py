#!/usr/bin/env python3
"""Exercise the production file-lifetime gate with explicit host API seams."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

kernel = Path(sys.argv[1])
header = (kernel / 'include/video/fb_handover.h').read_text()
header = re.sub(r'^#include[^\n]*\n', '', header, flags=re.M)

def function(text, name):
    match = re.search(r'static (?:int|void) ' + name + r'\(', text)
    assert match, name
    start = text.index('{', match.start())
    depth = 1
    end = start + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[match.start():end]

adapters = []
for path, prefix, names in [
    ('drivers/video/fbdev/simplefb.c', 'simplefb', ['simplefb_user_open', 'simplefb_user_release']),
    ('drivers/gpu/drm/sysfb/simpledrm.c', 'simpledrm', ['simpledrm_user_open', 'simpledrm_user_close']),
]:
    text = (kernel / path).read_text()
    declaration = 'DEFINE_FB_HANDOVER_GATE(' + prefix + '_clients);'
    assert declaration in text
    adapters.append(declaration + '\n' + '\n'.join(function(text, name) for name in names))
template = Path(__file__).with_name('fb-handover.c.in').read_text()
source = template.replace('/* PRODUCTION_HEADER */', header).replace('/* PRODUCTION_ADAPTERS */', '\n'.join(adapters))
with tempfile.TemporaryDirectory(prefix='fb-handover-test-') as directory:
    root = Path(directory)
    (root / 'test.c').write_text(source)
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter', '-pthread', str(root/'test.c'), '-o', str(root/'test')], check=True)
    subprocess.run([str(root/'test')], check=True)
