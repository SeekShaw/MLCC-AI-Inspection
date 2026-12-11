# -*- coding: utf-8 -*-
"""界面结构相关的持久化设置（料盒数量、主界面布局方式）。

高级设置里的其它选项都是**会话级**（只存在主窗口 ``_adv_settings`` 字典里），
而「料盒数量」与「主界面布局方式」会直接改变界面结构（料盒卡片数量、生产界面
面板排布），现场通常希望重启后仍保持，因此单独落一份 ``ui_settings.json``。

落盘位置与生产界面的 ``panel_state.json`` 一致：优先 ``ECV_CONFIG_DIR``
（冒烟测试隔离目录），其次 exe 同目录，最后源码 ``src/`` 目录。
"""
from __future__ import annotations

import json
import os
import sys

_FILE_NAME = "ui_settings.json"

# 默认值：料盒 4 个（OK/NG1/NG2/RST）、主界面 6 相机布局
DEFAULTS = {
    "bin_count": 4,             # 料盒数量：4 / 5
    "bin5_name": "NG3",         # 第 5 个料盒名称（可在高级设置里自定义）
    "main_cam_layout": "6相机",  # 主界面布局方式：6相机 / 8相机
}


def settings_path() -> str:
    """ui_settings.json 的落盘路径（与 panel_state.json 同规则）。"""
    env = os.environ.get("ECV_CONFIG_DIR")
    if env:
        base = env
    elif getattr(sys, "frozen", False) and getattr(sys, "executable", ""):
        base = os.path.dirname(os.path.abspath(sys.executable))
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, _FILE_NAME)


def load_ui_settings() -> dict:
    """读取持久化界面设置（缺失或损坏时返回默认值）。"""
    data = dict(DEFAULTS)
    try:
        with open(settings_path(), "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            for key in DEFAULTS:
                if key in raw:
                    data[key] = raw[key]
    except Exception:
        pass
    try:
        data["bin_count"] = 4 if int(data.get("bin_count", 4)) < 4 else int(data["bin_count"])
        if data["bin_count"] not in (4, 5):
            data["bin_count"] = 4
    except Exception:
        data["bin_count"] = 4
    if not str(data.get("bin5_name") or "").strip():
        data["bin5_name"] = DEFAULTS["bin5_name"]
    if str(data.get("main_cam_layout")) not in ("6相机", "8相机"):
        data["main_cam_layout"] = DEFAULTS["main_cam_layout"]
    return data


def save_ui_settings(data: dict) -> bool:
    """写入持久化界面设置（只写已知键，避免其它内容混入）。"""
    payload = {}
    for key in DEFAULTS:
        if key in (data or {}):
            payload[key] = data[key]
    try:
        with open(settings_path(), "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False
