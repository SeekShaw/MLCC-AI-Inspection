# -*- coding: utf-8 -*-
"""相机显示范围（2026-12-10 需求）：相机7 / 相机8 在界面上全面隐藏。

统一入口，避免各处各自写 8 路相机列表。规则：
- 硬件/数据侧仍按 8 路相机工作（配置、样张、统计口径不变）；
- 界面展示只保留前 6 路：整个相机7/8 的页面（调试界面）不提供入口，
  页面里只是「含相机7/8 的列表/表格列/下拉项」则只隐藏对应项。
"""

TOTAL_CAMERAS = 8          # 硬件实际路数（数据、配置仍按 8 路）
VISIBLE_CAMERA_COUNT = 6   # 界面可见路数

ALL_CAMERAS = [f"相机{i}" for i in range(1, TOTAL_CAMERAS + 1)]
VISIBLE_CAMERAS = ALL_CAMERAS[:VISIBLE_CAMERA_COUNT]
HIDDEN_CAMERAS = ALL_CAMERAS[VISIBLE_CAMERA_COUNT:]


def is_visible(name):
    """相机名（如「相机7」）是否应在界面显示。"""
    return str(name) in VISIBLE_CAMERAS


def only_visible(names):
    """过滤相机名/工位名序列，只保留可见相机（保持原顺序）。"""
    return [n for n in (names or []) if str(n) in VISIBLE_CAMERAS]


def visible_stations(names):
    """按顺序截取前 6 个工位名（用于「上表面/下表面…」这类工位名清单）。"""
    return list(names or [])[:VISIBLE_CAMERA_COUNT]


def visible_defect_data(camera_defects):
    """按相机键过滤「相机→缺陷明细」字典，供缺陷统计/柏拉图等界面使用。"""
    if not camera_defects:
        return {}
    return {k: v for k, v in camera_defects.items() if str(k) in VISIBLE_CAMERAS}


def visible_stats_data(camera_stats):
    """按相机键过滤「相机→统计」字典。"""
    if not camera_stats:
        return {}
    return {k: v for k, v in camera_stats.items() if str(k) in VISIBLE_CAMERAS}
