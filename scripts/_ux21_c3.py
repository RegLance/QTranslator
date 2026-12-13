# -*- coding: utf-8 -*-
import sys
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
p = Path(__file__).resolve().parents[1] / 'src' / 'utils' / 'i18n_en.py'
t = p.read_text(encoding='utf-8')
old = "    '测试连接': 'Test',\n"
assert t.count(old) == 1
new = old + (
    "    '色卡:': 'Swatches:',\n"
    "    '试试这些开场：': 'Try these openers:',\n"
    "    '帮我润色一段英文邮件': 'Polish an English email for me',\n"
    "    '解释一个英语语法点': 'Explain an English grammar point',\n"
    "    '总结一篇文章的要点': 'Summarize the key points of an article',\n"
    "    '用英文陪我练口语': 'Practice spoken English with me',\n")
p.write_text(t.replace(old, new), encoding='utf-8')
print('i18n OK')