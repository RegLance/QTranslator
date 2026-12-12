# -*- coding: utf-8 -*-
"""去掉 item view 的「黑色焦点框」。

Windows 原生样式（QWindowsVistaStyle / QWindows11Style）在绘制列表当前项时
会调用 drawPrimitive(PE_FrameFocusRect) 画一圈深色矩形，叠在 QSS 的
::item:selected 底色外面，看起来就是「蓝框外面又套一个黑框」。

QSS 的 outline:none 只对该规则生效，挡不住原生样式这条绘制路径，
所以这里用 QProxyStyle 把 PE_FrameFocusRect 直接吞掉。
不用 setFocusPolicy(NoFocus)：那会连方向键导航一起丢掉。
"""

from PyQt6.QtWidgets import QProxyStyle, QStyle, QWidget


class _NoItemFocusRectStyle(QProxyStyle):
    """仅拦截焦点矩形，其余绘制全部转发给基础样式（QSS 照常生效）。"""

    def drawPrimitive(self, element, option, painter, widget=None):
        if element == QStyle.PrimitiveElement.PE_FrameFocusRect:
            return
        super().drawPrimitive(element, option, painter, widget)


def suppress_item_focus_rect(widget: QWidget) -> _NoItemFocusRectStyle:
    """给列表/树控件装上「不画焦点框」的样式代理。

    代理以 widget 为父对象，随控件销毁，不会泄漏。
    """
    style = _NoItemFocusRectStyle()
    style.setParent(widget)
    widget.setStyle(style)
    return style
