# -*- coding: utf-8 -*-
"""临时探针：各主题强调色上「白字 / 深字」的 WCAG 对比度。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.utils.theme import THEMES, _luminance


def cr(a, b):
    la, lb = _luminance(a), _luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


print('%-14s %-9s %8s %8s' % ('theme', 'accent', 'white', '#1a1a1a'))
for k, v in THEMES.items():
    a = v['accent_color']
    print('%-14s %-9s %8.2f %8.2f' % (k, a, cr(a, '#ffffff'), cr(a, '#1a1a1a')))
