# -*- coding: utf-8 -*-
"""修复 _ux21_a 的导入插入位置（曾插进多行 import 括号内）。"""
import ast
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / 'src' / 'ui'

IMPORT_UI = ("try:\n    from .animated_button import AnimatedButton\n"
             "except ImportError:\n    from src.ui.animated_button import AnimatedButton\n")
IMPORT_CHAT = IMPORT_UI + (
    "try:\n    from .list_anim import fade_remove_row\n"
    "except ImportError:\n    from src.ui.list_anim import fade_remove_row\n")

BLOCKS = {
    'chat_window.py': IMPORT_CHAT,
    'vocabulary_window.py': IMPORT_UI,
    'toast.py': IMPORT_UI,
    'first_run_language.py': IMPORT_UI,
}


def insert_after_imports(text: str, block: str) -> str:
    tree = ast.parse(text)
    end = 0
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            end = max(end, node.end_lineno)
        elif isinstance(node, (ast.ClassDef, ast.FunctionDef)):
            break
    lines = text.split('\n')
    lines.insert(end, block.rstrip('\n'))
    return '\n'.join(lines)


for name, block in BLOCKS.items():
    p = UI / name
    t = p.read_text(encoding='utf-8')
    needle = block.rstrip('\n') + '\n'
    assert t.count(needle) == 1, (name, t.count(needle))
    t = t.replace(needle, '', 1)
    t = insert_after_imports(t, block)
    ast.parse(t)
    p.write_text(t, encoding='utf-8')
    print('FIXED', name)
print('REPAIR DONE')