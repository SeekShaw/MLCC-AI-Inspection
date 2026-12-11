# -*- coding: utf-8 -*-
"""全局崩溃防护（2026-12-10 需求）。

PyQt6 从 5.5 起会把「Qt 槽 / 定时器 / 虚函数里未捕获的 Python 异常」升级成
Qt 的 ``qFatal``，进程直接 fail-fast 退出（Windows 事件日志表现为
``0xc0000409``、故障模块 ``Qt6Core.dll``），界面上就是「点一下就闪退」，
既没有 traceback 也没有提示。

本模块在启动时安装：

1. ``sys.excepthook``：把未捕获异常完整写入 ``crash.log``，并用非模态提示框
   告知用户「当前操作未完成，软件可继续使用」，不再让进程退出；
2. Qt 消息处理器：把 Qt 的 warning / critical / fatal 文案也追加到同一日志，
   便于事后定位真正的致命原因（含 ``qFatal`` 的具体消息）。

日志路径：exe 同目录（打包）或脚本目录（开发）下的 ``crash.log``，
可用环境变量 ``ECV_CRASH_LOG`` 覆盖（冒烟测试重定向到临时目录）。
"""

import datetime
import os
import sys
import traceback

_installed = False
_boxes = []   # 持有提示框引用，避免非模态窗口被 GC 提前销毁


def log_path():
    """崩溃日志路径：优先环境变量，其次 exe / 脚本所在目录。"""
    env = os.environ.get("ECV_CRASH_LOG")
    if env:
        return env
    if getattr(sys, "frozen", False) and getattr(sys, "executable", ""):
        base = os.path.dirname(os.path.abspath(sys.executable))
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, "crash.log")


def write_log(text):
    """追加一条日志（失败时静默，绝不影响主流程）；超过 512KB 自动轮转一次。"""
    try:
        path = log_path()
        try:
            if os.path.exists(path) and os.path.getsize(path) > 512 * 1024:
                os.replace(path, path + ".1")
        except Exception:
            pass
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {text}\n")
    except Exception:
        pass


def _notify(msg):
    """非模态提示：操作失败但软件继续可用（不在槽里阻塞事件循环）。"""
    try:
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QApplication, QMessageBox
        if QApplication.instance() is None:
            return
        if _boxes:      # 已有提示框在显示：避免连续异常时弹窗堆积
            return
        box = QMessageBox()
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("操作未完成")
        box.setText(msg)
        box.setInformativeText(f"详细信息已记录到：{log_path()}")
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        box.finished.connect(lambda _r, b=box: _boxes.remove(b) if b in _boxes else None)
        _boxes.append(box)
        box.open()
    except Exception:
        pass


def install(app=None):
    """安装异常钩子与 Qt 消息处理器（可重复调用，只生效一次）。"""
    global _installed

    def _hook(exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb)).rstrip()
        write_log("未捕获异常（操作已中断，软件继续运行）：\n" + text)
        _notify(f"当前操作出现异常，已停止本次操作。\n\n{exc_type.__name__}: {exc}")

    # 每次安装都刷新钩子（其他代码可能改过），只用 _installed 控制 Qt 处理器
    sys.excepthook = _hook
    if _installed:
        return
    _installed = True
    try:
        from PyQt6.QtCore import QtMsgType, qInstallMessageHandler

        def _handler(mode, _ctx, msg):
            tag = {QtMsgType.QtDebugMsg: "debug",
                   QtMsgType.QtInfoMsg: "info",
                   QtMsgType.QtWarningMsg: "warning",
                   QtMsgType.QtCriticalMsg: "critical",
                   QtMsgType.QtFatalMsg: "fatal"}.get(mode, str(mode))
            write_log(f"[Qt:{tag}] {msg}")

        qInstallMessageHandler(_handler)
    except Exception:
        pass
