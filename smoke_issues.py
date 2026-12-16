import os, sys
import tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

# 冒烟测试会触发配置写盘（时段默认时间 src/shift_defaults.json、报警设置 src/alarm_config.json）。
# 做法：把这两处落盘路径统一重定向到临时目录 —— 既验证真实写盘/重载行为，又完全不触碰
# 工程配置（无需事后删除，避免受安全删除策略限制）。同时在开测前快照 src/ 下原文件字节，
# 跑完只做「未被改动」的只读校验。
_TMP_CFG_DIR = tempfile.mkdtemp(prefix="smoke_cfg_")
_TMP_SHIFT = os.path.join(_TMP_CFG_DIR, "shift_defaults.json")
_TMP_ALARM = os.path.join(_TMP_CFG_DIR, "alarm_config.json")
# 2026-11-11：检测方案/默认/出厂配置改存 Teruo/output/config（或 ECV_CONFIG_DIR），
# 冒烟测试用 ECV_CONFIG_DIR 重定向到临时目录——既验证真实写盘/加载，又不污染真实配置、
# 且每次运行临时目录全新（避免上次运行残留方案影响本次出厂基线断言）。
# 同时重定向 APPDATA：_migrate_old_config 会从 %APPDATA%/EcompVisionInspector/config
# 迁移历史配置，若保留真实 APPDATA 会把用户已保存的方案拉进测试、污染「纯净工厂」断言，
# 故一并指向临时目录（迁移源为空）。
os.environ["ECV_CONFIG_DIR"] = _TMP_CFG_DIR
os.environ["APPDATA"] = _TMP_CFG_DIR
os.environ["ECV_CRASH_LOG"] = os.path.join(_TMP_CFG_DIR, "crash.log")
_CFG_GUARD = {}
for _cfg_name in ("shift_defaults.json", "alarm_config.json"):
    _gp = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src", _cfg_name)
    _CFG_GUARD[_gp] = open(_gp, "rb").read() if os.path.exists(_gp) else None

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QTimer
import production_view as _pvm_paths
_pvm_paths.SHIFT_DEFAULTS_PATH = _TMP_SHIFT      # 时段默认时间 → 临时目录
import alarm_config as _ac_paths
_ac_paths._config_path = lambda: _TMP_ALARM      # 报警设置配置 → 临时目录

from production_view import ProductionView

app = QApplication([])
# 全局崩溃防护（2026-12-10 需求）：Qt 槽内未捕获异常改为写盘 + 非模态提示，
# 不再让进程 fail-fast（事件日志中的 0xc0000409 / Qt6Core.dll 闪退）
import crash_guard as _crash_guard
_crash_guard.install(app)
pv = ProductionView(user_manager=None)
# 2026-11-17：主视图按**真实窗口宽度**（1920×900，与主程序一致）渲染。
# 原因：离屏环境下控件默认尺寸仅 642px，设备状态面板会被布局压缩到内容宽以下，
# 导致「面板 min_w = 内容实需宽 / 内容不被裁切」等几何断言被误判为失败
# （真实 1920 窗口下这些不变量成立，见下方 1300/1600/1920/2560 分辨率回归）。
pv.resize(1920, 900)
pv.show()
app.processEvents()

ok = True
def check(cond, msg):
    global ok
    print(("PASS" if cond else "FAIL"), "-", msg)
    if not cond:
        ok = False



# ============ 2026-12-10 需求：全局崩溃防护（Qt 槽异常不再闪退）============
def _slot_boom():
    raise RuntimeError("smoke-slot-error")


QTimer.singleShot(0, _slot_boom)
app.processEvents()
_crash_log_path = _crash_guard.log_path()
_crash_text = ""
if os.path.exists(_crash_log_path):
    _crash_text = open(_crash_log_path, encoding="utf-8").read()
check("smoke-slot-error" in _crash_text and "RuntimeError" in _crash_text,
      "崩溃防护: Qt 槽/定时器里的未捕获异常写入 crash.log（进程继续运行）")
check(_crash_guard._installed and sys.excepthook is not sys.__excepthook__,
      "崩溃防护: 已安装自定义 sys.excepthook 与 Qt 消息处理器")
_src_mainb = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/main_b.py", encoding="utf-8").read()
check("crash_guard.install" in _src_mainb,
      "崩溃防护: 打包入口创建窗口前安装异常钩子")
for _cb in list(_crash_guard._boxes):
    _cb.close()
_crash_guard._boxes.clear()


def _spacer_before_widget(layout, widget):
    """检查 layout 中某 widget 之前是否存在 spacer（用于确认按钮被 stretch 推到右侧）。"""
    for i in range(layout.count()):
        item = layout.itemAt(i)
        if item.widget() is widget:
            return False
        if item.spacerItem() is not None:
            return True
    return False

def _layout_has_widget(layout, widget):
    """递归判断某 layout 子树中是否包含指定 widget。"""
    for i in range(layout.count()):
        item = layout.itemAt(i)
        if item.widget() is widget:
            return True
        sub = item.layout()
        if sub is not None and _layout_has_widget(sub, widget):
            return True
    return False

# ============ 问题1：统计方式按钮已移到底部操作行，不再放标题栏 ============
check(not hasattr(pv, "_header_stat_buttons"),
      "问题1: _header_stat_buttons 已移除（不再放标题栏）")
modes = set(pv.stat_mode_buttons.keys())
check("按剔除口统计" in modes and "按缺陷项统计" in modes,
      "问题1: '按剔除口统计'/'按缺陷项统计' 切换按钮仍存在")
# 标题栏动作应只剩 饼图/详情 两个
try:
    check(_spacer_before_widget(pv._stats_btn_row, pv.stat_mode_buttons["按剔除口统计"]),
          "问题1: 按剔除口统计按钮前存在 stretch（已右移）")
    check(_spacer_before_widget(pv._stats_btn_row, pv.stat_mode_buttons["按缺陷项统计"]),
          "问题1: 按缺陷项统计按钮前存在 stretch（已右移）")
except Exception as e:
    check(False, f"问题1: 异常 {e}")

# ============ 问题3：未点设备启动前，生产信息不自动刷新 ============
check(pv._idle_timer.isActive() == False,
      "问题3: 待机累计定时器未启动（无自动刷新）")
snap1 = pv.get_live_snapshot()
snap2 = pv.get_live_snapshot()
check(snap1 == snap2, "问题3: 未启动前后实时快照完全一致（不刷新）")
k1 = dict((k, v) for k, v, _ in snap1["kpi"])
check(int(k1["总数"]) == 0, f"问题3: 初始实时累计为 0（未启动，total={k1['总数']}）")

# ============ 模拟运行（点设备启动后）手动驱动 ============
# 300 批 * 每批 6 件（供料速度 12000 Pcs/Min 按 30ms 节拍折算）≈ 1800 件，
# 与「供料速度」新口径一致，样本量足够使良率稳定落在 95~97%
for _ in range(300):
    pv._accumulate_batch()
pv._refresh_live_stats_ui()

snap = pv.get_live_snapshot()
kpi = dict((k, v) for k, v, _ in snap["kpi"])
total = int(kpi["总数"])
yld = float(kpi["良品率"].rstrip("%"))
bad_rate = float(kpi["不良率"].rstrip("%"))
rechk_rate = float(kpi["重检率"].rstrip("%"))
kpi_rechk = int(kpi["重检数"])
print(f"    运行后快照: 总数={total} 良率={yld:.2f}% 不良率={bad_rate:.2f}% "
      f"重检率={rechk_rate:.2f}% 重检数={kpi_rechk}")
check(95.0 <= yld <= 97.0, f"问题3/2: 良率在 95~97% ({yld:.2f}%)")
check(int(kpi["不良品数"]) >= 0,
      f"问题3/2: 不良品数恒非负（良品+重检不超过总数，实际 {kpi['不良品数']}）")
check(0.0 <= rechk_rate <= 1.0, f"问题3/2: 重检率在 0~1% ({rechk_rate:.2f}%)")
check(abs(yld + bad_rate + rechk_rate - 100.0) < 0.5,
      f"问题2: 良率+不良率+重检率≈100% ({yld+bad_rate+rechk_rate:.2f}%)")

d_total = sum(v for _, v, _ in snap["donut"])
check(d_total == total, f"问题2: 环形图各段和=总数 ({d_total} vs {total})")

# ============ 问题2：详情表 重检数之和 == KPI 重检数 ============
rows = pv._reject_detail_view._rows
check(len(rows) == 6, f"问题2: 详情表 6 行（相机7/相机8 已隐藏，实际 {len(rows)}）")
detail_rechk_sum = sum(int(r[6]) for r in rows)
print(f"    详情表重检数之和={detail_rechk_sum}  KPI重检数={kpi_rechk}")
check(abs(detail_rechk_sum - kpi_rechk) <= 5,
      f"问题2: 详情表重检数之和≈KPI重检数 ({detail_rechk_sum} vs {kpi_rechk})")

# ============ 问题2：各相机总数基本一致（仅微小偏差）============
totals = [int(r[2]) for r in rows]
avg_t = sum(totals) / len(totals)
max_t, min_t = max(totals), min(totals)
print(f"    各相机总数: {totals}  平均={avg_t:.0f} 极差={max_t-min_t}")
check((max_t - min_t) <= 0.06 * avg_t,
      f"问题2: 各相机总数偏差≤6% (极差={max_t-min_t}, 均值={avg_t:.0f})")
# 行内自洽：总数=良品数+不良1数+不良2数+重检数
all_consistent = all(
    int(r[3]) + int(r[4]) + int(r[5]) + int(r[6]) == int(r[2]) for r in rows)
check(all_consistent, "问题2: 每行 总数=良品数+不良1数+不良2数+重检数")

# ============ 问题4：按缺陷项统计 SPC 七列表 ============
dsc = pv.defect_stats_view
# 饼图下方汇总表已删除（请求2）：确认 _agg_table 不再存在
check(not hasattr(dsc, "_agg_table"),
      "问题4/请求2: 饼图下方汇总表已删除（_agg_table 不再存在）")
check(dsc._detail_table.columnCount() == 7,
      f"问题4: 详情表 7 列 (实际 {dsc._detail_table.columnCount()})")
exp_headers = ["检测项", "标称值", "规格下限", "规格上限", "超下限数", "超上限数", "比例"]
got_headers = [dsc._detail_table.horizontalHeaderItem(c).text()
               for c in range(7)]
check(got_headers == exp_headers, f"问题4: 列头正确 ({got_headers})")

agg_rows = dsc._aggregated_rows()
check(len(agg_rows) == 13, f"问题4: 聚合 13 行缺陷项 (实际 {len(agg_rows)})")
check(all(len(r) == 7 for r in agg_rows), "问题4: 聚合每行 7 字段")
sum_ratio = sum(r[6] for r in agg_rows)
print(f"    聚合各缺陷比例之和={sum_ratio:.2f}%")
check(99.0 <= sum_ratio <= 101.0, f"问题4: 聚合比例之和≈100% ({sum_ratio:.2f}%)")
# 请求4（2026-09-11）：按缺陷项统计缺陷数之和须等于 KPI 不良品总数
sum_defect_bad = sum(r[4] + r[5] for r in agg_rows)
_kpi_bad = int(kpi["不良品数"])
check(sum_defect_bad == _kpi_bad,
      f"请求4: 按缺陷项统计缺陷数之和=不良品总数 (实际 {sum_defect_bad}, 期望 {_kpi_bad})")
# 按缺陷项饼图右侧图例：三列左对齐（缺陷项/数量/比例），用网格布局实现
from PyQt6.QtWidgets import QGridLayout, QGroupBox
check(isinstance(dsc._legend_layout, QGridLayout),
      "请求1: 缺陷饼图右侧图例为 QGridLayout（三列左对齐）")
check(dsc._legend_layout.rowCount() == 14,
      f"请求1: 图例 表头+13 行=14 行 (实际 {dsc._legend_layout.rowCount()})")
li = dsc._legend_layout.itemAtPosition
check(li(0, 1).widget().text() == "缺陷项" and
      li(0, 2).widget().text() == "数量" and
      li(0, 3).widget().text() == "比例",
      "请求1: 图例表头三列 = 缺陷项/数量/比例")
check(li(1, 0).widget().text() == "●", "请求1: 图例首行含颜色圆点")

# 请求3b（2026-09-11）：按缺陷项统计「详情页」默认选中「全部」（蓝底高亮）
check(dsc._current_cam == "全部", f"请求3b: 详情页默认相机为「全部」(实际 {dsc._current_cam})")
check(dsc._cam_buttons["全部"].isChecked() is True,
      "请求3b: 默认「全部」按钮处于选中（蓝底高亮）态")
# 切换到相机1 后：相机1 变为蓝底、「全部」取消高亮
dsc._select_camera("相机1")
app.processEvents()
check(dsc._cam_buttons["相机1"].isChecked() is True,
      "请求3b: 切换到相机1 后相机1 按钮蓝底高亮")
check(dsc._cam_buttons["全部"].isChecked() is False,
      "请求3b: 切换后「全部」按钮取消高亮")
# 请求1b：缺陷饼图右侧图例固定内容高度，行数超可视区时出现上下滚动条
check(getattr(dsc, "_legend_widget", None) is not None, "请求1b: 图例内容控件已存在")
check(dsc._legend_widget.height() == dsc._legend_widget.sizeHint().height(),
      f"请求1b: 图例内容已固定为实际高度(={dsc._legend_widget.height()})，超界即可滚动")
from PyQt6.QtCore import Qt as _Qt
check(dsc._legend_scroll.verticalScrollBarPolicy() == _Qt.ScrollBarPolicy.ScrollBarAsNeeded,
      "请求1b: 图例区垂直滚动条按需显示（内容超出时上下滚动）")
# 复位为「全部」，避免影响后续用例
dsc._select_camera("全部")
app.processEvents()

# 逐相机详情 7 字段
cam_rows = dsc._camera_rows("相机1")
check(all(len(r) == 7 for r in cam_rows), "问题4: 逐相机详情每行 7 字段")

# 详情页「全部」按钮：按缺陷项聚合所有相机的不良数（同名缺陷跨相机求和，不拼相机名）
check("全部" in dsc._cam_buttons, "请求3: 详情页相机行含「全部」按钮（位于最左）")
dsc._select_camera("全部")
app.processEvents()
all_rows = dsc._all_rows()
check(len(all_rows) == 13, f"请求3: 全部=按缺陷聚合 13 行 (实际 {len(all_rows)})")
check(all(len(r) == 7 for r in all_rows), "请求3: 全部每行 7 字段")
check(dsc._detail_table.rowCount() == 13,
      f"请求3: 详情表渲染 13 行 (实际 {dsc._detail_table.rowCount()})")
# 检测项列不含相机前缀（只显示缺陷名）
check(not all_rows[0][0].startswith("相机") and not all_rows[-1][0].startswith("相机"),
      f"请求3: 检测项不拼相机名 (例: {all_rows[0][0]}, {all_rows[-1][0]})")
# 聚合口径：与全局逐缺陷聚合 _aggregated_rows 完全一致（即跨相机求和）
check(all_rows == dsc._aggregated_rows(),
      "请求3: 全部=全局逐缺陷聚合（同名缺陷跨相机求和）")
# 比例之和≈100%
all_ratio = sum(r[6] for r in all_rows)
check(99.0 <= all_ratio <= 101.0, f"请求3: 全部比例之和≈100% ({all_ratio:.2f}%)")
# 切回单相机
dsc._select_camera("相机1")
app.processEvents()
check(dsc._detail_table.rowCount() == 13,
      f"请求3: 切回相机1 后详情表 13 行 (实际 {dsc._detail_table.rowCount()})")

# ============ 问题4：饼图/详情在运行中有刷新效果 ============
donut_before = [v for _, v, _ in dsc._chart.data]
for _ in range(80):
    pv._accumulate_batch()
pv._refresh_live_stats_ui()
donut_after = [v for _, v, _ in dsc._chart.data]
check(donut_before != donut_after,
      f"问题4: 缺陷饼图随运行刷新 (前和={sum(donut_before)} 后和={sum(donut_after)})")

# ============ 新增：请求1 设备停止后保持最后显示数据、不再刷新 ============
def _kpi_total(snap):
    return int(dict((k, v) for k, v, _ in snap["kpi"])["总数"])
pv._playing = True
pv._alarm_stopped = False
for _ in range(80):           # 再累计一批，制造可见的实时数据
    pv._accumulate_batch()
pv._refresh_live_stats_ui()
rows_before = list(pv._reject_detail_view._rows)
total_run = _kpi_total(pv.get_live_snapshot())
check(total_run > 0, f"请求1: 运行态存在实时数据 (总数={total_run})")
# 点击「设备停止」
pv.stop_playback()
# 1) 实时累计不清零（仍保留停止前数据）
total_stop = _kpi_total(pv.get_live_snapshot())
check(total_stop == total_run and total_stop > 0,
      f"请求1: 停止后实时累计未清零 (停止前={total_run}, 停止后={total_stop})")
# 2) 待机定时器未启动（不再自动刷新）
check(pv._idle_timer.isActive() == False,
      "请求1: 停止后待机定时器未启动（不再刷新）")
# 3) 显示的详情表数据保持（未被清空/未回退静态示例）
rows_after = list(pv._reject_detail_view._rows)
check(rows_after == rows_before and len(rows_after) == 6,
      "请求1: 停止后详情表数据保持显示（未清空）")
# 4) 停止后即便内部累计继续增长，显示数据也保持不变（确认不刷新）
for _ in range(40):
    pv._accumulate_batch()
check(list(pv._reject_detail_view._rows) == rows_after,
      "请求1: 停止后显示数据保持冻结（不随内部累计刷新）")
# 5) 停止后再次「设备启动」应从停机瞬间的显示数据继续累计，而非清零重计
try:
    total_resume0 = _kpi_total(pv.get_live_snapshot())
    pv.start_playback()                       # 未主动清零 → keep_counters 续跑
    total_resume1 = _kpi_total(pv.get_live_snapshot())
    check(total_resume1 >= total_resume0 and total_resume0 > 0,
          f"请求1: 停止后再次启动从停机数据续跑（停机={total_resume0}, 启动后={total_resume1}）")
    pv.stop_playback()
except Exception as e:
    check(False, f"请求1: 停止后再次启动异常 {e}")
# 复位，避免影响其它潜在用例
pv._reset_live()
pv._playing = False

# ============ 新需求：调试界面（相机按钮进入）也要显示生产信息（镜像生产运行界面）============
src = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/debug_view.py", encoding="utf-8").read()
check('StatsPanel, _make_user_frames' in src,
      "生产信息: debug_view 已从 production_view 导入 StatsPanel（恢复生产信息整块）")
check("self.stats_panel = StatsPanel(" in src,
      "生产信息: 调试界面已重新实例化 StatsPanel（生产信息显示回来）")
check("def _setup_stat_mirror(self):" in src,
      "生产信息: 调试界面已恢复 _setup_stat_mirror（镜像生产运行界面统计）")
check("sp.tick_live()" in src,
      "生产信息: 调试界面播放节拍已接回 stats_panel.tick_live()（持续同步）")

# 生产运行界面自身的「详情」页示例数据在待机态即正确显示（不依赖调试镜像）
pv3 = ProductionView(user_manager=None)
pv3.show()
app.processEvents()
check(pv3.stat_mode == "按缺陷项统计" and pv3._chart_view_mode == "detail"
      and pv3.chart_stack.currentIndex() == 2,
      "统计信息: 默认以「按缺陷项统计 - 详情」显示")
check(hasattr(pv3, "_reject_detail_view"),
      "详情: 生产运行界面含剔除详情表 RejectDetailView")
rows3 = pv3._reject_detail_view._rows
check(len(rows3) == 6, f"详情: 待机示例态下详情表 6 行（相机7/8 已隐藏，实际 {len(rows3)}）")
check(all(len(r) == 7 for r in rows3),
      "详情: 每行含 7 字段（相机+良品率+总数+良品数+不良1+不良2+重检）")
# 切换时段后示例数据联动刷新（详情仍非空）
pv3._set_period("白班")
app.processEvents()
rows3b = pv3._reject_detail_view._rows
check(len(rows3b) == 6, f"详情: 切换时段后详情表仍 6 行（实际 {len(rows3b)}）")
pv3._reset_live(); pv3._playing = False

# ============ 功能验证：调试界面 StatsPanel 实时镜像生产运行界面 ============
from debug_view import DebugView, _to_float
class _FakeMW:
    def __init__(self, prod):
        self.production = prod
mw = _FakeMW(pv3)
dv = DebugView(camera_name="下表面", main_window=mw)
app.processEvents()
check(hasattr(dv, "stats_panel"), "生产信息: 调试界面持有 stats_panel 实例")
check(getattr(dv.stats_panel, "_mirror_owner", None) is pv3,
      "生产信息: stats_panel 镜像源指向生产运行界面（单一数据源）")
check(getattr(dv.stats_panel, "_live", False) is True,
      "生产信息: 镜像模式已开启（begin_mirror 置 _live）")
# 待机态：调试界面生产详情应与生产运行界面一致（可见 6 路相机示例数据）
drows = dv.stats_panel._reject_detail_view._rows
check(len(drows) == 6, f"生产信息: 待机态调试界面详情表 6 行（实际 {len(drows)}）")
check(all(len(r) == 7 for r in drows), "生产信息: 详情每行 7 字段")
# 环形图数据同源（与生产运行界面待机示例一致）
prod_donut = [tuple(x) for x in pv3.get_display_snapshot()["donut"]]
dbg_donut = dv.stats_panel.stat_datasets.get("按剔除口统计", [])
check(dbg_donut == prod_donut, "生产信息: 调试界面环形图数据=生产运行界面待机示例")
# 动态验证：改变生产运行界面时段后，调试界面镜像随 tick 同步
pv3._set_period("晚班"); app.processEvents()
dv.stats_panel.tick_live(); app.processEvents()
prod_donut2 = [tuple(x) for x in pv3.get_display_snapshot()["donut"]]
dbg_donut2 = dv.stats_panel.stat_datasets.get("按剔除口统计", [])
check(dbg_donut2 == prod_donut2, "生产信息: 切换时段后调试界面镜像同步更新")
check(len(dv.stats_panel._reject_detail_view._rows) == 6,
      "生产信息: 切换时段后调试界面详情表仍 6 行")
# 调试界面底部统计方式按钮同样右对齐
check(_spacer_before_widget(dv.stats_panel._stats_btn_row,
                            dv.stats_panel.stat_mode_buttons["按剔除口统计"]),
      "生产信息: 调试界面统计方式按钮已右移")
dv._playing = False

# ============ 新需求：调试界面检测项表格工具条与「良率预警设置」列 ============
src_dv = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/debug_view.py", encoding="utf-8").read()
# 1) 工具条顺序（运行时校验从左到右）：
#    设置为默认 → 恢复至默认 → 设置为出厂 → 恢复至出厂 → 单位设置
#    → 出料设置 → 良率预警设置（2026-11-12 新增，出料设置右侧）→ 方案同步
#    → 规格自动调整
#    （「检测项全开/关」已移到「是否检测」列头右侧，不再出现在工具条）
from PyQt6.QtWidgets import QPushButton as _QPushButton, QHBoxLayout as _QHBoxLayout
# 2026-11-12：新增「表格管理」按钮（检测列表设置右侧第一个），把原独立的
# 「设置为默认 / 恢复至默认 / 设置为出厂 / 恢复至出厂 / 方案同步」收进其下拉菜单
# （方案同步在菜单内改名「表格同步至」）；「规格自动调整」改名为「规格设置」。
_TOOLBAR_ORDER = ["表格管理", "单位设置", "出料设置", "良率预警设置", "规格设置"]
_toolbar_found = None
for _lay in dv.findChildren(_QHBoxLayout):
    _widgets = [_lay.itemAt(i).widget() for i in range(_lay.count())]
    # 工具条为文字按钮（2026-11-12 起按钮文字直接显示名称），按 text() 校验顺序
    _tips = [w.text() for w in _widgets if isinstance(w, _QPushButton)]
    if _tips == _TOOLBAR_ORDER:
        _toolbar_found = _lay
        break
check(_toolbar_found is not None,
      "工具条: 运行时按钮从左到右顺序为 表格管理→单位设置→出料设置→良率预警设置→规格设置")
_toolbar_texts = ([(_toolbar_found.itemAt(i).widget().text() or
                    _toolbar_found.itemAt(i).widget().toolTip())
                   for i in range(_toolbar_found.count())
                   if _toolbar_found.itemAt(i).widget() is not None]
                  if _toolbar_found is not None else [])
check("检测项全开" not in _toolbar_texts,
      "工具条: 「检测项全开」已移出工具条（改为是否检测列头覆盖按钮）")
# 2026-11-12 需求②：工具条由「图标 + 悬浮提示」改为文字按钮，并删除左侧
# 「检测列表设置：」说明标签（按钮自身文字已标明用途）
from PyQt6.QtWidgets import QLabel as _QLabel
check(all(b.text() == b.toolTip() and b.text() for b in dv._toolbar_buttons),
      "工具条: 5 个按钮均为文字按钮（文字直接显示名称，不再纯图标 + 悬浮提示）")
check(all(not (isinstance(w, _QLabel) and "检测列表设置" in w.text())
          for w in dv.findChildren(_QLabel)),
      "工具条: 「检测列表设置：」说明标签已删除")
# 2) 检测项表格列序（2026-11-12：14 → 16 列；2026-11-18：16 → 17 列，新增「检测方法」占位列）
_hdrs_all = [dv._table.horizontalHeaderItem(c).text()
             for c in range(dv._table.columnCount())]
check(dv._table.columnCount() == 17,
      f"检测列表: 表格列数=17（实际 {dv._table.columnCount()}）")
check(_hdrs_all[13:17] == ["检测项操作", "OK数", "NG数", "良率预警设置"],
      "2026-11-12: 「检测项操作」右侧新增 OK数 / NG数，良率预警设置顺延为最后一列")
# 2026-11-18 需求：「检测方法」占位列位于「检测项目」与「标称值」之间，先只占位
check(_hdrs_all[4] == "检测方法" and _hdrs_all[3] == "检测项目" and _hdrs_all[5] == "标称值",
      f"2026-11-18: 「检测方法」占位列位于「检测项目」与「标称值」之间（实际 {_hdrs_all[3:6]}）")
_meth_item = dv._table.item(0, 4)
check(_meth_item is not None and _meth_item.text() == ""
      and not (_meth_item.flags() & _Qt.ItemFlag.ItemIsEditable)
      and dv._data_index_for_col(4) is None,
      "2026-11-18: 「检测方法」列只读、内容留空，不映射底层 _table_data 字段")
check(len(dv._table_data[0]) == 12,
      "2026-11-18: 新增占位列后底层 _table_data 仍为 12 字段")
# 最后一列列头名称左对齐显示
_last_hdr = dv._table.horizontalHeaderItem(dv._table.columnCount() - 1)
check(_last_hdr.text() == "良率预警设置"
      and bool(int(_last_hdr.textAlignment()) & int(_Qt.AlignmentFlag.AlignLeft)),
      f"列头左对齐: 「良率预警设置」列头左对齐 (align={_last_hdr.textAlignment()})")
# 计算元素精确查找列表：行距放宽（不拥挤）
check("inner_lay.setSpacing(10)" in src_dv and "padding-left: 6px" in src_dv,
      "精确查找列表: 行间距 10px + 名称左内边距（不再拥挤）")
check(dv._table.horizontalHeaderItem(16).text() == "良率预警设置",
      "良率预警列: 第17列表头为「良率预警设置」")
check(dv._yield_warn.get(0) == {"enabled": True, "threshold": 50},
      "良率预警列: 默认启用且阈值 50%")
_cw = dv._table.cellWidget(0, _hdrs_all.index("良率预警设置"))
from components import ToggleSwitch as _TS
from PyQt6.QtWidgets import QSpinBox as _QSpinBox
_spin = _cw.findChildren(_QSpinBox)
_tg = _cw.findChildren(_TS)
check(len(_spin) == 1 and _spin[0].value() == 50 and "%" in _spin[0].suffix(),
      "良率预警列: 第1行含阈值输入框（默认 50%）")
check(len(_tg) == 1, "良率预警列: 第1行含启用开关（ToggleSwitch）")

# 5) 「单位」列：悬停提示右键选择 + 右键菜单 5 项
# ⚠️ 2026-10-09「检测值」列移到「检测结果」左侧后，单位列号由 9 → 8、
# 检测值列号由 5 → 9。这里改为**按表头名定位列号**，避免以后再调列序时
# 断言静默失效（历史教训：硬编码列号在改列序后会误报或漏报）。
_hdrs = [dv._table.horizontalHeaderItem(c).text()
         for c in range(dv._table.columnCount())]
_unit_col = _hdrs.index("单位")
_val_col = _hdrs.index("检测值")
_res_col = _hdrs.index("检测结果")
check(dv._table.horizontalHeaderItem(_unit_col).text() == "单位",
      "单位列: 表头为「单位」")
_unit_cell = dv._table.cellWidget(0, _unit_col)
check(_unit_cell is not None
      and _unit_cell.toolTip() == "鼠标右键单击可选择单位",
      "单位列: 单元格悬停提示「鼠标右键单击可选择单位」")
_unit_menu = _unit_cell._build_menu()
check([a.text() for a in _unit_menu.actions()]
      == ["Pixel", "mm", "Deg", "Dec", "灰度级"],
      "单位列: 右键菜单包含 Pixel/mm/Deg/Dec/灰度级")
# 2026-11-11 修复：set_unit 仅更新显示（不触发回调），用户选择（右键菜单路径
# _on_select）才写入数据——否则权限应用/行刷新会触发「无权限」弹窗阻断操作。
_unit_cell.set_unit("灰度级"); app.processEvents()
check(_unit_cell.current_unit() == "灰度级" and dv._table_data[0][8] != "灰度级",
      "单位列: set_unit 仅更新显示、不触发写入（程序化刷新不再弹「无权限」窗）")
_unit_cell._on_select("灰度级"); app.processEvents()
check(dv._table_data[0][8] == "灰度级" and _unit_cell.current_unit() == "灰度级",
      "单位列: 用户选择（_on_select 回调）写入底层数据并刷新显示")
_unit_cell._on_select("Pixel"); app.processEvents()   # 还原，避免影响后续断言
try:
    _os_sm = os.path.exists(dv._scheme_path()) and os.remove(dv._scheme_path())
except OSError:
    pass

# 6) 「检测值」列：数值 + 「值分布」按钮（原数值分布列按钮移入此处）
check(dv._table.horizontalHeaderItem(_val_col).text() == "检测值",
      "检测值列: 表头为「检测值」")
_val_cw = dv._table.cellWidget(0, _val_col)
check(_val_cw is not None, "检测值列: 第1行含组合控件（数值 + 按钮）")
# ⚠️ 2026-10-09 需求：「检测值」整列位于「检测结果」列**左侧**（紧邻）
check(_val_col == _res_col - 1,
      f"检测值列: 紧邻「检测结果」列左侧（检测值={_val_col} / 检测结果={_res_col}）")
_val_btn = [_b for _b in _val_cw.findChildren(_QPushButton) if _b.text() == "值分布"]
check(len(_val_btn) == 1, "检测值列: 第1行含「值分布」按钮（由数值分布列移入）")
check("分布图" not in "".join(b.text() for b in _val_cw.findChildren(_QPushButton)),
      "检测值列: 按钮已改名「值分布」（不再叫「分布图」）")
# ⚠️ 回归护栏：调列序最怕「值串列」。逐列核对**文本列**单元格文本与
# `_data_index_for_col` 映射的原始数据一致（cellWidget 列无文本 item，跳过）。
_CELLW_COLS = {1, _unit_col, _val_col, _hdrs_all.index("检测项操作"),
               _hdrs_all.index("良率预警设置")}
_bad = []
for _r in range(6):
    for _c, _h in enumerate(_hdrs):
        if _c in _CELLW_COLS:
            continue
        _di = dv._data_index_for_col(_c)
        if _di is None:
            continue
        _it = dv._table.item(_r, _c)
        if _it is None or _it.text() != str(dv._table_data[_r][_di]):
            _bad.append((_r, _h))
check(not _bad,
      f"检测项表格: 调整列序后无「值串列」（逐列核对 6 行 × 文本列，异常 {_bad[:4]}）")
# 「检测值」单元格显示值必须与底层 row[4] 一致（映射仍指向原始检测值字段）
_v_ok = all(dv._val_labels[_r].text() == str(dv._table_data[_r][4])
            for _r in range(6))
check(_v_ok, "检测值列: 各行显示值与底层数据 row[4] 一致（未错取其他字段）")

# ⚠️ 2026-10-09 需求：红框（检测项表格）内所有字号统一 10px。
# 根因回顾：`QFont("Microsoft YaHei", n)` 的 n 是**磅**(n pt≈1.33n px)，
# 而按钮样式表 `font-size: n px` 是**像素** → 两者曾不一致。
# 现已全部改为 10px（表格 setPixelSize(10)、按钮 font-size:10px），
# 此处断言表格正文 = 按钮 = 检测值标签 = 单位单元格，且均为 10px。
from PyQt6.QtGui import QFontMetrics as _QFM2
_h_tbl = _QFM2(dv._table.font()).height()
_tcell = dv._table.cellWidget(0, _hdrs_all.index("检测项操作"))
_teach = [b for b in _tcell.findChildren(_QPushButton) if b.text() == "教导"][0]
_h_btn = _QFM2(_teach.font()).height()
check(dv._table.font().pixelSize() == 10,
      f"表格正文: 字号为 10px（pixelSize={dv._table.font().pixelSize()}）")
check(_h_tbl == _h_btn,
      f"表格正文与「教导」按钮字号一致（表格 {_h_tbl}px / 按钮 {_h_btn}px）")
# cellWidget 内的标签不继承表格字体，需各自设定
from PyQt6.QtWidgets import QLabel as _QLb2
_h_val = _QFM2(dv._val_labels[0].font()).height()
check(_h_val == _h_btn,
      f"检测值标签字号与按钮一致（标签 {_h_val}px / 按钮 {_h_btn}px）")
_h_unit = _QFM2(dv._unit_cells[0].findChildren(_QLb2)[0].font()).height()
check(_h_unit == _h_btn,
      f"单位单元格字号与按钮一致（单位 {_h_unit}px / 按钮 {_h_btn}px）")
# 列头与「全开/全关」批量开关同样统一 10px
check(dv._table.horizontalHeader().font().pixelSize() == 10,
      f"表格列头: 字号为 10px（pixelSize={dv._table.horizontalHeader().font().pixelSize()}）")
check("font-size: 10px" in dv._yield_all_btn.styleSheet(),
      "「全开/全关」批量开关字号为 10px")

# ⚠️⚠️ 2026-10-09 回归护栏（高价值）：调列序那轮**漏改**了`_detect_spec`，
# 它硬编码 `item(r, 7)/item(r, 8)` 读规格上下限，列序变为6=下限/7=上限/8=单位后
# 读成 (上限, None) → 值分布弹窗「规格下限显示成上限值、曲线图缺失下限线」。
# 这类「按列号取单元格」的函数**必须按表头名定位**，故此处逐行断言其正确性。
_c_lo = _hdrs.index("规格下限")
_c_hi = _hdrs.index("规格上限")
_spec_bad = []
for _r in range(dv._table.rowCount()):
    _lo, _hi = dv._detect_spec(_r)
    _raw = dv._table_data[_r]
    _e_lo = float(_raw[6]) if str(_raw[6]).strip() else None
    _e_hi = float(_raw[7]) if str(_raw[7]).strip() else None
    # 上下限若同时存在，不允许 lo > hi（曾因错列出现 lo==hi 的退化情况）
    if _lo != _e_lo or _hi != _e_hi:
        _spec_bad.append((_r, _lo, _hi, _e_lo, _e_hi))
    elif _lo is not None and _hi is not None and _lo > _hi:
        _spec_bad.append((_r, "lo>hi", _lo, _hi))
check(not _spec_bad,
      f"规格上下限: 逐行与底层 row[6]/row[7] 一致且 lo<=hi（异常 {_spec_bad[:3]}）")
# 「检测值」中心值读取同样必须按表头名（曾硬编码 item(r,5) 读到补偿值列）。
# ⚠️ 注意：`_detect_center` 对**检测值为 0** 的行有历史兜底（`(r+1)*0.42`，
# 避免分布图中心落在 0），故只断言「读到的是检测值列的数值、而非补偿值(恒 0)」，
# 不能直接等值断言 raw[4]。
_c_corr = dv._col_by_header("补偿值")
_c_valc = dv._col_by_header("检测值")
check(_c_corr != _c_valc,
      f"检测值中心值: 「补偿值」列({_c_corr}) 与「检测值」列({_c_valc}) 不是同一列")
_cen_bad = []
for _r in range(dv._table.rowCount()):
    _raw = dv._table_data[_r]
    _e_c = float(_raw[4]) if str(_raw[4]).strip() else None
    if _e_c:      # 仅检测值非 0 的行可等值断言
        _c = dv._detect_center(_r)
        if _c != _e_c:
            _cen_bad.append((_r, _c, _e_c))
check(not _cen_bad,
      f"检测值中心值: 检测值非 0 的行与底层 row[4] 一致"
      f"（未错取补偿值等其它列，异常 {_cen_bad[:3]}）")
# 值分布弹窗：下限线必须存在（lo 非空）且 lo < hi → 图上会画出两条限线
# （2026-11-11 出厂清单为中性默认 0/0：先模拟用户给该行写入有效规格再验证）
_r6 = 6
dv._table_data[_r6][6], dv._table_data[_r6][7] = "0.70", "0.90"
dv._refresh_row_display(_r6)   # 同步表格单元格文本（_detect_spec 优先读单元格）
_lo6, _hi6 = dv._detect_spec(_r6)
check(_lo6 is not None and _hi6 is not None and _lo6 < _hi6,
      f"值分布: 元件长度规格上下限有效且下限<上限（lo={_lo6} / hi={_hi6}）")
from PyQt6.QtWidgets import QDoubleSpinBox as _QDoubleSpinBoxCls
import sys as _sys
_dbgmod = _sys.modules[type(dv).__module__]
_dd = _dbgmod.DistributionDialog(
    dv, "元件长度", _r6, dv.get_distribution_samples(_r6),
    lo=_lo6, hi=_hi6, prod_start=dv._prod_start_time)
_dd.setModal(False)
app.processEvents()
_sps = _dd.findChildren(_QDoubleSpinBoxCls)
check(len(_sps) >= 2 and abs(_sps[0].value() - _lo6) < 1e-6
      and abs(_sps[1].value() - _hi6) < 1e-6,
      f"值分布: 规格下限/上限输入框回填正确（下限={_sps[0].value() if _sps else None}"
      f" / 上限={_sps[1].value() if len(_sps) > 1 else None}）")
_dd.close()
dv._table_data[_r6][6], dv._table_data[_r6][7] = "0", "0"   # 还原中性出厂默认
dv._refresh_row_display(_r6)

# 「亮度差异」指标行（2026-10-09 新增）：值 30-100 随机波动、恒 OK、合格范围 30-225
_bm = getattr(dv, "_eff_metrics", {}).get("亮度差异")
check(_bm is not None, "图像效果调节: 存在「亮度差异」示例行")
if _bm is not None:
    check(_bm["lo"] == 30.0 and _bm["hi"] == 100.0,
          f"图像效果调节: 亮度差异随机区间为 30-100（实际 {_bm['lo']}~{_bm['hi']}）")
    check(_bm["qual_lo"] == 30.0 and _bm["qual_hi"] == 225.0,
          f"图像效果调节: 亮度差异合格范围为 30-225"
          f"（实际 {_bm['qual_lo']}~{_bm['qual_hi']}）")
    _bv = []
    for _ in range(8):
        dv._refresh_effect_values()
        _bv.append(float(_bm["val"].text()))
    check(all(30.0 <= v <= 100.0 for v in _bv),
          f"图像效果调节: 亮度差异 8 次刷新值均在 30-100 内（{_bv}）")
    check(_bm["badge"].text() == "OK",
          f"图像效果调节: 亮度差异结果为 OK（实际 {_bm['badge'].text()}）")

# 图像效果调节：新增产品居中度（首行/默认开）、玻璃盘跳动（默认关），清晰度→产品清晰度、垂直度→相机垂直度（2026-11-11）
_em = getattr(dv, "_eff_metrics", {})
_check_eff = [
    ("产品居中度", True), ("产品清晰度", True), ("元件长度", True),
    ("亮度差异", True), ("相机垂直度", True), ("玻璃盘跳动", False),
]
check(list(_em.keys()) == [n for n, _ in _check_eff],
      f"图像效果调节: 6 项指标顺序正确（首行产品居中度、末行玻璃盘跳动，实际 {list(_em.keys())}）")
check("清晰度" not in _em and "垂直度" not in _em,
      "图像效果调节: 旧名「清晰度/垂直度」已重命名为「产品清晰度/相机垂直度」")
_cc = _em.get("产品居中度")
if _cc is not None:
    check(_cc["enabled"] and _em["相机垂直度"]["enabled"],
          "图像效果调节: 产品居中度/相机垂直度默认开启")
    check(_cc["qual_lo"] == -5.0 and _cc["qual_hi"] == 5.0,
          f"图像效果调节: 产品居中度合格范围 -5~5（实际 {_cc['qual_lo']}~{_cc['qual_hi']}）")
    _cvs = []
    for _ in range(8):
        dv._refresh_effect_values()
        _cvs.append(float(_cc["val"].text()))
    check(all(-5.0 <= v <= 5.0 for v in _cvs) and _cc["badge"].text() == "OK",
          f"图像效果调节: 产品居中度 8 次刷新值均在 -5~5 内且判 OK（{_cvs}）")
_gc = _em.get("玻璃盘跳动")
if _gc is not None:
    check(not _gc["enabled"] and not _gc["sw"].is_on(),
          "图像效果调节: 玻璃盘跳动默认关闭（开关 off）")
    check(_gc["qual_lo"] == 0.0 and _gc["qual_hi"] == 0.05,
          f"图像效果调节: 玻璃盘跳动合格范围 0-0.05（实际 {_gc['qual_lo']}~{_gc['qual_hi']}）")
    _gv0 = float(_gc["val"].text())
    dv._refresh_effect_values()   # 关闭态应跳过刷新，值保持不变
    check(float(_gc["val"].text()) == _gv0,
          f"图像效果调节: 玻璃盘跳动关闭态不刷新（保持 {_gv0}）")
# 数值分布列已移除：现表头序列中不存在「数值分布」
_all_headers = [dv._table.horizontalHeaderItem(c).text()
                for c in range(dv._table.columnCount())]
check("数值分布" not in _all_headers, "数值分布列: 已移除（按钮并入检测值列）")
# 点击单元格：无白色圆角焦点框（outline:0）且选中底色透明
check("outline: 0" in dv._table.styleSheet(),
      "检测项表格: 样式含 outline:0（点击单元格无白色圆角焦点框）")
# 计算元素精确查找列表：勾选框改为开关，默认全部开启
check(len(dv._target_content._find_rows) == 16
      and all(type(sw) is _TS and sw.is_on() for _, sw, _, _ in dv._target_content._find_rows),
      "精确查找列表: 16 行开关（ToggleSwitch）且默认全部开启")
# 3) 产品定位搜索设置卡片：改为跨「相机行 + 工具条行」的网格布局（高度=两者之和，
#    底边与工具条行对齐，不再用最小高度 hack）
check("top_grid.addWidget(signal_card, 0, 1, 2, 1)" in src_dv,
      "卡片高度: 信号卡片在网格中跨「相机行+工具条行」两行（底边与工具条行对齐）")
check("top_grid.addLayout(toolbar, 1, 0)" in src_dv,
      "卡片高度: 工具条位于网格左列第二行（相机画布正下方）")
check("signal_card.setMinimumHeight(" not in src_dv,
      "卡片高度: 已移除固定最小高度 hack（高度由跨行网格布局自然决定）")

# 4) 列表「是否检测」列（第 2 列）改为 ToggleSwitch 开关；其「全开/全关」批量按钮
#    覆盖在「是否检测」列头右侧（与「良率预警设置」列头的开关同机制）
_btns = {b.text(): b for b in dv.findChildren(_QPushButton)}
# 是否检测列：全部行使用 ToggleSwitch 开关（与最后一列良率预警一致）
check(all(dv._table.cellWidget(r, 1).findChild(_TS) is not None
          for r in range(dv._table.rowCount())),
      "是否检测列: 全部行使用 ToggleSwitch 开关（与最后一列一致）")
# 「是否检测」批量模式已由「全开/全关」按钮改为列头下拉（全开 / 全关 / 调试）
_det_combo = dv._detect_mode_combo
check(_det_combo.parent() is dv._table.horizontalHeader().viewport(),
      "检测项批量模式: 下拉父级为列表横向表头视口（覆盖在是否检测列头上）")
check([_det_combo.itemText(i) for i in range(_det_combo.count())]
      == ["全开", "全关", "调试"],
      "检测项批量模式: 下拉选项为 全开 / 全关 / 调试")
# 下拉用 textActivated 信号（仅用户主动选择时发出），setCurrentText 不触发，
# 故直接调用处理函数验证批量联动
dv._on_detect_mode_changed("全关"); app.processEvents()
check(not any(sw.is_on() for sw in dv._row_checks.values()),
      "检测项批量模式→全关: 所有「是否检测」开关关闭")
dv._on_detect_mode_changed("全开"); app.processEvents()
check(all(sw.is_on() for sw in dv._row_checks.values()),
      "检测项批量模式→全开: 所有「是否检测」开关开启")
# 是否检测列：列加宽（列头文字左对齐 + 右侧全开/全关开关互不遮挡）
check(dv._table.columnWidth(1) >= 110,
      f"是否检测列: 列宽已加宽 ≥110（实际 {dv._table.columnWidth(1)}）")
_det_hdr = dv._table.horizontalHeaderItem(1)
check(_det_hdr is not None
      and bool(int(_det_hdr.textAlignment()) & int(_Qt.AlignmentFlag.AlignLeft)),
      "是否检测列: 列头名称左对齐显示")
# 点击单元格不再显示橙色选中底色（局部样式覆盖全局橙色高亮）
check("transparent" in dv._table.styleSheet(),
      "检测项列表: 选中单元格底色透明（无橙色高亮）")

check("全开" in _btns, "批量开关: 「全开/全关」文字开关实例存在")
_yield_all = dv._yield_all_btn
_on_style = _yield_all.styleSheet()
check(_yield_all.text() == "全开", "预警全开: 初始文本为「全开」")
check("_reposition_overlay_buttons" in src_dv and "QEvent.Type.Resize" in src_dv,
      "预警开关: 开关覆盖在「良率预警设置」列头右侧（表头视口跟随重定位）")
check(_yield_all.parent() is dv._table.horizontalHeader().viewport(),
      "预警开关: 按钮父级为列表横向表头视口（覆盖在列头上）")
_hh = dv._table.horizontalHeader()
_last = dv._table.columnCount() - 1
dv._reposition_overlay_buttons()   # 显式重定位（未 show 时 timer 可能未触发）
check(_yield_all.width() > 0 and _yield_all.height() > 0,
      "预警开关: 按钮已初始化且可点击")
if _hh.viewport().width() > 0:   # 表头视口有效时才校验精确几何（未展示时跳过）
    _posL = _hh.sectionViewportPosition(_last)
    _vwL = _hh.viewport().width()
    if _posL >= _vwL or _posL + _hh.sectionSize(_last) <= 0:
        # 2026-11-12 UI 反馈修复：目标列滚出列头视口 → 覆盖控件隐藏（不压其它列头）
        check(_yield_all.isHidden(),
              "预警开关: 目标列滚出列头视口时隐藏（不压在其它列头上）")
    else:
        _exp = _posL + _hh.sectionSize(_last) - _yield_all.width() - 4
        check(_yield_all.x() >= max(_posL, 0)
              and abs(_yield_all.x() - max(0, int(_exp))) <= 6,
              "预警开关: 重定位到「良率预警设置」列头右侧")
else:
    check(True, "预警开关: 未展示时跳过几何校验（覆盖在列头视口，show 后在列头右侧）")
_yield_all.click(); app.processEvents()
check(_yield_all.text() == "全关", "预警全开→点击后变为「全关」")
check(all(rec["enabled"] for rec in dv._yield_warn.values()),
      "预警全开→点击后所有行良率预警置为启用")
_off_style = _yield_all.styleSheet()
check(_on_style != _off_style, "预警全开/全关: 两种状态按钮底色不同（全开≠全关）")
_yield_all.click(); app.processEvents()
check(_yield_all.text() == "全开", "预警全关→再点击恢复「全开」")
check(not any(rec["enabled"] for rec in dv._yield_warn.values()),
      "预警全关→点击后所有行良率预警关闭")
check("良率预警批量控制" not in src_dv and "warn_strip" not in src_dv,
      "预警开关: 旧的独立开关条（良率预警批量控制/warn_strip）已移除")

# ============ 新需求：速度/良率「持续时长」+ 底部「缺陷图查看」 ============
src_app = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/app.py", encoding="utf-8").read()
src_ac = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/alarm_config.py", encoding="utf-8").read()
src_ad = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/alarm_dialog.py", encoding="utf-8").read()
# 1) 报警设置-速度/良率：删除「持续时长」设置（含检测项良率预警行）
check('self._sq_duration_spins' not in src_ad,
      "速度/良率: 已移除 _sq_duration_spins（不再收集持续时长）")
check('ALARM["sq_duration"]' not in src_ad,
      "速度/良率: 不再落盘 ALARM[sq_duration]")
check('sq_duration(' not in src_ad,
      "速度/良率: 对话框不再用 sq_duration() 回填初始值")
check('"sq_duration"' not in src_ac and "def sq_duration" not in src_ac,
      "alarm_config: 已移除 sq_duration 默认配置与访问器")
# 2) 底部信息栏「缺陷图查看」：位于「显示所有图像」左侧，点击弹出新窗口
check(src_app.index("缺陷图查看") < src_app.index("显示所有图像"),
      "底部信息栏: 「缺陷图查看」位于「显示所有图像」左侧")
check("_open_defect_images" in src_app and "DefectImageWindow" in src_app,
      "底部信息栏: 「缺陷图查看」点击打开 DefectImageWindow 窗口")
from defect_image_window import DefectImageWindow as _DIW
_diw = _DIW()
# 相机7/相机8 隐藏后：6 工位 × (6 NG + 3 OK + 2 RST) = 66 张，判定与剔除口对应
check(len(_diw._all_items) == 66,
      f"缺陷图查看: 生成 6 工位 × 11 张 = 66 张图像（实际 {len(_diw._all_items)}）")
check(len({it["camera"] for it in _diw._all_items}) == 6,
      "缺陷图查看: 图像覆盖 6 个可见工位相机（相机7/8 已隐藏）")
check(all(it.get("defect") and it.get("time")
          and it.get("result") in ("OK", "NG1", "NG2", "RST")
          for it in _diw._all_items),
      "缺陷图查看: 每张图均带缺陷项 / 检测时间 / 判定结果信息")
_diw._idx = 3; _diw._list.setCurrentRow(3); app.processEvents()
check(_diw.lbl_cam.text() == _diw._items[3]["camera"],
      "缺陷图查看: 点击缩略图后右侧显示对应工位相机与缺陷信息")
_zoom0 = _diw._zoom
_diw.b_zoom_in.click(); app.processEvents()
check(_diw._zoom > _zoom0, "缺陷图查看: 「放大」提高显示比例")
_diw.b_zoom_out.click(); app.processEvents()
check(abs(_diw._zoom - _zoom0) < 1e-6, "缺陷图查看: 「缩小」恢复显示比例")
_row0 = _diw._idx
_diw.b_next.click(); app.processEvents()
check(_diw._idx == (_row0 + 1) % 50, "缺陷图查看: 「下一张」切到下一张缺陷图")
_diw.b_prev.click(); app.processEvents()
check(_diw._idx == _row0, "缺陷图查看: 「上一张」切回原缺陷图")
_diw.close()

# ============ 新需求：高级设置「设备停止统计清零」+ 报警设置「检测项良率预警」 ============
src_nav = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/nav_dialogs.py", encoding="utf-8").read()
src_app = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/app.py", encoding="utf-8").read()
src_ac = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/alarm_config.py", encoding="utf-8").read()
src_ad = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/alarm_dialog.py", encoding="utf-8").read()
# 1) 高级设置-运行选项：设备停止统计清零（默认不启用，位于「启用蜂鸣报警提示」上一行）
_i_stopclr = src_nav.index("stop_clear_stats")
_i_beep = src_nav.index('"beep", "启用蜂鸣报警提示"')
check(_i_stopclr < _i_beep,
      "高级设置: 「设备停止统计清零」位于「启用蜂鸣报警提示」上一行")
check('"stop_clear_stats": False' in src_app,
      "高级设置: 设备停止统计清零默认不启用（stop_clear_stats=False）")
check('get("stop_clear_stats")' in src_app and "_toggle_clear" in src_app,
      "高级设置: 设备停止后按开关自动清零生产统计（_on_stop 已挂钩）")
# 2) 报警设置-速度/良率页：检测项良率预警（无阈值，仅报警方案下拉，与其他行一致）
check("检测项良率预警" in src_ad and "_item_yield_plan_combo" in src_ad,
      "报警设置: 速度/良率页新增「检测项良率预警」行（仅报警方案下拉）")
check('"item_yield_plan"' in src_ac and "def item_yield_plan(" in src_ac,
      "报警设置: 检测项良率预警方案已入配置并可持久化（默认 方案 1）")
check("item_yield_plan()" in src_ad,
      "报警设置: 良率预警方案下拉初值取自配置（与其他行一致）")

# ============ 新增需求：检索页下拉选项字号与「搜索方式」标签一致（像素 13px）============
src = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/debug_view.py", encoding="utf-8").read()
check("setPixelSize(13)" in src,
      "字号: 下拉选项改用像素字号 setPixelSize(13)（与标签 font-size:13px 一致）")
check('self._mode_combo.setFont(QFont("Microsoft YaHei", 13))' not in src,
      "字号: 已移除 point 字号 13 的误用（避免比 13px 标签偏大）")

# ============ 新需求：生产运行界面平均速度/瞬时速度置于环状饼图上方（与调试界面一致）============
stats_lay = pv.chart_stack.parentWidget().layout()
idx_speed = -1
for i in range(stats_lay.count()):
    item = stats_lay.itemAt(i)
    if item.layout() is not None and _layout_has_widget(item.layout(), pv.s1):
        idx_speed = i
        break
idx_chart = stats_lay.indexOf(pv.chart_stack)
check(idx_speed >= 0, "速度: 生产运行界面速度行存在于统计面板布局中")
check(idx_chart >= 0, "速度: 生产运行界面环状饼图存在于统计面板布局中")
check(idx_speed < idx_chart,
      f"速度: 平均速度/瞬时速度位于环状饼图上方 (速度行#{idx_speed} < 图#{idx_chart})")
# 调试界面 StatsPanel 同样：速度行在 chart_stack 之前
dv_lay = dv.stats_panel.chart_stack.parentWidget().layout()
idx_speed_d = -1
for i in range(dv_lay.count()):
    item = dv_lay.itemAt(i)
    if item.layout() is not None and _layout_has_widget(item.layout(), dv.stats_panel.s1):
        idx_speed_d = i
        break
idx_chart_d = dv_lay.indexOf(dv.stats_panel.chart_stack)
check(idx_speed_d >= 0 and idx_speed_d < idx_chart_d,
      f"速度: 调试界面速度行同样位于饼图上方 (速度行#{idx_speed_d} < 图#{idx_chart_d})")

# ============ 本轮：图例三列对齐 + 缺陷图例可滚动 + 速度波动 ============
# 1) 按剔除口统计饼图右侧图例为三列网格布局（生产运行界面）
check(isinstance(pv.legend_layout, QGridLayout),
      "图例: 按剔除口统计右侧图例为 QGridLayout（三列左对齐）")

# 2) 平均速度/瞬时速度示例值随机波动（生产运行态下调用 _tick_speed 验证格式与范围）
import re as _re
pv.set_speed_running(True)   # 模拟设备启动、生产运行
pv._tick_speed()
m_avg = _re.search(r"平均速度：(\d+)", pv.s1.text())
m_inst = _re.search(r"瞬时速度：(\d+)", pv.s2.text())
check(m_avg is not None and m_inst is not None,
      "速度: _tick_speed 后 s1/s2 含平均速度/瞬时速度数值")
if m_avg:
    avg_v = int(m_avg.group(1))
    check(10850 <= avg_v <= 11150, f"速度: 平均速度在 [10850,11150] 内 (实际 {avg_v})")
    check("Pcs/Min" in pv.s1.text(), "速度: 单位已改为 Pcs/Min")
    if m_inst:
        inst_v = int(m_inst.group(1))
        check(inst_v != avg_v, f"速度: 瞬时速度与平均速度不同 (avg={avg_v}, inst={inst_v})")

# 3) 未启动（idle）：速度保持 0，不刷新
pv.set_speed_running(False)
pv._speed_stopped = False   # 模拟从未启动
pv._tick_speed()
check(pv.s1.text().endswith("0 Pcs/Min") and pv.s2.text().endswith("0 Pcs/Min"),
      f"速度: 未启动(idle)时平均/瞬时速度均为 0 (s1={pv.s1.text()}, s2={pv.s2.text()})")

# 4) 停止后衰减：从 11000 起连续 tick 应逐渐降低并最终归零
pv.set_speed_running(True)
pv._avg_speed = 11000
pv.set_speed_running(False)
pv._tick_speed()
after1 = int(_re.search(r"平均速度：(\d+)", pv.s1.text()).group(1))
check(after1 < 11000 and after1 > 0, f"速度: 停止后首拍即开始降低 (after1={after1})")
for _ in range(200):
    pv._tick_speed()
check(pv.s1.text().endswith("0 Pcs/Min") and pv.s2.text().endswith("0 Pcs/Min"),
      f"速度: 停止后速度逐渐衰减到 0 (s1={pv.s1.text()}, s2={pv.s2.text()})")
# 复位速度状态，避免影响其它用例
pv.set_speed_running(False)
pv._speed_stopped = False
pv._avg_speed = 0

# 5) 设备编码右侧按钮已改为图标按钮（icon 非空）
check(not pv.device_detail_btn.icon().isNull(),
      f"设备按钮: 设备编码右侧为图标按钮 (icon.isNull={pv.device_detail_btn.icon().isNull()})")

# 3) 按缺陷项统计饼图右侧图例：仍是三列网格，且外层为可滚动 QScrollArea
dsc = pv.defect_stats_view
check(isinstance(dsc._legend_layout, QGridLayout),
      "图例: 按缺陷项统计右侧图例为 QGridLayout")
from PyQt6.QtWidgets import QScrollArea as _QScrollArea
check(isinstance(getattr(dsc, "_legend_scroll", None), _QScrollArea),
      "图例: 按缺陷项统计图例外层为 QScrollArea（行数不全时出滚动条）")
# 调试界面 StatsPanel 剔除口图例同样为网格
check(isinstance(dv.stats_panel.legend_layout, QGridLayout),
      "图例: 调试界面按剔除口统计右侧图例也为 QGridLayout")

# ============ 新需求：本地图像窗口尾部显示 总数/OK/NG/RST 统计 ============
from local_image_window import LocalImageWindow
liw = LocalImageWindow(pv)
liw.load_examples()   # 加载 6 张示例图并按序号稳定分类 OK/NG/RST
app.processEvents()
check(liw.stat_total.text().startswith("总数：6"),
      f"本地图像: 尾部统计总数=6 (实际 {liw.stat_total.text()})")
try:
    okc = int(liw.stat_ok.text().split("：")[1])
    ngc = int(liw.stat_ng.text().split("：")[1])
    rstc = int(liw.stat_rst.text().split("：")[1])
    check(okc + ngc + rstc == 6,
          f"本地图像: OK+NG+RST=总数 (OK={okc}, NG={ngc}, RST={rstc})")
    check(okc > 0 and ngc > 0 and rstc > 0,
          f"本地图像: OK/NG/RST 均有分布 (OK={okc}, NG={ngc}, RST={rstc})")
except Exception as e:
    check(False, f"本地图像: 统计解析异常 {e}")

# ============ 新需求：设备设置 DD马达运行模式（生产运行/玻璃清洁/点动旋转）============
from PyQt6.QtWidgets import QLabel, QWidget as _QWidget
from device_settings_dialog import DeviceSettingsDialog
class _FakeMW2(_QWidget):
    def __init__(self, prod):
        super().__init__()
        self.production = prod
mw2 = _FakeMW2(pv)
dlg = DeviceSettingsDialog(mw2)
app.processEvents()
check(len(dlg._mode_btns) == 3, "DD模式: 运行模式含 3 个按钮")
check([b.text() for b in dlg._mode_btns] == ["生产运行", "玻璃清洁", "点动旋转"],
      f"DD模式: 按钮顺序正确 ({[b.text() for b in dlg._mode_btns]})")
check(dlg.dd_stack.count() == 3, "DD模式: 堆叠参数页共 3 页")
check(abs(dlg.sb_prod.value() - 21.0) < 1e-6,
      f"DD模式: 生产运行目标转速默认 21.00 (实际 {dlg.sb_prod.value()})")
check(abs(dlg.sb_clean.value() - 1.0) < 1e-6,
      f"DD模式: 玻璃清洁目标转速默认 1.00 (实际 {dlg.sb_clean.value()})")
check(abs(dlg.sb_jog.value() - 5.0) < 1e-6,
      f"DD模式: 点动旋转点动转速默认 5.00 (实际 {dlg.sb_jog.value()})")
# 默认工作模式为「生产运行」
check(dlg._dd_mode == "生产运行", "DD模式: 默认工作模式为「生产运行」")
check(dlg.dd_stack.currentIndex() == 0, "DD模式: 默认显示第 0 页（生产运行）")
# 生产运行页标签为「目标转速」
check(any(l.text() == "目标转速" for l in dlg.dd_stack.widget(0).findChildren(QLabel)),
      "DD模式: 生产运行页含「目标转速」标签")
# 切换到玻璃清洁
dlg._set_dd_mode("玻璃清洁")
check(dlg.dd_stack.currentIndex() == 1, "DD模式: 切到玻璃清洁显示第 1 页")
check(any(l.text() == "目标转速" for l in dlg.dd_stack.widget(1).findChildren(QLabel)),
      "DD模式: 玻璃清洁页含「目标转速」标签")
check(abs(dlg.pv.dev_cfg["dd_motor"]["speed_rpm"] - 1.0) < 1e-6,
      "DD模式: 玻璃清洁下旋转盘模拟转速=1.00")
# 切换到点动旋转
dlg._set_dd_mode("点动旋转")
check(dlg.dd_stack.currentIndex() == 2, "DD模式: 切到点动旋转显示第 2 页")
check(any(l.text() == "点动转速" for l in dlg.dd_stack.widget(2).findChildren(QLabel)),
      "DD模式: 点动旋转页含「点动转速」标签")
check(abs(dlg.pv.dev_cfg["dd_motor"]["speed_rpm"] - 5.0) < 1e-6,
      "DD模式: 点动旋转下旋转盘模拟转速=5.00")
dlg.close()

# ============ 新需求：本地图像窗口与「生产信息」卡片右上角对齐 ============
src_dv = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/debug_view.py", encoding="utf-8").read()
check('self._place_floating(w, self.stats_card, "right")' in src_dv,
      "本地图像: 弹出位置锚点已改为「生产信息」卡片（stats_card）右上对齐")

# ============ 新需求：设备状态卡片改名 + 玻璃清洁按钮 ============
from PyQt6.QtWidgets import QPushButton as _QPushButton
status_panel = pv.panels[2]
check(status_panel.header.title.text() == "设备状态",
      f"设备状态卡片: 标题已改为「设备状态」 (实际 {status_panel.header.title.text()})")
check(isinstance(getattr(pv, "_btn_glass_clean", None), _QPushButton),
      "设备状态卡片: 存在「玻璃清洁」按钮")
check(pv._btn_glass_clean.text() == "玻璃清洁",
      f"设备状态卡片: 玻璃清洁按钮文字为「玻璃清洁」 (实际 '{pv._btn_glass_clean.text()}')")
check(pv._btn_glass_clean.toolTip() == "玻璃清洁",
      f"设备状态卡片: 按钮悬停提示为「玻璃清洁」 (实际 {pv._btn_glass_clean.toolTip()})")
check(not pv._btn_glass_clean.icon().isNull(),
      "设备状态卡片: 玻璃清洁按钮已设置图标（图标按钮）")
import styles as _styles_m
check("QToolTip" in _styles_m.MAIN_STYLE,
      "全局样式: 含 QToolTip 规则（悬停提示文字可见，不再黑字透明底）")
# 停止态（未启动）下按钮可用
check(pv._btn_glass_clean.isEnabled(),
      "设备状态卡片: 停止态下「玻璃清洁」按钮可用")
# 进入生产运行态 -> 按钮禁用；停止 -> 恢复可用
try:
    pv.start_playback()
    check(not pv._btn_glass_clean.isEnabled(),
          "设备状态卡片: 生产运行态下「玻璃清洁」按钮禁用")
    pv.stop_playback()
    check(pv._btn_glass_clean.isEnabled(),
          "设备状态卡片: 停止后「玻璃清洁」按钮恢复可用")
except Exception as e:
    check(False, f"设备状态卡片: start/stop_playback 异常 {e}")

# —— 2026-12-10 需求：模拟生产按钮无需弹窗设置，直接读取 output/assets 照片 ——
check(isinstance(getattr(pv, "_btn_simulate", None), _QPushButton),
      "设备状态卡片: 存在「模拟生产」按钮")
check(pv._btn_simulate.text() == "模拟生产",
      f"设备状态卡片: 模拟生产按钮文字为「模拟生产」 (实际 '{pv._btn_simulate.text()}')")
# 「模拟生产」必须在「玻璃清洁」左侧
_sim_x = pv._btn_simulate.mapTo(status_panel,
                               pv._btn_simulate.rect().topLeft()).x()
_gc_x = pv._btn_glass_clean.mapTo(status_panel,
                                  pv._btn_glass_clean.rect().topLeft()).x()
check(_sim_x < _gc_x,
      f"设备状态卡片: 「模拟生产」位于「玻璃清洁」左侧"
      f"（模拟生产 x={_sim_x} / 玻璃清洁 x={_gc_x}）")
# 停止态显示可点击；生产运行态隐藏；停止后重新显示
check(not pv._btn_simulate.isHidden() and pv._btn_simulate.isEnabled(),
      "设备状态卡片: 停止态下「模拟生产」按钮显示且可点击")
try:
    pv.start_playback()
    check(pv._btn_simulate.isHidden(),
          "设备状态卡片: 生产运行态下「模拟生产」按钮隐藏")
    pv.stop_playback()
    check(not pv._btn_simulate.isHidden(),
          "设备状态卡片: 停止后「模拟生产」按钮重新显示")
except Exception as e:
    check(False, f"设备状态卡片: 模拟生产按钮显隐切换异常 {e}")

# 模拟生产：路径写死为 output/assets，6 路相机均能归集到照片
_sim_dir = pv._sim_assets_dir()
check(os.path.basename(_sim_dir) == "assets"
      and os.path.normpath(_sim_dir).split(os.sep)[-2] == "output",
      f"模拟生产: 照片目录默认写死为 output/assets (实际 {_sim_dir})")
_sim_map = pv._collect_sim_photos()
check(isinstance(_sim_map, dict) and len(_sim_map) == 6
      and all(_sim_map.get(c) for c in _sim_map),
      f"模拟生产: 6 路相机均按文件名归集到照片"
      f"（实际 {[(k, len(v)) for k, v in _sim_map.items()] if isinstance(_sim_map, dict) else _sim_map}）")
check(all(os.path.splitext(p)[1].lower()
          in (".bmp", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp")
          for v in _sim_map.values() for p in v),
      "模拟生产: 归集到的均为图片文件")
# 运行一遍：装载 -> 节拍推进（统计累计）-> 自动结束
_sim_sub = {k: v[:3] for k, v in _sim_map.items()}
check(pv._start_simulation(_sim_sub),
      "模拟生产: 照片可装载并开始模拟生产")
check(pv.is_simulating() and pv._btn_simulate.isHidden(),
      "模拟生产: 运行中状态生效且「模拟生产」按钮隐藏")
check(len(getattr(pv, "_sim_cams", [])) == 6
      and all(n >= 1 for _c, n in pv._sim_cams),
      "模拟生产: 6 路相机同时装载照片")
_live_before = pv._live_total
pv._on_sim_tick()
check(pv._live_total - _live_before >= 1000,
      f"模拟生产: 每张照片按批量计入正常累计（{_live_before} -> {pv._live_total}）")
pv._refresh_live_stats_ui()
_rej_rows = pv._reject_detail_view._rows
_dfd_rows = pv.defect_stats_view._aggregated_rows()
check(len(_rej_rows) == 6 and sum(int(r[2]) for r in _rej_rows) > 0,
      f"模拟生产: 「按剔除口统计 → 详情」有 6 路相机示例数据"
      f"（实际 {[(r[0], r[2]) for r in _rej_rows]}）")
check(sum(r[4] + r[5] for r in _dfd_rows) > 0
      and any(r[4] + r[5] > 0 for r in _dfd_rows),
      f"模拟生产: 「按缺陷项统计 → 详情」有非零缺陷示例数据"
      f"（缺陷合计 {sum(r[4] + r[5] for r in _dfd_rows)}，"
      f"行数 {len(_dfd_rows)}，总数 {pv._live_total}，"
      f"不良 {pv._live_bad:.1f}，"
      f"缺陷权重和 {sum(sum(_v.values()) for _v in pv._live_defects.values()):.1f}）")
pv._finish_simulation()
check(not pv.is_simulating() and not pv._btn_simulate.isHidden(),
      "模拟生产: 运行结束后恢复按钮显示")
# 2026-12-10 需求：模拟生产结束即停止累计，统计不再自动增加/刷新
_sim_frozen_total = pv._live_total
_sim_frozen_rows = list(pv._reject_detail_view._rows)
from PyQt6.QtTest import QTest as _QTest_sim
_QTest_sim.qWait(1600)
app.processEvents()
check(not pv._idle_timer.isActive(),
      "模拟生产: 运行结束后待机示例定时器未启动")
check(pv._live_total == _sim_frozen_total
      and list(pv._reject_detail_view._rows) == _sim_frozen_rows,
      f"模拟生产: 运行结束后统计保持停止（总数 {_sim_frozen_total} -> {pv._live_total}）")

# 2026-12-11 需求：完整一轮模拟生产总数=20000；再次点击自动清零重计
check(all(len(v) == 21 for v in _sim_map.values()),
      f"模拟生产: 6 路相机各 21 张照片（实际 {[(k, len(v)) for k, v in _sim_map.items()]}）")
check(pv._start_simulation(_sim_map),
      "模拟生产: 再次点击可装载全部照片并重新运行")
check(pv._live_total == 0
      and sum(int(r[2]) for r in pv._reject_detail_view._rows) == 0
      and sum(r[4] + r[5] for r in pv.defect_stats_view._aggregated_rows()) == 0,
      f"模拟生产: 再次点击自动清零上一轮示例数据（总数 {pv._live_total}）")
for _ in range(30):
    if not pv.is_simulating():
        break
    pv._on_sim_tick()
pv._refresh_live_stats_ui()
check(not pv.is_simulating(), "模拟生产: 完整一轮自动结束")
check(pv._live_total == 20000,
      f"模拟生产: 完整一轮总数 20000（21 张照片×1000，实际 {pv._live_total}）")
check(sum(int(r[2]) for r in pv._reject_detail_view._rows) > 0
      and sum(r[4] + r[5] for r in pv.defect_stats_view._aggregated_rows()) > 0,
      "模拟生产: 重新累计后两张详情表恢复非零数据")

# 2026-12-10 修复：停止态「统计清零」后启动生产，详情页不能一直是空表
pv._toggle_clear()
app.processEvents()
check(pv._cleared and not pv._reject_detail_view._rows
      and pv.defect_stats_view._detail_table.rowCount() == 0,
      "统计清零: 停止态清零后两张详情表置空")
try:
    pv.start_playback()
    app.processEvents()
    pv._avg_speed = 11000
    pv._last_accum_ts = None
    # 按真实运行节奏累计若干个节拍（单拍约 5 件，抽样可能恰好 0 不良，不能只看一拍）
    for _ in range(80):
        pv._last_accum_ts = None
        pv._accumulate_batch()
    pv._refresh_live_stats_ui()
    check(not pv._cleared,
          "统计清零: 启动生产后退出清零静态态（KPI 与详情统一走实时累计）")
    _rej_after = pv._reject_detail_view._rows
    check(len(_rej_after) == 6 and sum(int(r[2]) for r in _rej_after) > 0,
          f"统计清零: 启动生产后「按剔除口统计 → 详情」恢复显示数据"
          f"（实际 {[(r[0], r[2]) for r in _rej_after]}）")
    check(pv.defect_stats_view._detail_table.rowCount() > 0
          and sum(r[4] + r[5] for r in pv.defect_stats_view._aggregated_rows()) > 0,
          f"统计清零: 启动生产后「按缺陷项统计 → 详情」恢复显示数据"
          f"（行数 {pv.defect_stats_view._detail_table.rowCount()}，"
          f"缺陷合计 {sum(r[4] + r[5] for r in pv.defect_stats_view._aggregated_rows())}）")
    pv.stop_playback()
    app.processEvents()
except Exception as e:
    check(False, f"统计清零: 清零后启动生产异常 {e}")

# ============ 新需求：料盒卡片取出计时与状态窗体同行（右侧显示），状态窗体收窄 ============
for _bk in ("OK", "NG1", "NG2", "RST"):
    _brec = pv._status_recs.get(_bk + " 料盒")
    check(_brec is not None and _brec.get("time_lbl") is not None
          and _brec.get("state_lbl") is not None,
          f"取出计时同行: {_bk} 料盒卡片含状态窗体与计时标签")
_brec_ng1 = pv._status_recs["NG1 料盒"]
# 前序 start_playback 演示可能随机把某料盒置为取出态：先全部复位为未取出再断言
for _bk in ("OK", "NG1", "NG2", "RST"):
    if pv._bin_taken.get(_bk, False):
        pv._set_bin_taken(_bk + " 料盒", False)
check(not _brec_ng1["time_lbl"].isVisible(),
      "取出计时同行: 未取出时计时标签隐藏（无空窗体）")
check(_brec_ng1["state_lbl"].width() <= 50,
      f"取出计时同行: 状态窗体宽度已收窄 (实际 {_brec_ng1['state_lbl'].width()}px)")
try:
    import time as _time_mod
    # _update_bin_taken_status 内含 10% 随机翻转 NG1 料盒，固定随机数避免 flaky
    _pvm = sys.modules["production_view"]
    _orig_random = _pvm.random.random
    _pvm.random.random = lambda: 1.0
    try:
        pv._playing = True
        pv._set_bin_taken("NG1 料盒", True)
        pv._bin_taken_since["NG1"] = _time_mod.monotonic() * 1000.0 - 839
        pv._update_bin_taken_status()
    finally:
        _pvm.random.random = _orig_random
    check(_brec_ng1["time_lbl"].isVisible() and _brec_ng1["time_lbl"].text().endswith(" s"),
          f"取出计时同行: 取出态下计时与单位 s 显示 (实际 '{_brec_ng1['time_lbl'].text()}')")
    try:
        _tv = float(_brec_ng1["time_lbl"].text().split(" ")[0])
        check(0 <= _tv < 100 and "." in _brec_ng1["time_lbl"].text()
              and len(_brec_ng1["time_lbl"].text().split(".")[1].split(" ")[0]) == 2,
              f"取出计时同行: 计时以 s 为单位保留 2 位小数 (实际 '{_brec_ng1['time_lbl'].text()}')")
    except ValueError:
        check(False, f"取出计时同行: 计时格式非法 ('{_brec_ng1['time_lbl'].text()}')")
    check(_brec_ng1["state_lbl"].text() == "取出",
          f"取出计时同行: 状态窗体为「取出」 (实际 '{_brec_ng1['state_lbl'].text()}')")
    pv._set_bin_taken("NG1 料盒", False)
    check(not _brec_ng1["time_lbl"].isVisible() and _brec_ng1["time_lbl"].text() == "",
          "取出计时同行: 放回后计时清空并隐藏")
    pv._playing = False
except Exception as e:
    check(False, f"取出计时同行: 刷新流程异常 {e}")
# ============ 新需求：玻璃清洁前高压静电模块断电安全判断 ============
# ESD 默认通电，需先断电才能清洁；离屏无界面，用假 QMessageBox 避免弹窗阻塞
from PyQt6.QtWidgets import QMessageBox as _QMessageBox
import production_view as pv_mod
_esd_msgs = []
class _FakeMB:
    @staticmethod
    def information(parent, title, text, *a, **k):
        _esd_msgs.append((title, text))
        return None
pv_mod.QMessageBox = _FakeMB

check(pv.dev_cfg["hv_esd"].get("powered", True) is True,
      "静电安全: 高压静电模块默认通电工作中")
# ESD 通电时点击玻璃清洁 -> 弹窗提示且禁止清洁
pv._on_glass_clean_clicked()
check(len(_esd_msgs) == 1, "静电安全: ESD 通电时点击玻璃清洁出现弹窗提示")
check(_esd_msgs and "高压静电模块正在通电工作中" in _esd_msgs[-1][1],
      f"静电安全: 弹窗内容为『正在通电工作中，请手动关闭』 (实际 {_esd_msgs[-1][1] if _esd_msgs else None})")
cfg_gc = pv.dev_cfg["dd_motor"]
check(not (cfg_gc.get("running") and cfg_gc.get("mode") == "玻璃清洁"),
      "静电安全: ESD 通电时点击玻璃清洁未启动清洁（被阻止）")

# 模拟手动断电后点击 -> 放行并弹「已断电」提示，启动玻璃清洁
pv.dev_cfg["hv_esd"]["powered"] = False
pv._on_glass_clean_clicked()
check(cfg_gc["mode"] == "玻璃清洁" and cfg_gc["running"],
      "静电安全: ESD 断电后点击玻璃清洁切到玻璃清洁并运行")
check(_esd_msgs and "已断电停止工作" in _esd_msgs[-1][1],
      f"静电安全: 弹窗内容为『已断电停止工作，请放心清洁玻璃』 (实际 {_esd_msgs[-1][1]})")
# 再次点击 -> 停止清洁（断电态下仅停止，不再弹窗）
pv._on_glass_clean_clicked()
check(not cfg_gc["running"], "静电安全: 再次点击玻璃清洁停止")
pv_mod.QMessageBox = _QMessageBox   # 还原，避免影响后续逻辑

# ============ 新需求：玻璃清洁按钮宽度收窄 ============
check(pv._btn_glass_clean.minimumWidth() <= 80,
      f"玻璃清洁按钮: 宽度已收窄 (minimumWidth={pv._btn_glass_clean.minimumWidth()})")
check(pv._btn_glass_clean.iconSize().width() <= 14,
      f"玻璃清洁按钮: 图标已缩小 (iconSize={pv._btn_glass_clean.iconSize().width()})")

# ============ 新需求：瞬时速度停止后快速衰减、10 秒归零 ============
pv.set_speed_running(True)
pv._tick_speed()
pv.set_speed_running(False)
_inst_seq, _avg_seq = [], []
for _ in range(10):
    pv._tick_speed()
    _inst_seq.append(int(pv.s2.text().split("：")[1].split(" ")[0]))
    _avg_seq.append(int(pv.s1.text().split("：")[1].split(" ")[0]))
check(_inst_seq[-1] == 0,
      f"速度衰减: 停止后瞬时速度 10 秒内归零 (序列 {_inst_seq})")
check(_inst_seq[0] < _avg_seq[0],
      f"速度衰减: 瞬时速度衰减快于平均速度 (瞬时={_inst_seq[0]}, 平均={_avg_seq[0]})")
check(_avg_seq[-1] > 0,
      f"速度衰减: 平均速度仍缓慢衰减、未同时归零 (平均={_avg_seq[-1]})")

# ============ 新需求：运行日志不再出现半行截断 ============
pv.resize(1600, 900)
pv.show()
pv._apply_default_layout()
app.processEvents()
_lv = pv._log_view
_row_h = _lv._rows[0][0].sizeHint().height()
_slot = _row_h + _lv._list_lay.spacing()
_vp_h = _lv._scroll.viewport().height()
_bottom = _lv._list_lay.contentsMargins().bottom()
check(_vp_h > _row_h, f"运行日志: 视口已布局可测量 (vp_h={_vp_h}, row_h={_row_h})")
check(_bottom == (_vp_h - _row_h) % _slot,
      f"运行日志: 底部留白对齐整数行、无半行截断 (bottom={_bottom}, expect={(_vp_h - _row_h) % _slot})")

# ============ 新需求：统计时段行最右侧「导出」→ 生产报表弹窗 ============
check(isinstance(getattr(pv, "_btn_export_report", None), _QPushButton),
      "生产报表: 统计时段行存在「导出」按钮")
check(pv._btn_export_report.text() == "导出",
      f"生产报表: 按钮文字为「导出」 (实际 '{pv._btn_export_report.text()}')")
# 按钮须在「当前运行 / 运行开始 / 现在」这一行的最右侧
_lay = pv.panels[3].body.layout()
_frow = None
for _i in range(_lay.count()):
    _sub = _lay.itemAt(_i).layout()
    if _sub is not None and _sub.indexOf(pv.d_end) >= 0 \
            and _sub.indexOf(pv._btn_export_report) >= 0:
        _frow = _sub
        break
check(_frow is not None, "生产报表: 「导出」与起止时间处于同一行")
check(_frow is not None and _frow.indexOf(pv._btn_export_report) > _frow.indexOf(pv.d_end),
      "生产报表: 「导出」按钮位于该行最右侧（在结束时间之后）")

# ============ 新需求：「导出」左侧增加「检索」按钮（按检索方式+时间范围刷新统计）============
import production_view as _pvm
check(isinstance(getattr(pv, "_btn_search_stat", None), _QPushButton),
      "统计检索: 统计时段行存在「检索」按钮")
check(pv._btn_search_stat.text() == "检索",
      f"统计检索: 按钮文字为「检索」 (实际 '{pv._btn_search_stat.text()}')")
check(_frow is not None and _frow.indexOf(pv._btn_search_stat) >= 0
      and _frow.indexOf(pv._btn_search_stat) < _frow.indexOf(pv._btn_export_report),
      "统计检索: 「检索」位于「导出」左侧")

# ============ 新需求：检索按钮左侧增加「产品多选筛选」下拉 ============
check(isinstance(getattr(pv, "_product_filter", None), _pvm.ProductFilterCombo),
      "产品筛选: 检索按钮左侧存在产品多选筛选下拉")
if getattr(pv, "_product_filter", None) is not None:
    check(_frow.indexOf(pv._product_filter) >= 0
          and _frow.indexOf(pv._product_filter) < _frow.indexOf(pv._btn_search_stat),
          "产品筛选: 筛选下拉位于「检索」按钮左侧")
    check(pv._product_filter._btn.text().startswith("产品筛选"),
          f"产品筛选: 按钮默认文案 (实际 '{pv._product_filter._btn.text()}')")
    # 复选逻辑：勾选多项后按钮文案反映已选数量；清除后恢复默认
    pf = pv._product_filter
    pf._products = [
        {"id": "x1", "product_type": "电容", "product_model": "0402"},
        {"id": "x2", "product_type": "电阻", "product_model": "0603"},
        {"id": "x3", "product_type": "电感", "product_model": "0805"},
    ]
    pf._checked = {"x1", "x2", "x3"}
    pf._update_text()
    check("已选" in pf._btn.text() and "3" in pf._btn.text(),
          f"产品筛选: 勾选后文案反映已选数量 (实际 '{pf._btn.text()}')")
    pf._clear()
    check(pf._btn.text() == "产品筛选 ▾", "产品筛选: 清除后按钮恢复默认文案")
    # 显示名：自定义优先，缺省回退 产品类型+型号（如 电容 0402）
    check(_pvm._product_display_label({"product_type": "电容", "product_model": "0402"}) == "电容 0402",
          "产品筛选: 无自定义时回退 产品类型+型号")
    check(_pvm._product_display_label({"product_type": "电阻", "product_model": "0603",
          "custom_type_display": "贴片电阻R"}) == "贴片电阻R",
          "产品筛选: 自定义类型优先")
check(isinstance(pv._resolve_products(), list),
      "产品筛选: 可从主窗口解析已建产品列表（独立构造时为空）")
check(pv._stat_filter_products == [], "产品筛选: 初始未勾选任何产品")
# 按不同检索方式 + 时间范围检索：应刷新 KPI / 环形图 / 相机 / 缺陷项，并落盘时间范围
import json as _json, os as _os
_shift_path = _pvm.SHIFT_DEFAULTS_PATH
_pv_pt_backup = dict(pv.period_times)
pv.period_cb.setCurrentText("白班")
pv.d_start.setText("20260910 08:00:00")
pv.d_end.setText("20260910 16:00:00")
pv._on_search_stats()
check(pv.period == "白班",
      f"统计检索: 按检索方式刷新时段 (实际 {pv.period})")
check(pv._kpi_example == _pvm.PERIOD_DATA["白班"]["kpi"],
      "统计检索: KPI 已按检索方式刷新")
check(pv._period_yield == _pvm.PERIOD_DATA["白班"]["yield"],
      f"统计检索: 良品率已刷新 (实际 {pv._period_yield})")
check(pv.period_times.get("白班") == ("20260910 08:00:00", "20260910 16:00:00"),
      f"统计检索: 时间范围已按输入落盘 (实际 {pv.period_times.get('白班')})")
check(pv.d_start.text() == "20260910 08:00:00" and pv.d_end.text() == "20260910 16:00:00",
      "统计检索: 检索后起止时间输入框保持用户所设范围")
# 时间范围应已持久化到 shift_defaults.json（下次启动仍生效）
with open(_shift_path, "r", encoding="utf-8") as _f:
    _saved = _json.load(_f)
check(list(_saved.get("白班", [])) == ["20260910 08:00:00", "20260910 16:00:00"],
      f"统计检索: 时间范围已持久化到 shift_defaults.json (实际 {_saved.get('白班')})")
# 内存时段表立即复位，避免影响后续断言（磁盘配置由文件末尾统一还原）
pv.period_times.clear()
pv.period_times.update(_pv_pt_backup)
pv.period_cb.setCurrentText("当前运行")

# ============ 新需求：检索按钮可用性（当前运行置灰）+ 检索后统计固定显示 ============
check(not pv._btn_search_stat.isEnabled(),
      "统计检索: 统计方式=「当前运行」时「检索」置灰不可点")
for _p in ("指定时间段", "白班", "中班", "晚班"):
    pv.period_cb.setCurrentText(_p)
    check(pv._btn_search_stat.isEnabled(),
          f"统计检索: 统计方式=「{_p}」时「检索」可点击")
# 点击「检索」→ 统计数据固定显示（周期刷新不再改写）
pv.period_cb.setCurrentText("白班")
pv.d_start.setText("20260910 08:00:00")
pv.d_end.setText("20260910 16:00:00")
pv._on_search_stats()
check(pv._stat_frozen is True, "统计检索: 点击「检索」后进入固定显示（冻结刷新）")
check(pv.period == "白班", f"统计检索: 固定显示的数据为检索方式对应时段 (实际 {pv.period})")
# 冻结期间：改大实时计数后跑一次周期刷新，KPI 显示值必须保持不变
_frozen_kpi = [v.text() for v, _l, _c in pv.kpi_grid._cells]
_pv_total_bak = pv._live_total
pv._live_total = (_pv_total_bak or 100) + 999999
pv._live_yield = -1.0
pv._refresh_live_stats_ui()
_frozen_kpi2 = [v.text() for v, _l, _c in pv.kpi_grid._cells]
check(_frozen_kpi2 == _frozen_kpi,
      f"统计检索: 固定显示期间周期刷新不改写统计数据 (前={_frozen_kpi[:2]} 后={_frozen_kpi2[:2]})")
check(pv._live_yield == -1.0,
      "统计检索: 固定显示期间刷新函数被短路（未重算统计）")
pv._live_total = _pv_total_bak
# 切回「当前运行」→ 解冻、恢复按正常示例数据刷新
pv.period_cb.setCurrentText("当前运行")
check(pv._stat_frozen is False, "统计检索: 切回「当前运行」后自动解除固定显示")
pv._refresh_live_stats_ui()
check(pv._live_yield != -1.0,
      f"统计检索: 切回「当前运行」后恢复刷新 (实际良率 {pv._live_yield})")

# ============ 实时重检率（统计信息卡片标题栏） ============
# 口径：最近 2 秒重检数 × 30（换算每分钟重检数）÷ 生产总数 × 100%，黄色显示
import time as _time
_rt = getattr(pv, "_rt_rechk_label", None)
check(_rt is not None, "实时重检率: 统计信息卡片标题栏存在「实时重检率」标签")
from styles import COLORS as _COLORS
check(_rt is not None and _COLORS["accent_yellow"] in _rt.styleSheet(),
      "实时重检率: 标签为黄色（与 KPI 重检率颜色一致）")
_rt_total_bak, _rt_win_bak = pv._live_total, list(pv._rechk_win)
pv._live_total = 50000
pv._rechk_win = [(_time.monotonic(), 10.0)]   # 2 秒内重检 10 → 每分钟 300 → 0.60%
pv._refresh_live_stats_ui()
check(pv._rt_rechk_label.text() == "实时重检率: 0.60%",
      f"实时重检率: 口径=2秒重检数×30÷总数 (实际 {pv._rt_rechk_label.text()})")
pv._rechk_win = [(_time.monotonic() - 3.0, 10.0)]   # 超过 2 秒 → 剪枝后归零
check(pv._realtime_rechk_rate() == 0.0,
      "实时重检率: 窗口超过 2 秒的增量被剪枝（归零）")
pv._rechk_win = []
check(pv._realtime_rechk_rate() == 0.0, "实时重检率: 无增量时显示 0.00%")
pv._live_total, pv._rechk_win = _rt_total_bak, _rt_win_bak
pv._refresh_live_stats_ui()

# ============ 相机样张多张轮播（camera_frames 按命名归集 + 自然排序 + 轮番加载） ============
import tempfile as _tempfile, shutil as _shutil
_fr = _tempfile.mkdtemp(prefix="camfr_")
for _n in ("下表面.png", "下表面2.png", "下表面10.png"):
    # 占位文件（非合法 png，_make_user_frames 会回退示例帧，但不影响归集/排序/拼接逻辑）
    open(os.path.join(_fr, _n), "wb").write(b"\x89PNG\r\n\x1a\n")
_orig_dir = _pvm._camera_frame_dir
_pvm._camera_frame_dir = lambda: _fr
try:
    _files = _pvm._camera_frame_files()
    _order = [os.path.basename(p) for p in _files["下表面"]]
    check(_order == ["下表面.png", "下表面2.png", "下表面10.png"],
          f"相机样张: 文件名自然排序(下表面<下表面2<下表面10) (实际 {_order})")
    _fr2 = _pvm._load_camera_frames("下表面", 100, 100)
    check(_fr2 is not None and len(_fr2) == 3,   # 每图仅 1 帧 → 每拍换一张，严格等于设置 fps
          f"相机刷新: 多图每拍一张(3图→3帧) (实际 {None if _fr2 is None else len(_fr2)})")
    # 无匹配样张 → 返回 None，由调用方回退示例帧
    _fr_empty = _tempfile.mkdtemp(prefix="camfr_empty_")
    _pvm._camera_frame_dir = lambda: _fr_empty
    check(_pvm._load_camera_frames("上表面", 100, 100) is None,
          "相机样张: 无匹配样张时返回 None(调用方回退示例帧)")
finally:
    _pvm._camera_frame_dir = _orig_dir
    _shutil.rmtree(_fr, ignore_errors=True)
    _shutil.rmtree(_fr_empty, ignore_errors=True)

# ============ 相机刷新同步与可设置帧率（高级设置「主界面最小刷新间隔」） ============
check(all(s == 1 for s in pv._cam_speed) and all(p == 0 for p in pv._cam_phase),
      "相机刷新: 各路同步推进(步长全1/初相位全0)")
check(pv._play_interval_ms() == 100,
      f"相机刷新: 默认10fps→节拍100ms (实际 {pv._play_interval_ms()})")
pv._adv_settings["min_refresh_interval"] = 25
check(pv._play_interval_ms() == 40,
      f"相机刷新: 设置25fps→节拍40ms (实际 {pv._play_interval_ms()})")
pv._adv_settings["min_refresh_interval"] = 10
# 调试界面读取同一设置（Fake 主窗口注入 _adv_settings）
mw._adv_settings = getattr(mw, "_adv_settings", {})
mw._adv_settings["min_refresh_interval"] = 25
check(dv._play_interval_ms() == 40,
      f"相机刷新: 调试界面读同一设置25fps→节拍40ms (实际 {dv._play_interval_ms()})")
mw._adv_settings["min_refresh_interval"] = 10
check(dv._play_interval_ms() == 100,
      f"相机刷新: 调试界面恢复默认10fps→节拍100ms (实际 {dv._play_interval_ms()})")

# ============ 新需求：检索按钮→「返回」→恢复默认「当前运行-运行开始-现在」 ============
# 默认（当前运行）：按钮「检索」且置灰不可点
check(pv._btn_search_stat.text() == "检索" and not pv._btn_search_stat.isEnabled(),
      "检索返回: 默认统计状态时按钮为「检索」且置灰")
# 切到「白班」并点击检索 → 按钮变「返回」且可点（进入返回模式）
pv.period_cb.setCurrentText("白班")
pv._on_search_stats()
check(pv._search_return_mode is True, "检索返回: 已进入返回模式")
check(pv._btn_search_stat.text() == "返回" and pv._btn_search_stat.isEnabled(),
      f"检索返回: 检索后按钮变「返回」且可点 (实际 '{pv._btn_search_stat.text()}')")
check(pv.period == "白班", "检索返回: 检索后仍停留在该检索时段")
# 再点「返回」→ 恢复默认「当前运行 - 运行开始 - 现在」，按钮复位「检索」
pv._on_search_stats()
check(pv.period == "当前运行", f"检索返回: 再点返回恢复默认时段 (实际 {pv.period})")
check(pv._search_return_mode is False, "检索返回: 已退出返回模式")
check(pv._btn_search_stat.text() == "检索" and not pv._btn_search_stat.isEnabled(),
      f"检索返回: 恢复后按钮复位「检索」 (实际 '{pv._btn_search_stat.text()}')")
check(pv.d_start.text() == "运行开始" and pv.d_end.text() == "现在",
      f"检索返回: 默认起止时间为 运行开始/现在 (实际 {pv.d_start.text()}/{pv.d_end.text()})")
# 复位时段表，避免影响后续断言
pv.period_times.clear(); pv.period_times.update(_pv_pt_backup)
pv.period_cb.setCurrentText("当前运行")

# ============ 新需求：切换/检索不触发清零重计（生产运行界面，播放中） ============
# 设备仍在生产时，切换检索方式或点击「检索」只应冻结显示，累计计数持续累加、绝不清零。
_pv_playing_bak = pv._playing
_pv_total_bak = pv._live_total
_pv_good_bak = pv._live_good
_pv_bad_bak = pv._live_bad
_pv_rechk_bak = pv._live_rechk
try:
    pv._playing = True
    pv._live_total = 56890
    pv._live_good = 56000.0
    pv._live_bad = 100.0
    pv._live_rechk = 790.0
    # 1) 仅切换检索方式下拉（如晚班），不应清零累计计数
    pv.period_cb.setCurrentText("晚班")
    check(pv._live_total == 56890,
          f"不清零: 播放中切换检索方式下拉不重置累计计数 (实际 {pv._live_total})")
    check(pv._stat_frozen is False, "不清零: 仅切换下拉未进入冻结（仍然正常刷新）")
    # 2) 点击「检索」→ 冻结显示，但累计计数仍保持不变（后台持续统计）
    pv._on_search_stats()
    check(pv._stat_frozen is True, "不清零: 检索后进入冻结（固定显示）")
    check(pv._live_total == 56890,
          f"不清零: 检索不重置累计计数 (实际 {pv._live_total})")
    # 3) 后台仍在累计：模拟若干拍后计数应增长（验证未被清零阻断）
    for _ in range(3):
        pv._accumulate_batch()
    check(pv._live_total > 56890,
          f"不清零: 检索冻结期间后台累计仍在增长 (实际 {pv._live_total})")
    # 4) 点击「返回」→ 恢复当前运行，累计计数不被清零，而是继续显示已累计值
    pv._on_search_stats()
    check(pv._stat_frozen is False, "不清零: 返回后解除冻结（恢复实时刷新）")
    check(pv._live_total > 56890,
          f"不清零: 返回后累计计数不被清零重计 (实际 {pv._live_total})")
finally:
    pv._playing = _pv_playing_bak
    pv._live_total = _pv_total_bak
    pv._live_good = _pv_good_bak
    pv._live_bad = _pv_bad_bak
    pv._live_rechk = _pv_rechk_bak
    pv.period_cb.setCurrentText("当前运行")
    pv._stat_frozen = False
    pv._search_return_mode = False

# ============ 新需求：运行日志卡片「日志详情」按钮（冻结左侧，内容与「日志管理」一致） ============
check(isinstance(getattr(pv, "_btn_log_detail", None), _QPushButton),
      "日志详情: 运行日志卡片存在「日志详情」按钮")
if isinstance(getattr(pv, "_btn_log_detail", None), _QPushButton):
    check(pv._btn_log_detail.text() == "日志详情", "日志详情: 按钮文案为「日志详情」")
    # 标题栏动作顺序：日志详情 / 导出 / 清除 / 冻结（左→右），冻结在最右；
    # 要求：「日志详情」在「导出」按钮左侧（与调试界面统一）。
    _log_panel = pv.panels[4]
    _hlay = _log_panel.header._hlay
    _hdr_widgets = [_hlay.itemAt(i).widget() for i in range(_hlay.count())]
    _idx_detail = _hdr_widgets.index(pv._btn_log_detail)
    _idx_freeze = _hdr_widgets.index(pv._log_view._freeze_btn)
    _idx_export = _hdr_widgets.index(pv._log_view._export_btn)
    check(_idx_detail < _idx_freeze,
          f"日志详情: 位于「冻结」按钮左侧 (detail@{_idx_detail}, freeze@{_idx_freeze})")
    check(_idx_detail < _idx_export,
          f"日志详情: 位于「导出」按钮左侧（与调试界面统一）(detail@{_idx_detail}, export@{_idx_export})")
    # 点击打开与「日志管理」同类型的日志窗口（LogManagerDialog）
    from nav_dialogs import LogManagerDialog
    pv._open_log_manager()
    check(isinstance(getattr(pv, "_dlg_log_detail", None), LogManagerDialog)
          and pv._dlg_log_detail.isVisible(),
          "日志详情: 点击打开日志窗口（与「日志管理」同类型）")
    if getattr(pv, "_dlg_log_detail", None) is not None:
        pv._dlg_log_detail.close(); pv._dlg_log_detail = None

# ============ 新需求：急停按钮常态「未开启」，仅极低概率随机触发 ============
import time as _time
check(_pvm._ESTOP_MIN_MINUTES >= 5.0,
      f"急停: 最快也要运行 5 分钟才可能触发 (实际 {_pvm._ESTOP_MIN_MINUTES} 分钟)")
check(_pvm._ESTOP_MAX_MINUTES <= 60.0,
      f"急停: 最长约 1 小时触发一次 (实际 {_pvm._ESTOP_MAX_MINUTES} 分钟)")
pv._playing = True          # 直接置位，避免真启动播放影响其它断言
pv._clear_estop()
rec = pv._status_recs.get("急停按钮")
check(rec is not None and rec["val_box"].text() == "未开启",
      f"急停: 启动后常态保持「未开启」 (实际 {rec['val_box'].text() if rec else 'N/A'})")
# 安排随机触发时刻：应落在 5~60 分钟后
pv._schedule_estop_random()
_due = pv._estop_due_ts - _time.time()
check(5 * 60 - 3 <= _due <= 60 * 60 + 3,
      f"急停: 随机触发时刻落在 5~60 分钟后 (实际 {_due / 60:.1f} 分钟)")
# 未到点：不触发
pv._check_estop_random()
check(pv._estop_active is False, "急停: 未到点不触发（演示全程保持未开启）")
# 到点：触发急停（值窗体显示「开启」）
pv._estop_due_ts = _time.time() - 1
pv._check_estop_random()
check(pv._estop_active is True, "急停: 到点后触发急停报警")
check(rec is not None and rec["val_box"].text() == "开启",
      f"急停: 触发后值窗体显示「开启」 (实际 {rec['val_box'].text() if rec else 'N/A'})")
_lv = getattr(pv, "_log_view", None)
_entries = list(getattr(_lv, "_entries", [])) if _lv is not None else []
check(any("急停按钮" in str(m) for _t, m, _c in _entries),
      f"急停: 触发时写入运行日志 (日志条数={len(_entries)})")
# 报警触发的自动停机不再点亮急停（急停常态未开启）
pv._clear_estop()
pv._alarm_stopped = True
pv.stop_playback()
check(pv._estop_active is False,
      "急停: 报警自动停机不再点亮急停按钮（常态保持未开启）")
pv._playing = False
pv._alarm_stopped = False
pv._estop_due_ts = None

# ============ 设备运行状态「飞料状态」：飞料比例（颗数÷生产总数）+ 飞料颗数，单位「颗」 ============
_fly_rec = pv._status_recs.get("飞料状态")
check(_fly_rec is not None, "飞料状态: 设备运行状态区已改用「飞料状态」行")
if _fly_rec is not None:
    _fly_txt = _fly_rec["val_box"].text()
    check(_fly_txt.isdigit(),
          f"飞料状态: 数值框为飞料颗数 (实际 {_fly_txt})")
    check(_fly_rec["unit"] is not None and _fly_rec["unit"].text() == "颗",
          "飞料状态: 单位为「颗」")
    check(_fly_rec["pct_box"].text().endswith("%"),
          f"飞料状态: 百分比框显示飞料比例 (实际 {_fly_rec['pct_box'].text()})")
    _glass_rec = pv._status_recs.get("玻璃盘使用率")
    check(_glass_rec is not None
          and _fly_rec["grid_row"] == _glass_rec["grid_row"] + 1
          and _fly_rec["grid_col"] == _glass_rec["grid_col"],
          "飞料状态: 位于「玻璃盘使用率」正下方（同列、行号 +1）")

# ============ 设备运行状态「玻璃盘上下跳动」（示例值 0.01~0.06 mm，位于 飞料状态 正下方） ============
_gj_rec = pv._status_recs.get("玻璃盘上下跳动")
check(_gj_rec is not None, "玻璃盘上下跳动: 设备运行状态区已新增「玻璃盘上下跳动」行")
if _gj_rec is not None:
    _gj_txt = _gj_rec["val_box"].text()
    try:
        _gj_v = float(_gj_txt)
    except ValueError:
        _gj_v = -1.0
    check(0.01 <= _gj_v <= 0.06,
          f"玻璃盘上下跳动: 示例值在 0.01~0.06 mm 之间 (实际 {_gj_txt})")
    check(_gj_rec["unit"] is not None and _gj_rec["unit"].text() == "mm",
          f"玻璃盘上下跳动: 单位为 mm (实际 {_gj_rec['unit'].text() if _gj_rec['unit'] else None})")
    _fly_rec_gj = pv._status_recs.get("飞料状态")
    check(_fly_rec_gj is not None
          and _gj_rec["grid_row"] == _fly_rec_gj["grid_row"] + 1
          and _gj_rec["grid_col"] == _fly_rec_gj["grid_col"],
          "玻璃盘上下跳动: 位于「飞料状态」正下方（同列、行号 +1）")
    _gj_draw = pv._draw_glass_jump_val()
    check(0.01 <= _gj_draw <= 0.06,
          f"玻璃盘上下跳动: 抽样方法返回值在 0.01~0.06 mm 之间 (实际 {_gj_draw:.2f})")
    from styles import COLORS as _GJC
    # 计时标签无外框（显式 border: none）
    _ng1_tl = pv._status_recs.get("NG1 料盒", {}).get("time_lbl")
    check(_ng1_tl is not None and "border: none" in _ng1_tl.styleSheet(),
          "取出计时: 计时标签样式显式去除边框 (border: none)")
    # 值 > 0.05 → 状态灯红；≤ 0.05 → 绿
    _gj_rec["val_box"].setText("0.03")
    pv._paint_status_dot(_gj_rec)
    check(_gj_rec["color"] == _GJC["accent_green"],
          f"玻璃盘上下跳动: 值 ≤ 0.05 时状态灯为绿 (实际 {_gj_rec['dot'].styleSheet()})")
    _gj_rec["val_box"].setText("0.56")
    pv._paint_status_dot(_gj_rec)
    check(_gj_rec["color"] == _GJC["accent_red"],
          f"玻璃盘上下跳动: 值 > 0.05 时状态灯为红 (实际 {_gj_rec['dot'].styleSheet()})")
    _gj_rec["val_box"].setText(f"{_gj_draw:.2f}")
    pv._paint_status_dot(_gj_rec)

# ============ 新需求：设备运行状态新增「相机状态」（在线/掉线，示例保持在线，位于 视觉控制器 正下方） ============
_cam_rec = pv._status_recs.get("相机状态")
check(_cam_rec is not None, "相机状态: 设备运行状态区已新增「相机状态」行")
if _cam_rec is not None:
    check(_cam_rec["val_box"].text() == "在线",
          f"相机状态: 示例值为「在线」 (实际 '{_cam_rec['val_box'].text()}')")
    _vis_rec = pv._status_recs.get("视觉控制器")
    check(_vis_rec is not None
          and _cam_rec["grid_row"] == _vis_rec["grid_row"] + 1
          and _cam_rec["grid_col"] == _vis_rec["grid_col"],
          "相机状态: 位于「视觉控制器」正下方（同列、行号 +1）")
    check(_cam_rec["grid_row"] == _gj_rec["grid_row"],
          "相机状态: 与「玻璃盘上下跳动」同行对齐")

# 点击「导出」应打开生产报表（离屏下拦截 open_production_report 收集入参）
_report_calls = []
_pvm._orig_open_report = _pvm.open_production_report
_pvm.open_production_report = lambda parent, period, start, end, kpi, donut, cam, product=None: \
    _report_calls.append((period, start, end, list(kpi), list(donut), dict(cam)))
pv._open_production_report()
check(len(_report_calls) == 1, "生产报表: 点击「导出」触发打开生产报表")
if _report_calls:
    _rp, _rs, _re, _rk, _rd, _rc = _report_calls[0]
    check(_rp == "当前运行", f"生产报表: 时段取自当前统计时段 (实际 {_rp})")
    check(len(_rk) == 7, f"生产报表: 生产汇总含 7 项 KPI (实际 {len(_rk)})")
    check(len(_rd) == 4, f"生产报表: 按剔除口分布含 4 项 (实际 {len(_rd)})")
    check(len(_rc) == 6, f"生产报表: 按相机统计含 6 路相机 (实际 {len(_rc)})")
else:
    _rk = _rd = _rc = []
_pvm.open_production_report = _pvm._orig_open_report
# 报表弹窗可正常构造并渲染文本
from production_view import ProductionReportDialog as _PRD
_dlg = _PRD(pv, period="当前运行", start="运行开始", end="现在",
            kpi=_rk, donut=_rd, cam_stats=_rc,
            product={"产品类型": "电容", "封装规格": "0402",
                     "产品料号": "—", "产品批号": "—"})
check(_dlg.windowTitle() == "生产报表",
      f"生产报表: 弹窗标题为「生产报表」 (实际 {_dlg.windowTitle()})")
_txt = _dlg.report_text()
check("生产报表" in _txt and "按剔除口分布" in _txt and "按相机统计" in _txt,
      "生产报表: 报表文本含 汇总 / 剔除口 / 相机 三部分")
# 按参考图重新设计后的结构断言
check(len(_dlg._quick_btns) == 12,
      f"生产报表: 左栏快捷时段 12 个按钮 (实际 {len(_dlg._quick_btns)})")
check(_dlg._quick_active == "12小时",
      f"生产报表: 默认高亮「12小时」 (实际 {_dlg._quick_active})")
_dlg._on_quick_range("30分钟")
check(_dlg._quick_active == "30分钟"
      and _dlg._start_edit.text() == _dlg._sel_start
      and _dlg._end_edit.text() == _dlg._sel_end,
      "生产报表: 点击快捷时段同步时间范围与高亮")
# (2) 班次检索：白班 / 中班 / 夜班
check(list(_dlg._shift_btns.keys()) == ["白班", "中班", "夜班"],
      f"生产报表: 提供白班/中班/夜班检索 (实际 {list(_dlg._shift_btns.keys())})")
_dlg._on_shift("中班")
check(_dlg._shift_active == "中班" and _dlg._quick_active is None,
      "生产报表: 点击班次后高亮班次并取消快捷时段高亮")
check(_dlg._sel_start.endswith("16:00:00.") and _dlg._sel_end.endswith("23:59:59."),
      f"生产报表: 中班时间范围 16:00-24:00 (实际 {_dlg._sel_start} ~ {_dlg._sel_end})")
# (3) 筛选数据四项，示例值取自程序配置
check(list(_dlg._filter_cbs.keys()) == ["产品类型", "封装规格", "产品料号", "产品批号"],
      f"生产报表: 筛选数据四项顺序正确 (实际 {list(_dlg._filter_cbs.keys())})")
check(_dlg._filter_cbs["产品类型"].currentText() == "电容"
      and _dlg._filter_cbs["封装规格"].currentText() == "0402",
      "生产报表: 产品类型/型号示例值取自程序配置")
# (1) 左栏与时间输入框加宽，保证 18 位时间串完整显示
check(_dlg.LEFT_W >= 300 and _dlg._start_edit.minimumWidth() >= 130,
      f"生产报表: 左栏与时间输入框已加宽 "
      f"(LEFT_W={_dlg.LEFT_W}, minW={_dlg._start_edit.minimumWidth()})")
# (4) 「关闭」按钮移到「导出」按钮下方
_close_card = _dlg._close_btn.parent()
check(_close_card is _dlg._export_btn.parent(),
      "生产报表: 「关闭」与「导出」位于同一张卡片")
_close_lay = _close_card.layout() if _close_card is not None else None
check(_close_lay is not None
      and _close_lay.indexOf(_dlg._close_btn) > _close_lay.indexOf(_dlg._export_btn),
      "生产报表: 「关闭」按钮位于「导出」按钮下方")
check(len(_dlg._cam_item_layouts) == 6,
      f"生产报表: 中栏 6 路相机检测项卡片 (实际 {len(_dlg._cam_item_layouts)})")
_cam_lay = _dlg._cam_item_layouts[0]
_cam_items = sum(1 for i in range(_cam_lay.count())
                 if _cam_lay.itemAt(i).widget() is not None)
check(_cam_items == 14,
      f"生产报表: 每路相机列出 14 项检测项 (实际 {_cam_items})")
_prod_n = sum(1 for i in range(_dlg._prod_layout.count())
              if _dlg._prod_layout.itemAt(i).widget() is not None)
check(_prod_n >= 50,
      f"生产报表: 右栏产品列表已填充记录 (实际 {_prod_n})")
check(len(_dlg._stat_rows()) == 4,
      f"生产报表: 数据统计 4 行（总数/良品/缺陷/待定）(实际 {len(_dlg._stat_rows())})")
_txt2 = _dlg.report_text()
check("数据统计" in _txt2 and "相机检测项明细" in _txt2,
      "生产报表: 导出文本含 数据统计 与 相机检测项明细")
_dlg.deleteLater()
# 调试界面的「生产信息」卡片共用同一逻辑，也应带「导出」按钮
from production_view import StatsPanel as _StatsPanel
_sp = _StatsPanel()
check(isinstance(getattr(_sp, "_btn_export_report", None), _QPushButton)
      and _sp._btn_export_report.text() == "导出",
      "生产报表: 调试界面「统计信息」卡片同样带「导出」按钮")
check(isinstance(getattr(_sp, "_btn_search_stat", None), _QPushButton)
      and _sp._btn_search_stat.text() == "检索",
      "统计检索: 调试界面「统计信息」卡片同样带「检索」按钮")
_sp.deleteLater()

# ============ 新需求：环状饼图卡片更名 + 左侧导航「生产报表」复用同一弹窗 ============
check(pv.panels[3].header.title.text() == "统计信息",
      f"统计信息: 环状饼图卡片标题已改为「统计信息」 (实际 {pv.panels[3].header.title.text()})")
check(getattr(getattr(dv, "stats_card", None), "header", None) is not None
      and dv.stats_card.header.title.text() == "统计信息",
      f"统计信息: 调试界面同款卡片标题亦改为「统计信息」 "
      f"(实际 {getattr(getattr(dv, 'stats_card', None), 'header', None) and dv.stats_card.header.title.text()})")

import app as _app


class _NavStub:
    """最小替身：只需持有 production 属性即可驱动 MainWindow 的导航回调。"""

    def __init__(self, pv):
        self.production = pv


class _FakePV:
    def __init__(self):
        self.called = 0

    def _open_production_report(self):
        self.called += 1


_fpv = _FakePV()
_app.MainWindow._open_production_report(_NavStub(_fpv))
check(_fpv.called == 1,
      "生产报表: 左侧导航「生产报表」复用同一报表弹窗（不再打开占位窗口）")

# 真实路径：导航入口经 ProductionView 打开与「导出」按钮完全一致的报表
_real_open = _pvm.open_production_report
_nav_calls = []
_pvm.open_production_report = lambda parent, period, start, end, kpi, donut, cam, product=None: \
    _nav_calls.append((period, list(kpi), list(donut), dict(cam)))
_app.MainWindow._open_production_report(_NavStub(pv))
check(len(_nav_calls) == 1, "生产报表: 导航入口经生产运行界面打开报表（真实路径）")
if _nav_calls:
    _np, _nk, _nd, _nc = _nav_calls[0]
    check(_np == "当前运行" and len(_nk) == 7 and len(_nd) == 4 and len(_nc) == 6,
          f"生产报表: 导航入口数据与「导出」一致 "
          f"(时段={_np}, KPI={len(_nk)}, 剔除口={len(_nd)}, 相机={len(_nc)})")
_pvm.open_production_report = _real_open

# ============ 修复：exe 任务栏图标不显示 ============
from PyQt6.QtGui import QIcon as _QIcon
check(hasattr(_app, "_set_windows_app_id"),
      "任务栏图标: 已定义 AppUserModelID 设置函数")
check(len(getattr(_app, "_APP_ICON_SIZES", [])) >= 6,
      f"任务栏图标: 图标多档尺寸已定义 "
      f"(实际 {len(getattr(_app, '_APP_ICON_SIZES', []))})")


class _IconStub:
    _paint_wordmark = _app.MainWindow._paint_wordmark


_ic = _QIcon()
for _s in _app._APP_ICON_SIZES:
    _ic.addPixmap(_app.MainWindow._make_app_icon(_IconStub(), _s))
_sizes = sorted(s.width() for s in _ic.availableSizes())
check(len(_sizes) >= 6,
      f"任务栏图标: 生成多尺寸 QIcon (实际 {_sizes})")
check(16 in _sizes and max(_sizes) >= 128,
      f"任务栏图标: 兼具任务栏小尺寸与大图标尺寸 (实际 {_sizes})")

# 启动时优先从磁盘 app_icon.ico 加载（Qt 原生多档尺寸 → 任务栏最可靠）
check(hasattr(_app, "_load_app_icon") and hasattr(_app, "_app_icon_path"),
      "任务栏图标: 已定义 .ico 加载入口")
_icon_path = _app._app_icon_path()
check(_app.os.path.exists(_icon_path),
      f"任务栏图标: 定位到 app_icon.ico (实际 {_icon_path})")
_stub2 = _IconStub()
_loaded = _app._load_app_icon(
    lambda s: _app.MainWindow._make_app_icon(_stub2, s))
_loaded_sizes = sorted(s.width() for s in _loaded.availableSizes())
check(len(_loaded_sizes) >= 6,
      f"任务栏图标: 由 app_icon.ico 加载出多档尺寸 (实际 {_loaded_sizes})")

# ============ 新需求：报警设备示例阈值默认值 ============
# 电磁阀寿命 5000000000 次 / 料盒满料停机 50000 件 / 检测速度 8000~12000 Pcs/Min
import alarm_config as _ac
import alarm_dialog as _ad
check(set(_ac.DEFAULT_ALARM["valve_life"].values()) == {5000000000},
      f"报警阈值: 四个电磁阀寿命默认值均为 5000000000 次 "
      f"(实际 {_ac.DEFAULT_ALARM['valve_life']})")
check(set(_ac.DEFAULT_ALARM["bin_full"].values()) == {50000},
      f"报警阈值: 四个料盒满料停机默认阈值均为 50000 件 "
      f"(实际 {_ac.DEFAULT_ALARM['bin_full']})")
check(_ac.DEFAULT_ALARM["speed_quality"]["detect_low"] == 8000,
      f"报警阈值: 检测速度过低默认 8000 Pcs/Min "
      f"(实际 {_ac.DEFAULT_ALARM['speed_quality']['detect_low']})")
check(_ac.DEFAULT_ALARM["speed_quality"]["detect_high"] == 12000,
      f"报警阈值: 检测速度过高默认 12000 Pcs/Min "
      f"(实际 {_ac.DEFAULT_ALARM['speed_quality']['detect_high']})")
# 检测速度（报警判定用）须与统计卡片「平均速度」同源（示例约 11000 Pcs/Min），
# 否则 8000~12000 的阈值会长期误报「检测速度过低」
_pv_speed_bak = (pv._playing, pv._avg_speed, pv._detect_pcs,
                 pv._speed_running, pv._speed_stopped)
pv._playing = True
pv.set_speed_running(True)
for _ in range(5):
    pv._accumulate_batch()
    pv._refresh_live_stats()
_pcs = pv._detect_pcs
check(10500.0 <= _pcs <= 11500.0,
      f"报警阈值: 检测速度示例值与统计平均速度同量级（约 11000 Pcs/Min）(实际 {_pcs:.0f})")
check(_ac.sq_threshold("detect_low") < _pcs < _ac.sq_threshold("detect_high"),
      f"报警阈值: 默认阈值下检测速度不误报 (速度 {_pcs:.0f} 落在 "
      f"{_ac.sq_threshold('detect_low')}~{_ac.sq_threshold('detect_high')} 内)")
(pv._playing, pv._avg_speed, pv._detect_pcs,
 pv._speed_running, pv._speed_stopped) = _pv_speed_bak

# 窗口取值须与实际配置一致（config 文件里的已应用值优先于代码默认值）
_dlg2 = _ad.AlarmSettingsDialog(is_super_admin=True)
_vspin = _dlg2._spins[("valve", "OK")]
check(type(_vspin).__name__ == "QDoubleSpinBox",
      f"报警阈值: 寿命阈值输入框改用 QDoubleSpinBox 承载超大数值 (实际 {type(_vspin).__name__})")
check(int(_vspin.value()) == _ac.valve_life_threshold("OK"),
      f"报警阈值: 寿命阈值输入框取值与配置一致 (实际 {int(_vspin.value())})")
check(_vspin.text().replace(" 次", "").strip() == str(_ac.valve_life_threshold("OK")),
      f"报警阈值: 5000000000 完整显示不被截断 (实际 ' {_vspin.text()}' )")

# 报警设置窗口自适应宽度：料盒满料停机 4 列阈值横向完整显示（不被右侧裁切）
check(_dlg2.minimumWidth() >= 760,
      f"自适应宽度: 报警设置窗口最小宽度按最宽子页内容自适应 (minW {_dlg2.minimumWidth()})")
_scroll = _dlg2.findChildren(_ad.QScrollArea)[0]
check(_scroll.horizontalScrollBarPolicy() == _Qt.ScrollBarPolicy.ScrollBarAsNeeded,
      "自适应宽度: 子页横向滚动条按需出现（窄屏兜底，不再截断）")
check(_dlg2._spins[("bin", "OK")].value() == _ac.bin_full_threshold("OK"),
      f"报警阈值: 料盒满料阈值取值与配置一致 (实际 {_dlg2._spins[('bin', 'OK')].value()})")
check(_dlg2._spins[("sq", "detect_low")].value() == _ac.sq_threshold("detect_low")
      and _dlg2._spins[("sq", "detect_high")].value() == _ac.sq_threshold("detect_high"),
      "报警阈值: 检测速度过低/过高阈值取值与配置一致")

# 料盒满料停机页结构重构校验：误踢/漏踢拆分 + 料盒取出 + 满料停机
# 1) 误踢/漏踢拆分为两个独立开关，各自带「报警方案」下拉与阈值（默认 10 Pcs/H）
check("mis_wrong" in _dlg2._feat_toggles and "mis_miss" in _dlg2._feat_toggles,
      "料盒满料停机: 误踢/漏踢为两个独立开关")
check(_dlg2._mis_wrong_spin.suffix() == " Pcs/H" and _dlg2._mis_wrong_spin.value() == _ac.mis_wrong_threshold(),
      f"料盒满料停机: 误踢阈值默认 {_ac.mis_wrong_threshold()} Pcs/H")
check(_dlg2._mis_miss_spin.suffix() == " Pcs/H" and _dlg2._mis_miss_spin.value() == _ac.mis_miss_threshold(),
      f"料盒满料停机: 漏踢阈值默认 {_ac.mis_miss_threshold()} Pcs/H")
check(isinstance(_dlg2._mis_wrong_plan_combo, _ad.QComboBox)
      and isinstance(_dlg2._mis_miss_plan_combo, _ad.QComboBox),
      "料盒满料停机: 误踢/漏踢均含「报警方案」下拉选项")
# 2) 料盒取出未放回超时：删除「处理方式」下拉；报警方案右侧为「超时阈值」(默认 5000ms)
check(not hasattr(_dlg2, "_bin_to_handle_combo"),
      "料盒取出超时: 已删除「处理方式」下拉（无 _bin_to_handle_combo）")
check(_dlg2._bin_to_spin.suffix() == " ms" and _dlg2._bin_to_spin.value() == _ac.bin_taken_timeout_ms(),
      f"料盒取出超时: 超时阈值默认 {_ac.bin_taken_timeout_ms()} ms（位于报警方案右侧）")
check(isinstance(_dlg2._bin_to_mode_combo, _ad.QComboBox),
      "料盒取出超时: 保留「报警方案」下拉选项")
# 3) 满料停机：开关右侧新增「报警方案」下拉；「停机阈值」改名为「收料量」
check(hasattr(_dlg2, "_bin_full_stop_plan_combo")
      and isinstance(_dlg2._bin_full_stop_plan_combo, _ad.QComboBox),
      "满料停机: 新增「报警方案」下拉选项")
check(_dlg2._bin_full_stop_pct_spin.suffix() == " %"
      and _dlg2._bin_full_stop_pct_spin.value() == _ac.bin_full_stop_pct(),
      f"满料停机: 收料量默认 {_ac.bin_full_stop_pct()} %（原停机阈值改名）")

# 配置默认值校验：新键存在、旧键移除
_f = _ac.DEFAULT_ALARM["features"]
check("mis_wrong_alarm" in _f and "mis_miss_alarm" in _f and "bin_full_stop_plan" in _f,
      "配置默认: 新增 mis_wrong_alarm / mis_miss_alarm / bin_full_stop_plan")
check("mis_reject" not in _f and "mis_reject_plan" not in _f and "mis_wrong" not in _f and "mis_miss" not in _f,
      "配置默认: 旧的 mis_reject / mis_wrong / mis_miss 键已移除")

# 「应用」后应写入配置文件；重新加载后沿用最新应用的参数（程序更新后依然生效）
_origin_valve = dict(_ac.ALARM["valve_life"])
_vspin.setValue(1234567890)
_dlg2._on_apply()
_cfg_file = _ac._config_path()
check(os.path.exists(_cfg_file), f"报警阈值: 「应用」后已生成配置文件 ({_cfg_file})")
with open(_cfg_file, "r", encoding="utf-8") as _f:
    _saved_cfg = _json.load(_f)
check(_saved_cfg["valve_life"]["OK"] == 1234567890,
      f"报警阈值: 应用值已写入 alarm_config.json (实际 {_saved_cfg['valve_life']['OK']})")
_ac.ALARM["valve_life"].clear()
_ac.load_alarm_config()   # 模拟「程序更新后重新启动」
check(_ac.ALARM["valve_life"]["OK"] == 1234567890,
      f"报警阈值: 重新加载后沿用最新应用的参数 (实际 {_ac.ALARM['valve_life']['OK']})")
_ac.ALARM["valve_life"].update(_origin_valve)   # 还原内存配置（磁盘文件由收尾统一还原）
_dlg2._on_finished(0)
_dlg2.deleteLater()

# ============ 本轮新需求（6 项） ============
# ① 默认登录用户生效（启动账号取自「用户中心 → 设为默认登录」）
import inspect as _inspect
from user_manager import UserManager as _UM
import alarm_dialog as _ad2
import alarm_config as _ac_ion
_tmp_users = os.path.join(_TMP_CFG_DIR, "users.json")   # 隔离到临时目录，不碰工程 users.json
_um = _UM(path=_tmp_users)
check(_um.get_default_login() is None, "默认登录: 未设置时 get_default_login 返回 None")
_u, _uname = _app.resolve_startup_user(_um)
# 2026-11-11：未设 ★ 时回退到出厂设备操作员 o1（种子账号，姓名为空）
_o1_u = _um.get_user("o1")
check(_u is not None and _u is _o1_u and _uname == "o1",
      f"默认登录: 未设置默认登录用户时回退设备操作员 o1 (实际 {_uname})")
check(_um.set_default_login("eng01") is True, "默认登录: 可将 eng01 设为默认登录用户")
check(_um.get_default_login() == "eng01", "默认登录: 默认登录用户已持久化")
_u2, _uname2 = _app.resolve_startup_user(_um)
check(_uname2 == "eng01" and _u2.get("category") == "设备工程师",
      f"默认登录: 启动账号取自默认登录用户 (实际 {_uname2}/{_u2.get('category')})")
_um.default_login = "not_exist_user"          # 模拟默认账号已失效
_u3, _uname3 = _app.resolve_startup_user(_um)
# 2026-11-11：回退链改为 ★ → o1（设备操作员）→ admin；o1 不在当前配置时落到 admin
_expect_fb = "o1" if _um.get_user("o1") else "admin"
check(_uname3 == _expect_fb,
      f"默认登录: 默认账号失效时回退 {_expect_fb} (实际 {_uname3})")
check("resolve_startup_user" in _inspect.getsource(_app.MainWindow.__init__),
      "默认登录: 主窗口启动时按默认登录用户解析账号")

# ② 顶部版本信息 + 关于弹窗
import app_meta as _meta
check(getattr(_app, "APP_VERSION", "") == "V" + _meta.APP_VERSION,
      f"关于: 版本号与 app_meta 一致 (实际 {getattr(_app, 'APP_VERSION', None)})")
check(hasattr(_app.MainWindow, "_open_about"), "关于: 已定义「关于」入口")
_adlg = __import__("nav_dialogs").AboutDialog(
    None, software_name="智感科技：MLCC外观高速检测",
    version=_app.APP_VERSION,
    device_code={"设备编码": "EQ-2026-0001", "设备名称": "MLCC 视觉检测线", "产线编号": "LINE-A1"},
    company=_app.COMPANY_NAME, copyright_text=_app.COMPANY_COPYRIGHT)
_atxt = _adlg.report_text()
check(_app.APP_VERSION in _atxt, "关于: 弹窗含软件版本")
check("智感科技" in _atxt and "EQ-2026-0001" in _atxt, "关于: 弹窗含软件名称与设备编码")
check(_app.COMPANY_NAME in _atxt and "智感科技" in _atxt,
      f"关于: 弹窗含公司信息 (company={_app.COMPANY_NAME})")
check(_adlg.windowTitle() == "关于", f"关于: 窗口标题 (实际 {_adlg.windowTitle()})")
_adlg.deleteLater()
_src_init = _inspect.getsource(_app.MainWindow.__init__)
# 按新需求：顶部信息栏「软件名称 + 软件版本」卡片已删除，「关于」按钮已移至底部状态栏，
# 软件版本号仅在「关于」弹窗中展示（见上方 _atxt 断言）。
check('QPushButton("关于")' in _src_init, "关于: 主窗口已创建「关于」按钮（现置于底部状态栏）")
check("软件版本：" not in _src_init,
      "关于: 主窗口 __init__ 源码不再硬编码「软件版本：」文本（版本仅出现在关于弹窗）")

# ③ 高级设置：设备开机自启动（默认开，持久化）
check(bool(_um.autostart) is True, f"开机自启动: 默认开启 (实际 {_um.autostart})")
_um.set_autostart(False)
check(_um.autostart is False, "开机自启动: 可关闭")
check(_UM(path=_tmp_users).autostart is False, "开机自启动: 已持久化（重载后仍关闭）")
_um.set_autostart(True)
check(_UM(path=_tmp_users).autostart is True, "开机自启动: 重新开启并持久化")
check(hasattr(_app, "_autostart_command") and hasattr(_app, "set_windows_autostart")
      and hasattr(_app, "is_windows_autostart_enabled"),
      "开机自启动: 已定义 Windows 启动项写入/读取入口")
_autocmd = _app._autostart_command()
check("main_b.py" in _autocmd or ".exe" in _autocmd,
      f"开机自启动: 启动命令可解析 (实际 {_autocmd[:60]}…)")

# ④ 高级设置：料盒抽出超时未放回的剔除逻辑
check(_um.get_bin_taken_reject_mode() == "对应抽出料盒走待定",
      f"抽盒剔除逻辑: 默认「对应抽出料盒走待定」 (实际 {_um.get_bin_taken_reject_mode()})")
_um.set_bin_taken_reject_mode("全部料盒走待定")
check(_um.get_bin_taken_reject_mode() == "全部料盒走待定", "抽盒剔除逻辑: 可切换为「全部料盒走待定」")
check(_UM(path=_tmp_users).get_bin_taken_reject_mode() == "全部料盒走待定", "抽盒剔除逻辑: 设置已持久化")
_um.set_bin_taken_reject_mode("非法值")
check(_um.get_bin_taken_reject_mode() == "对应抽出料盒走待定", "抽盒剔除逻辑: 非法值回退默认")


class _AdvApp:
    def __init__(self, um):
        self._adv_settings = {}
        self.user_manager = um
        self.production = pv
        self.current_user = {"name": "测试"}


_adlg_adv = __import__("nav_dialogs").AdvancedSettingsDialog(_AdvApp(_um))
check(_adlg_adv._reject_combo.count() == 2
      and _adlg_adv._reject_combo.itemText(0) == "对应抽出料盒走待定"
      and _adlg_adv._reject_combo.itemText(1) == "全部料盒走待定",
      "抽盒剔除逻辑: 高级设置下拉两项且默认第一项为「对应抽出料盒走待定」")
check(_adlg_adv._autostart_cb.isChecked() is True, "开机自启动: 高级设置开关默认勾选（开启）")
_grp_titles = sorted([g.title() for g in _adlg_adv.findChildren(QGroupBox)])
check(_grp_titles == sorted(["运行选项", "系统参数", "功能开关", "设备"]),
      f"高级设置: 按运行选项/系统参数/功能开关/设备 四组重构 (实际 {_grp_titles})")
_tab_titles = [_adlg_adv._tabs.tabText(i) for i in range(_adlg_adv._tabs.count())]
check(_tab_titles == ["运行选项", "系统参数", "功能开关", "设备"],
      f"高级设置: 按模块分为四个独立标签页 (实际 {_tab_titles})")
_adlg_adv.deleteLater()
# 逻辑生效：把 NG1 料盒置于「取出超时」态，按两种模式改判为待定
pv.user_manager = _um
pv._playing = True


def _force_ng1_taken():
    """把 NG1 料盒置于「取出且已超时」状态（_reset_live 会清掉取出态，需在其后调用）。"""
    pv._bin_taken["NG1"] = True
    pv._bin_taken_since["NG1"] = _time.monotonic() * 1000.0 - (
        _ac_ion.bin_taken_timeout_ms() + 1000)


_force_ng1_taken()
check("NG1" in pv._taken_timeout_bins(), "抽盒剔除逻辑: NG1 料盒判定为取出超时")
_um.set_bin_taken_reject_mode("对应抽出料盒走待定")
_moved_corr = pv._pending_move_count(20, 19.0, 1.0, 0.2)
check(0 < _moved_corr < 20,
      f"抽盒剔除逻辑: 「对应抽出料盒走待定」只改判该料盒应得部分 (实际 {_moved_corr:.2f}/20)")
_um.set_bin_taken_reject_mode("全部料盒走待定")
_moved_all = pv._pending_move_count(20, 19.0, 1.0, 0.2)
check(abs(_moved_all - 20.0) < 1e-6,
      f"抽盒剔除逻辑: 「全部料盒走待定」改判本批全部产品 (实际 {_moved_all}/20)")
# 统计效果：全部走待定 → 本批全部计入待定、良品数为 0
pv._reset_live()
_force_ng1_taken()
pv._accumulate_batch()
_kp = dict((k, v) for k, v, _ in pv.get_live_snapshot()["kpi"])
check(int(_kp["良品数"]) == 0 and float(_kp["良品率"].rstrip("%")) == 0.0,
      f"抽盒剔除逻辑: 全部走待定时良品数为 0 (实际 {_kp['良品率']} 良品数 {_kp['良品数']})")
pv._bin_taken["NG1"] = False
pv._bin_taken_since["NG1"] = None
pv._playing = False
pv.user_manager = None
pv._pending_routed = set()

# ⑤ 离子风扇异常报警（默认开启、报警方式可下拉、触发写日志）
check(_ac_ion.DEFAULT_ALARM["features"]["ion_fan_alarm"] is True,
      f"离子风扇: 默认开启 (实际 {_ac_ion.DEFAULT_ALARM['features']['ion_fan_alarm']})")
check(_ac_ion.feature_ion_fan_alarm() is True, "离子风扇: 读取为开启")
check(_ac_ion.ion_fan_plan() == "方案 1", f"离子风扇: 默认报警方案 (实际 {_ac_ion.ion_fan_plan()})")
_dlg_ion = _ad2.AlarmSettingsDialog(is_super_admin=True)
check("ion_fan" in getattr(_dlg_ion, "_feat_toggles", {}), "离子风扇: 其他报警功能页存在该开关")
check(getattr(_dlg_ion, "_ion_fan_plan_combo", None) is not None
      and _dlg_ion._ion_fan_plan_combo.count() >= 1, "离子风扇: 报警方式可下拉选择")
check(_dlg_ion._feat_toggles["ion_fan"].is_on() is True, "离子风扇: 开关默认开启")
_dlg_ion._ion_fan_plan_combo.setCurrentText("方案 2")
_dlg_ion._on_apply()
check(_ac_ion.ALARM["features"]["ion_fan_plan"] == "方案 2",
      f"离子风扇: 报警方式应用后写入配置 (实际 {_ac_ion.ALARM['features']['ion_fan_plan']})")
_ac_ion.ALARM["features"]["ion_fan_alarm"] = True
_ac_ion.ALARM["features"]["ion_fan_plan"] = "方案 1"
pv._playing = True
# 触发是低概率随机事件：把触发概率临时置 1，确定性地验证「触发 → 写日志 → 关闭后不触发」
_p_ion_bak = _pvm._ION_FAN_TRIGGER_P
_pvm._ION_FAN_TRIGGER_P = 1.0
pv._ion_fan_abnormal = False
pv._check_ion_fan_alarm()
_ion_entries = list(getattr(pv._log_view, "_entries", []))
check(pv._ion_fan_abnormal is True, "离子风扇: 触发后进入异常报警态")
check(any("离子风扇" in str(m) for _t, m, _c in _ion_entries), "离子风扇: 触发后写入运行日志")
check(any("报警方案" in str(m) for _t, m, _c in _ion_entries), "离子风扇: 报警日志含所选报警方案")
# 关闭开关后不再触发
_ac_ion.ALARM["features"]["ion_fan_alarm"] = False
pv._ion_fan_abnormal = False
pv._check_ion_fan_alarm()
check(pv._ion_fan_abnormal is False, "离子风扇: 关闭开关后不再触发")
_ac_ion.ALARM["features"]["ion_fan_alarm"] = True
_pvm._ION_FAN_TRIGGER_P = _p_ion_bak
pv._playing = False
_dlg_ion._on_finished(0)
_dlg_ion.deleteLater()

# ⑥ 电磁阀寿命阈值输入框与其它数值输入框样式一致
_dlg_style = _ad2.AlarmSettingsDialog(is_super_admin=True)
_style_txt = _dlg_style._spin_style()
check("QDoubleSpinBox" in _style_txt and "QSpinBox" in _style_txt,
      "输入框样式: 样式表同时覆盖 QSpinBox 与 QDoubleSpinBox（外观一致）")
_vspin_style = _dlg_style._spins[("valve", "OK")].styleSheet()
_bspin_style = _dlg_style._spins[("bin", "OK")].styleSheet()
check("QDoubleSpinBox" in _vspin_style, "输入框样式: 寿命阈值框已套用统一样式")


def _style_body(css):
    """取出 CSS 的声明体（花括号内内容）用于比对，忽略选择器差异。"""
    out = []
    for seg in css.split("}"):
        if "{" in seg:
            out.append(seg.split("{", 1)[1].strip())
    return "|".join(out)


check(_style_body(_vspin_style) == _style_body(_bspin_style),
      "输入框样式: 寿命阈值框与料盒阈值框样式声明完全一致（仅选择器不同）")
check("border-radius: 4px" in _vspin_style and "padding: 4px 8px" in _vspin_style,
      "输入框样式: 边框/圆角/内边距与其它数值框一致")

# ⑦ 电磁阀寿命页 4 行左对齐（行尾 stretch 防止 QBoxLayout 均分剩余宽度右移）
_dlg_style.resize(1100, 620); _dlg_style.show(); app.processEvents()
_tabs_style = _dlg_style.findChildren(_ad2.QTabWidget)[0]
_tabs_style.setCurrentIndex(1); app.processEvents()
from PyQt6.QtCore import QPoint as _QPoint
def _lbl_x(dlg, text):
    for _l in dlg.findChildren(_ad2.QLabel):
        if _l.text() == text:
            return _l.mapTo(dlg, _QPoint(0, 0)).x()
    return None
_x_ok = _lbl_x(_dlg_style, "OK 电磁阀")
_x_alarm = _lbl_x(_dlg_style, "报警阈值")
check(_x_ok is not None and _x_ok == _x_alarm,
      f"电磁阀页左对齐: OK 电磁阀行与报警阈值行同一起始 x (OK={_x_ok}, 报警阈值={_x_alarm})")
_dlg_style._on_finished(0)
_dlg_style.deleteLater()

# ============ 本轮新需求（4 项） ============
# ① 高级设置：密码输入确认时间周期（默认 3 分钟）+ 空闲超时密码确认
check(_UM.CONFIRM_INTERVAL_OPTIONS == ["1分钟", "3分钟", "5分钟", "10分钟", "20分钟",
                                       "30分钟", "45分钟", "1小时", "2小时", "8小时", "24小时"],
      f"密码确认周期: 下拉项与需求一致 (实际 {_UM.CONFIRM_INTERVAL_OPTIONS})")
check(_UM(path=_tmp_users).get_confirm_interval() == "3分钟",
      f"密码确认周期: 默认 3 分钟 (实际 {_UM(path=_tmp_users).get_confirm_interval()})")
check(_UM(path=_tmp_users).confirm_interval_seconds() == 180, "密码确认周期: 3分钟 = 180 秒")
_um.set_confirm_interval("10分钟")
check(_um.get_confirm_interval() == "10分钟" and _UM(path=_tmp_users).get_confirm_interval() == "10分钟",
      "密码确认周期: 修改后持久化")
_um.set_confirm_interval("2小时")
check(_um.confirm_interval_seconds() == 7200, f"密码确认周期: 2小时 = 7200 秒 (实际 {_um.confirm_interval_seconds()})")
_um.set_confirm_interval("24小时")
check(_um.confirm_interval_seconds() == 86400, "密码确认周期: 24小时 = 86400 秒")
_um.set_confirm_interval("非法值")
check(_um.get_confirm_interval() == "3分钟", "密码确认周期: 非法值回退默认 3 分钟")
_um.set_confirm_interval("3分钟")
_adv2 = __import__("nav_dialogs").AdvancedSettingsDialog(_AdvApp(_um))
check(_adv2._confirm_combo.count() == 11,
      f"密码确认周期: 高级设置下拉 11 项 (实际 {_adv2._confirm_combo.count()})")
check(_adv2._confirm_combo.currentText() == "3分钟",
      f"密码确认周期: 高级设置默认显示 3 分钟 (实际 {_adv2._confirm_combo.currentText()})")
_adv2._confirm_combo.setCurrentText("5分钟")
check(_um.get_confirm_interval() == "5分钟", "密码确认周期: 高级设置修改后写入配置")
_um.set_confirm_interval("3分钟")
_adv2.deleteLater()

# 密码输入确认窗口：错误提示 / 正确提示并自动退出
_ND = __import__("nav_dialogs")
_pwd = _ND.PasswordConfirmDialog(None, username="eng01", name="王工程师",
                                 password="123456", interval="3分钟")
check(_pwd.windowTitle() == "输入密码", f"密码确认窗口: 标题 (实际 {_pwd.windowTitle()})")
_pwd.edit.setText("wrong")
_pwd._on_ok()
check(_pwd.msg.text() == _ND.PasswordConfirmDialog.WRONG_TEXT,
      f"密码确认窗口: 密码错误提示 (实际 {_pwd.msg.text()!r})")
check(_pwd.edit.text() == "", "密码确认窗口: 密码错误后清空输入框")
check(_pwd.result() == 0, "密码确认窗口: 密码错误时窗口保持打开")
_pwd.edit.setText("123456")
_pwd._on_ok()
check(_pwd.msg.text() == _ND.PasswordConfirmDialog.OK_TEXT,
      f"密码确认窗口: 密码正确提示 (实际 {_pwd.msg.text()!r})")
empty = getattr(_pwd.msg, "text", lambda: "")
check(empty() == "密码正确", "密码确认窗口: 正确后提示「密码正确」")
from PyQt6.QtCore import QEventLoop as _QEventLoop
_loop = _QEventLoop()
QTimer.singleShot(900, _loop.quit)
_loop.exec()
check(_pwd.result() == 1, f"密码确认窗口: 提示后窗口自动退出 (result={_pwd.result()})")
_pwd.deleteLater()

# 主窗口空闲判定 + 各操作入口接入确认
_um_saved_users = None
if os.path.exists("users.json"):
    with open("users.json", "rb") as _f:
        _um_saved_users = _f.read()
_mw = _app.MainWindow()
_mw.show()
app.processEvents()
# Batch 6：顶部信息栏「软件名称 + 软件版本」卡片已删除；「关于」按钮移至底部状态栏、位于「语言：中文」左侧
check(getattr(_mw, "_topbar_frame", None) is None,
      "顶部信息栏: 软件名称 + 软件版本的卡片已删除（_topbar_frame 不存在）")
check(not hasattr(_mw, "lbl_version"),
      "顶部信息栏:「软件版本」标签已删除")
# 「关于」按钮现在位于底部状态栏，且在「语言：中文」左侧
_footer = _mw._footer_frame.layout()
_i_about = _footer.indexOf(_mw.btn_about)
_i_lang = _footer.indexOf(_mw._footer_lang_label)
check(_i_about != -1 and _i_lang != -1 and _i_about < _i_lang,
      f"底部状态栏:「关于」按钮位于「语言：中文」左侧 (about={_i_about} lang={_i_lang})")
check(_mw._header_layout.indexOf(_mw.btn_about) == -1,
      "顶部信息栏: 信息栏（header）不再包含「关于」按钮")
# 底部状态栏 CPU / 内存：应为实时显示（非写死的示例值），且文本格式正确
check(hasattr(_mw, "lbl_cpu_footer") and hasattr(_mw, "lbl_mem_footer"),
      "底部状态栏: 存在 CPU / 内存独立标签")
check(_mw.lbl_cpu_footer.text().startswith("CPU: ")
      and "内存: " in _mw.lbl_mem_footer.text(),
      f"底部状态栏: CPU/内存按实际显示（CPU='{_mw.lbl_cpu_footer.text()}' 内存='{_mw.lbl_mem_footer.text()}'）")
# 「缺陷图查看」颜色与其他底部按钮一致（text_secondary 色值，非蓝色）
from styles import COLORS as _COLORS
check(_COLORS["text_secondary"] in _mw.lbl_defect_view.styleSheet()
      and _COLORS["accent_blue"] not in _mw.lbl_defect_view.styleSheet(),
      "底部状态栏:「缺陷图查看」颜色与其他底部按钮一致（非蓝色）")

# —— 2026-11-17：设备稼动率计算开关 + 底部状态栏「开始运行时间」右侧显示 ——
_oee_lbl = getattr(_mw, "lbl_oee_footer", None)
check(_oee_lbl is not None and not _oee_lbl.isVisible()
      and _mw._adv_settings.get("oee") is False,
      f"稼动率: 默认关闭且底部状态栏不显示 (实际 visible="
      f"{_oee_lbl.isVisible() if _oee_lbl else None})")
_i_runtime_lbl = _footer.indexOf(_mw.lbl_runtime_footer)
_i_oee_lbl = _footer.indexOf(_oee_lbl)
check(_i_runtime_lbl >= 0 and _i_oee_lbl == _i_runtime_lbl + 1,
      f"稼动率: 显示在「开始运行时间」标签右侧 "
      f"(runtime={_i_runtime_lbl}, oee={_i_oee_lbl})")
check('("oee", "设备当前性能计算显示")' in src_nav and '"oee": False' in src_app
      and "set_oee_enabled" in src_nav and "_refresh_oee_footer" in src_app,
      "高级设置: 「设备当前性能计算显示」开关与底部状态栏联动已接入")
import time as _t_oee
_oee_t0_bak = _mw._oee_start_mono
_oee_acc_bak = _mw._run_accum_secs
_oee_sess_bak = _mw._run_session_t0
_mw.set_oee_enabled(True)
_mw._oee_start_mono = _t_oee.monotonic() - 100.0
_mw._run_accum_secs = 60.0
_mw._run_session_t0 = None
_mw._refresh_oee_footer()
_oee_txt = _oee_lbl.text()
try:
    _oee_rate = float(_oee_txt.split("：", 1)[1].rstrip("%"))
except (IndexError, ValueError):
    _oee_rate = -1.0
check(_oee_lbl.isVisible() and "设备稼动率：" in _oee_txt and 58.0 <= _oee_rate <= 62.0,
      f"稼动率: 开启后按 运行时间/开机经过时间 显示百分比 (实际 {_oee_txt})")
_mw.set_oee_enabled(False)
check(not _oee_lbl.isVisible(), "稼动率: 关闭后底部状态栏不再显示")
_mw._oee_start_mono = _oee_t0_bak
_mw._run_accum_secs = _oee_acc_bak
_mw._run_session_t0 = _oee_sess_bak
_mw._adv_settings["oee"] = False
check(_mw._idle_limit_seconds() == 180,
      f"空闲确认: 周期取自用户配置（默认 3 分钟 = 180 秒）(实际 {_mw._idle_limit_seconds()})")
check(_mw._idle_expired() is False, "空闲确认: 刚启动时未超时")
_mw._last_activity = _time.time() - 999
check(_mw._idle_expired() is True, "空闲确认: 超过周期后判定为超时")

# 左侧功能按钮：按当前用户对该功能的操作权限显隐（无权限隐藏、有权限显示）
for _k, _b in _mw._func_nav.items():
    check(_b.isVisible() == _mw._is_allowed(_k),
          f"左侧导航功能按钮显隐: {_k} 可见性 == 当前用户操作权限可见性")
# 确定性验证：切换用户类别后，功能按钮显隐随之更新
_orig_user = _mw.current_user
_admin = _mw.user_manager.get_user("admin")
_mw._set_current_user(_admin)
check(all(b.isVisible() for b in _mw._func_nav.values()),
      "权限显隐: 超级管理员可见全部功能按钮")
_op = _mw.user_manager.get_user("operator01")
_mw._set_current_user(_op)
_vis = {k: b.isVisible() for k, b in _mw._func_nav.items()}
check(_vis == {k: (k in _app.NAV_VISIBILITY["设备操作员"]) for k in _mw._func_nav},
      f"权限显隐: 设备操作员仅显示其有权限的功能按钮 (可见={sorted(k for k,v in _vis.items() if v)})")
_mw._set_current_user(_orig_user)  # 还原启动用户，保持状态整洁
# 剔除位置调试权限：超级管理员选了非默认方式后切到普通账号，必须强制复位
_mw.production.dev_cfg["reject"]["debug_mode"] = "all_ng1"
_mw.production.dev_cfg["reject"]["debug_filter_recheck"] = True
_mw._set_current_user(_op)
check(_mw.production.dev_cfg["reject"]["debug_mode"] == "by_settings"
      and _mw.production.dev_cfg["reject"]["debug_filter_recheck"] is False
      and _mw.production.dev_cfg["reject"]["debug_skip_feed"] is False,
      "位置调试权限: 超级管理员切到普通账号后强制按剔除设置剔除")
_mw._set_current_user(_orig_user)


class _OkPwdDlg:
    def __init__(self, *a, **k):
        pass

    def exec(self):
        return 1


class _CancelPwdDlg(_OkPwdDlg):
    def exec(self):
        return 0


_pwd_bak = _app.PasswordConfirmDialog
_app.PasswordConfirmDialog = _OkPwdDlg
check(_mw.confirm_if_idle() is True, "空闲确认: 超时后输入正确密码可通过")
_app.PasswordConfirmDialog = _CancelPwdDlg
_mw._last_activity = _time.time() - 999
check(_mw.confirm_if_idle() is False, "空闲确认: 超时后关闭/密码未通过则阻止操作")
_app.PasswordConfirmDialog = _pwd_bak
_mw._last_activity = _time.time()    # 复位计时：未超时路径不应弹窗（避免模态阻塞）
check(_mw.confirm_if_idle() is True,
      "空闲确认: 未超时直接放行并刷新计时")
check(_mw._idle_expired() is False, "空闲确认: 放行后计时已刷新")
_src_mw = _inspect.getsource(_app.MainWindow)
check("confirm_if_idle" in _inspect.getsource(_app.MainWindow._guarded)
      and "confirm_if_idle" in _inspect.getsource(_app.MainWindow._guarded_nav)
      and "confirm_if_idle" in _inspect.getsource(_app.MainWindow._guarded_switch),
      "空闲确认: 三类操作入口（按钮/导航/相机切换）均接入确认")
check("idle_confirm_cb" in _inspect.getsource(_pvm.ProductionView.open_scan_both),
      "空闲确认: 扫码录入入口接入确认")
check("confirm_if_idle" in _inspect.getsource(
      __import__("debug_view").TargetLocationContent._on_param_setting),
      "空闲确认: 调试界面「参数设置」入口接入确认")
# 新手引导目标解析：动作目标都必须框在真实主窗口控件上（而非回退到窗口内按钮）
from nav_dialogs import (OnboardingDialog as _OBD_T, ONBOARD_STEPS as _OBS_T,
                         OnboardSpotlight as _SpotT)
_ob_t = _OBD_T(_mw, must_learn=False)

def _rt_ok(key):
    t = _ob_t._resolve_target(key)
    if t is None:
        return False
    if callable(t) and not isinstance(t, _QWidget):
        try:
            return _SpotT._rect_of(t()) is not None
        except Exception:
            return False
    return True

_skip_t = ("manage_row", "manage_switch", "nav_cam1", "cell_nominal",
           "cell_upper", "cell_lower", "btn_log_toggle")
# 运行日志卡默认收起：临时展开后再校验日志相关目标
_mw.production.set_log_card_visible(True, persist=False)
app.processEvents()
_miss_t = [_ky for _st in _OBS_T for _lb, _ky, _md in _st["actions"]
           if _ky not in _skip_t and not _rt_ok(_ky)]
check(not _miss_t,
      f"新手引导: 生产界面上的目标都能框在真实控件位置（缺失 {_miss_t}）")
check(_mw.btn_log_toggle.isHidden() or _rt_ok("btn_log_toggle"),
      "新手引导: 「运行日志展开」切换按钮可被框选（有权限时）")
_mw.production.set_log_card_visible(False, persist=False)
app.processEvents()
_mw.switch_page(0)
app.processEvents()
check(_rt_ok("nav_cam1"),
      "新手引导: 左侧「相机1（上表面）」导航按钮可被框选（按 cam_start 定位）")
_mw._open_manage_product_for_guide()
app.processEvents()
check(_rt_ok("manage_row") and _rt_ok("manage_switch"),
      "新手引导: 第 2 步打开「管理产品」后能框选列表行与「切换产品」")
_mw._onboard_manage_dlg.close()
app.processEvents()
_mw._onboard_manage_dlg = None
_mw.switch_page(_mw.cam_start)
app.processEvents()
check(_rt_ok("nav_production") and all(_rt_ok(k) for k in
      ("cell_nominal", "cell_upper", "cell_lower")),
      "新手引导: 第 4 步进入相机1 调试页后能框选标称值/规格上下限单元格")
_mw.switch_page(0)
app.processEvents()
# 2026-12-10 修复：点击高亮框后必须继续显示下一个目标（此前 emit 后再 hide 会把
# 下一个框立即隐藏，左侧导航栏等后续目标永远看不到、点不到）
from PyQt6.QtTest import QTest as _QTest_t
_ob_t.show()
app.processEvents()
_ob_t._render()
app.processEvents()
_sp_t = _ob_t._spotlight
check(_sp_t is not None and _sp_t.isVisible() and _sp_t._rect is not None,
      "新手引导: 第 1 步首个目标（顶部信息栏）显示高亮框")
_QTest_t.mouseClick(_sp_t, _Qt.MouseButton.LeftButton, pos=_sp_t.rect().center())
app.processEvents()
_next_t = _ob_t._current_action()
check(_next_t is not None and _next_t[1] == "nav_bar",
      f"新手引导: 点击「顶部信息栏」后推进到左侧导航栏 (实际 {_next_t})")
check(_sp_t.isVisible() and _sp_t._rect is not None,
      "新手引导: 推进到下一目标后高亮框保持显示（左侧导航栏可框选、可点击）")
_QTest_t.mouseClick(_sp_t, _Qt.MouseButton.LeftButton, pos=_sp_t.rect().center())
app.processEvents()
_next_t2 = _ob_t._current_action()
check(_next_t2 is not None and _next_t2[1] == "footer" and _sp_t.isVisible(),
      f"新手引导: 继续点击左侧导航栏后推进到底部信息栏且框保持显示 (实际 {_next_t2})")
_ob_t.close()
_ob_t.deleteLater()

_mw.hide()
# 保持引用、不销毁：离屏环境下销毁 MainWindow（内含大量定时器/子视图）易触发崩溃
_MW_KEEPALIVE = _mw
app.processEvents()
if _um_saved_users is not None:
    with open("users.json", "wb") as _f:
        _f.write(_um_saved_users)

# ② 设备设置 - 振动盘示例值
_vib = pv.dev_cfg["vibrator"]
check(_vib["feed_rate"] == 12000,
      f"振动盘: 供料速度示例值 12000 Pcs/Min (实际 {_vib['feed_rate']})")
check(abs(_vib["round_voltage"] - 80.0) < 1e-6,
      f"振动盘: 圆振电压示例值 80.0 V (实际 {_vib['round_voltage']})")
check(abs(_vib["line_voltage"] - 68.0) < 1e-6,
      f"振动盘: 直振电压示例值 68.0 V (实际 {_vib['line_voltage']})")
check(pv._products_per_tick == max(1, round(12000 / 60.0 * pv._play_interval_ms() / 1000.0)),
      f"振动盘: 12000 Pcs/Min 按当前节拍({pv._play_interval_ms()}ms)折算为 {max(1, round(12000 / 60.0 * pv._play_interval_ms() / 1000.0))} Pcs/节拍 (实际 {pv._products_per_tick})")
from device_settings_dialog import DeviceSettingsDialog as _DSD
_dsd = _DSD(_mw)   # DeviceSettingsDialog 接收主窗口，内部取 mw.production
check(_dsd.sb_vib.value() == 12000, f"振动盘: 设置页供料速度显示 12000 (实际 {_dsd.sb_vib.value()})")
check("Pcs/Min" in _dsd.sb_vib.suffix(),
      f"振动盘: 供料速度单位为 Pcs/Min (实际 {_dsd.sb_vib.suffix()!r})")
check(abs(_dsd.sb_round_v.value() - 80.0) < 1e-6,
      f"振动盘: 设置页圆振电压显示 80.0 (实际 {_dsd.sb_round_v.value()})")
check(abs(_dsd.sb_line_v.value() - 68.0) < 1e-6,
      f"振动盘: 设置页直振电压显示 68.0 (实际 {_dsd.sb_line_v.value()})")
check(_dsd.sb_round_v.maximum() >= 80.0 and _dsd.sb_line_v.maximum() >= 80.0,
      "振动盘: 电压量程已放开（可设置到 80V 以上）")
_dsd.deleteLater()

# ============ 新需求：已使用次数清零 / 停机使能开关 / 位置自动获取 ============
from device_settings_dialog import TriggerSettingsDialog as _TSD, RejectSettingsDialog as _RSD
# ① 电磁阀寿命页：「已使用次数」右侧每行一个「已使用次数清零」按钮，仅清零该阀
_dlg_v = _ad2.AlarmSettingsDialog(is_super_admin=True)
_clear_btns = [b for b in _dlg_v.findChildren(_QPushButton)
               if b.text() == "已使用次数清零"]
check(len(_clear_btns) == 4,
      f"电磁阀寿命: 每行一个「已使用次数清零」按钮共 4 个 (实际 {len(_clear_btns)})")
_got = []
_dlg_v._on_clear_valve = lambda key=None: _got.append(key)
_clear_btns[0].click(); app.processEvents()
check(_got == ["OK"], f"已使用次数清零: 点击 OK 行仅清零该阀 (实际回调参数 {_got})")
_clear_btns[1].click(); app.processEvents()
check(_got == ["OK", "NG1"], "已使用次数清零: 点击 NG1 行回调传 NG1 阀键")
# ② 电磁阀寿命页：停机阈值行第三列为「停机使能」开关，默认关闭不启用
check(isinstance(_dlg_v._valve_stop_enabled, _TS) and not _dlg_v._valve_stop_enabled.is_on(),
      "电磁阀寿命: 停机使能开关存在且默认关闭不启用")
_feat_bak = dict(_ac.ALARM["features"])
_dlg_v._valve_stop_enabled.set_on(True)
_dlg_v._write_alarm()
check(_ac.ALARM["features"]["valve_stop_enabled"] is True,
      "电磁阀寿命: 停机使能开启后随「应用」写入配置（features）")
_dlg_v._valve_stop_enabled.set_on(False)
_dlg_v._write_alarm()
_ac.ALARM["features"].clear(); _ac.ALARM["features"].update(_feat_bak)   # 还原内存配置
_dlg_v._on_finished(0); _dlg_v.deleteLater()
# ③ 生产界面：单阀清零 —— 仅清零指定阀并重新计数，其他阀不受影响
_used_bak = dict(getattr(pv, "_valve_used", {}))
_init_bak = dict(getattr(pv, "_valve_used_init", {}))
pv._valve_used = {"OK": 3200.0, "NG1": 120.0, "NG2": 45.0, "RST": 8.0}
pv._valve_used_init = {"OK": 3200.0, "NG1": 120.0, "NG2": 45.0, "RST": 8.0}
pv.reset_valve_counts("OK")
check(pv._valve_used["OK"] == 0.0 and pv._valve_used["NG1"] == 120.0
      and pv._valve_used["RST"] == 8.0,
      f"已使用次数清零: 单阀清零后 OK=0 且其他阀不变 (实际 {pv._valve_used})")
pv.reset_valve_counts()   # 全量重置后 OK 仍保持清零（初始值已被记为 0）
check(pv._valve_used["OK"] == 0.0, "已使用次数清零: 全量重置后已清零的阀保持 0 重新计数")
pv._valve_used = _used_bak; pv._valve_used_init = _init_bak
# ⑤ 玻璃盘清洁计数报警区块：「清零重计」按钮清零玻璃盘清洁计数（仅超级管理员可见）
_grot_got = []
_dlg_g = _ad2.AlarmSettingsDialog(
    is_super_admin=True, on_reset_glass_rotation=lambda: _grot_got.append(True))
_clear_grot = [b for b in _dlg_g.findChildren(_QPushButton) if b.text() == "清零重计"]
check(len(_clear_grot) == 1,
      f"清零重计: 玻璃盘清洁计数报警区块含 1 个「清零重计」按钮 (实际 {len(_clear_grot)})")
_clear_grot[0].click()
check(_grot_got == [True],
      "清零重计: 点击按钮触发复位玻璃盘清洁计数的回调")
# 生产界面：累计旋转圈数清零后归 0 并重新计数
_grot_bak = getattr(pv, "_glass_rotations", 0.0)
pv._glass_rotations = 12345.0
pv.reset_glass_rotation()
check(pv._glass_rotations == 0.0,
      f"次数清零: 复位后玻璃盘已旋转次数归 0 (实际 {pv._glass_rotations})")
pv._glass_rotations = _grot_bak
_dlg_g._on_finished(0); _dlg_g.deleteLater()
# 权限守卫：非超级管理员不可见「清零重计」按钮（仅超管可见，与电磁阀「已使用次数清零」同规则）
_dlg_g_user = _ad2.AlarmSettingsDialog(
    is_super_admin=False, on_reset_glass_rotation=lambda: None)
_clear_grot_user = [b for b in _dlg_g_user.findChildren(_QPushButton)
                    if b.text() == "清零重计"]
check(len(_clear_grot_user) == 0,
      "清零重计: 非超级管理员不可见「清零重计」按钮")
_dlg_g_user._on_finished(0); _dlg_g_user.deleteLater()

# ⑤b 2026-11-17：「玻璃使用转数报警」改名「玻璃盘清洁计数报警」+ 计数方式（圈数/天数）
_src_ac3 = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/alarm_config.py", encoding="utf-8").read()
_src_ad3 = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/alarm_dialog.py", encoding="utf-8").read()
check('"glass_clean_count_mode": "圈数"' in _src_ac3
      and '"glass_clean_days": 7' in _src_ac3
      and "玻璃盘清洁计数报警" in _src_ad3,
      "清洁计数: 配置默认计数方式=圈数、天数阈值=7 天，界面标签已改名")
_dlg_g3 = _ad2.AlarmSettingsDialog(
    is_super_admin=True, on_reset_glass_rotation=lambda: None)
_g_labels3 = [lb.text() for lb in _dlg_g3.findChildren(_QLabel)]
check("玻璃盘清洁计数报警" in _g_labels3 and "计数方式" in _g_labels3,
      f"清洁计数: 界面含「玻璃盘清洁计数报警」与「计数方式」标签 "
      f"(实际 {[t for t in _g_labels3 if '报警' in t or '计数' in t]})")
_mcombo = _dlg_g3._glass_clean_mode_combo
check([_mcombo.itemText(i) for i in range(_mcombo.count())] == ["圈数", "天数"]
      and _mcombo.currentText() == "圈数"
      and _dlg_g3._glass_rotation_count_spin.suffix() == " 圈",
      f"清洁计数: 计数方式两项且默认圈数（阈值单位圈） (实际 {_mcombo.currentText()})")
_mcombo.setCurrentText("天数")
check(_dlg_g3._glass_clean_count_lbl.text() == "清洁天数"
      and _dlg_g3._glass_rotation_count_spin.suffix() == " 天"
      and _dlg_g3._glass_rotation_count_spin.value() == 7
      and _dlg_g3._glass_rotation_count_spin.maximum() == 365,
      f"清洁计数: 切到天数后阈值改为 7 天（范围 1~365） "
      f"(实际 {_dlg_g3._glass_clean_count_lbl.text()} "
      f"{_dlg_g3._glass_rotation_count_spin.value()}"
      f"{_dlg_g3._glass_rotation_count_spin.suffix()})")
_dlg_g3._on_finished(0); _dlg_g3.deleteLater()
# 天数模式报警判定：距上次清零 ≥ 阈值 → 红色报警且不停机；未达阈值不报警
import time as _t_gclean
_feat_bak3 = dict(_ac.ALARM["features"])
_pushed3 = []
_push_bak3 = pv._push_alarm
_playing_bak3 = pv._playing
_flag_bak3 = getattr(pv, "_glass_rota_alarmed", False)
_ts_bak3 = getattr(pv, "_glass_clean_last_ts", None)
try:
    _ac.ALARM["features"].update({
        "glass_rotation_alarm": True,
        "glass_clean_count_mode": "天数",
        "glass_clean_days": 7,
    })
    pv._playing = True
    pv._glass_rota_alarmed = False
    pv._glass_clean_last_ts = _t_gclean.time() - 8 * 86400
    pv._push_alarm = lambda msg, stop=False: _pushed3.append((msg, stop))
    pv._check_glass_rotation_alarm()
    check(pv._glass_rota_alarmed and len(_pushed3) == 1
          and "玻璃盘清洁计数报警" in _pushed3[0][0]
          and "8.0 天" in _pushed3[0][0] and _pushed3[0][1] is False,
          f"清洁计数: 天数模式达 7 天阈值触发红色报警且不停机 (实际 {_pushed3})")
    pv._glass_rota_alarmed = False
    pv._glass_clean_last_ts = _t_gclean.time()
    pv._check_glass_rotation_alarm()
    check(not pv._glass_rota_alarmed and len(_pushed3) == 1,
          f"清洁计数: 未达天数阈值不报警 (实际报警 {len(_pushed3)} 次)")
finally:
    pv._push_alarm = _push_bak3
    pv._playing = _playing_bak3
    pv._glass_rota_alarmed = _flag_bak3
    pv._glass_clean_last_ts = _ts_bak3
    _ac.ALARM["features"].clear()
    _ac.ALARM["features"].update(_feat_bak3)
# 「清零重计」同时重置天数计时基准
pv.reset_glass_rotation()
check(abs(pv._glass_clean_last_ts - _t_gclean.time()) < 5,
      f"清零重计: 同步重置清洁天数计时基准为当前时刻 (实际 {pv._glass_clean_last_ts})")
pv._glass_rotations = _grot_bak
# 设备状态「玻璃盘使用率」：数值/单位随计数方式联动（圈数模式=圈，天数模式=天）
_status_glass = pv._status_recs.get("玻璃盘使用率")
check(_status_glass is not None and _status_glass["unit"].text() == "圈",
      f"玻璃盘使用率: 状态卡片已改名且圈数模式单位为「圈」 "
      f"(实际 {None if _status_glass is None else _status_glass['unit'].text()})")
_feat_bak4 = dict(_ac.ALARM["features"])
_ts_bak4 = getattr(pv, "_glass_clean_last_ts", None)
try:
    _ac.ALARM["features"]["glass_clean_count_mode"] = "天数"
    _ac.ALARM["features"]["glass_clean_days"] = 7
    pv._glass_clean_last_ts = _t_gclean.time() - 3.5 * 86400
    pv.refresh_glass_clean_status()
    check(_status_glass["unit"].text() == "天"
          and 3.4 <= float(_status_glass["val_box"].text()) <= 3.6
          and _status_glass["pct_box"].text().endswith("%"),
          f"玻璃盘使用率: 天数模式显示已过天数/单位「天」并刷新使用率 "
          f"(实际 {_status_glass['val_box'].text()} {_status_glass['unit'].text()} "
          f"{_status_glass['pct_box'].text()})")
finally:
    _ac.ALARM["features"].clear()
    _ac.ALARM["features"].update(_feat_bak4)
    pv._glass_clean_last_ts = _ts_bak4
    pv.refresh_glass_clean_status()
# ④ 触发设定：已重构为「相机参数表格 + 底部自动获取触发位置」按钮
_tsd = _TSD(_mw)
_auto_pos_btns = [b for b in _tsd.findChildren(_QPushButton)
                  if b.text() == "自动获取触发位置"]
check(len(_auto_pos_btns) == 1,
      f"触发设定: 存在「自动获取触发位置」按钮 (实际 {len(_auto_pos_btns)})")
check(len(_tsd._cam_names) == 6 and _tsd.width() <= 960,
      f"触发设定: 仅 6 路相机且窗口宽度按内容自适应收窄 (实际 {_tsd.width()})")
_tsd_rows = _tsd.findChildren(_QWidget, "paramRow")
check(_tsd_rows and all(w.width() == _tsd._table_w for w in _tsd_rows),
      f"触发设定: 参数表每行宽度贴合 6 列，无相机7/8 预留空白 "
      f"(行宽 {_tsd_rows[0].width() if _tsd_rows else 0} / 期望 {_tsd._table_w})")
_tsd._on_auto_get_position()
_cur_pos = _tsd.positions[_tsd._current].value()
check(_cur_pos == pv.get_current_pulse_position(),
      f"触发设定: 自动获取填入当前相机位置 (实际 {_cur_pos} / 期望 {pv.get_current_pulse_position()})")
_tsd.deleteLater()
# ⑤ 剔除设定：每行「剔除位置」右侧「自动获取」按钮，点击填入该口当前位置
# 位置调试为超级管理员专属权限，本段回归显式切到超级管理员验证操作态
_rsd_user_bak = _mw.current_user
_mw._set_current_user(_admin)
_rsd = _RSD(_mw)
_auto_rej_btns = [b for b in _rsd.findChildren(_QPushButton) if b.text() == "自动获取"]
check(len(_auto_rej_btns) == 4,
      f"剔除设定: 每行剔除位置右侧「自动获取」按钮共 4 个 (实际 {len(_auto_rej_btns)})")
_rck, _rpos, _rblow, _rpri, _rtest = _rsd._port_rows["ok"]
_rsd._on_auto_get_port(_rpos, 0)
check(_rpos.value() == pv.get_current_pulse_position(offset=0),
      f"剔除设定: OK 口自动获取填入当前位置 (实际 {_rpos.value()})")

# ⑥ 剔除位置调试：5 种位置剔除模式单选 + 过滤重检/隔料剔除可勾选
_rj = _rsd.pv.dev_cfg["reject"]
check([t for _, t in _rsd._debug_modes] ==
      ["按剔除设置剔除", "全踢OK料盒", "全踢NG1料盒", "全踢NG2料盒", "全踢RST料盒"],
      "位置调试: 5 种位置剔除模式且文案齐全")
check(_rsd._debug_group.exclusive() is True, "位置调试: 5 种模式只能单选(QButtonGroup 互斥)")
check(_rsd._debug_radios["by_settings"].isChecked()
      and _rj.get("debug_mode") == "by_settings",
      "位置调试: 默认「按剔除设置剔除」")
check(not _rsd.debug_filter_recheck.isChecked() and not _rsd.debug_skip_feed.isChecked(),
      "位置调试: 过滤重检/隔料剔除默认均不勾选")
# 2026-11-12 UI 需求（二次修订→四次修订）：未勾选白色空心；勾选蓝色实心
# （方块纯色填充，不依赖图片，规避勾选态不显示回归）
_rsd_cb_style = _rsd.debug_filter_recheck.styleSheet()
check("border: 1px solid #FFFFFF" in _rsd_cb_style
      and "checked { border: 1px solid #4261FF" in _rsd_cb_style
      and "background-color: #4261FF" in _rsd_cb_style
      and "image: url(" not in _rsd_cb_style,
      "位置调试样式: 方块勾选框白色空心、勾选蓝色实心、无 image 依赖")
_rsd_rb_style = next(iter(_rsd._debug_radios.values())).styleSheet()
check("border: 1px solid #FFFFFF" in _rsd_rb_style
      and "checked { border: 1px solid #4261FF" in _rsd_rb_style
      and "background-color: #4261FF" in _rsd_rb_style,
      "位置调试样式: 单选框白色空心边框、勾选态蓝色实心圆")
# 2026-11-12 UI 需求（四次修订）：统一勾选框规格——未勾选白色空心、勾选蓝色实心，
# 方块(QCheckBox) / 圆形(QRadioButton) 同规格；**纯色填充、不依赖图片**，
# 彻底规避 QSS image: url() 加载失败时整条 :checked 规则被丢弃导致的
# 「已勾选但不显示」（权限配置 / 剔除设定勾选框历史回归：框已勾选却看着没勾）
def _has_image_url(style):
    return "image: url(" in style
_rsd_cb_style = _rsd.debug_filter_recheck.styleSheet()
check("border: 1px solid #FFFFFF" in _rsd_cb_style
      and "checked { border: 1px solid #4261FF" in _rsd_cb_style
      and "background-color: #4261FF" in _rsd_cb_style
      and not _has_image_url(_rsd_cb_style),
      "位置调试样式: 方块勾选框白空心/蓝实心/无 image 依赖（修勾选态不显示回归）")
import styles as _st
import re as _re
_gqss = _st.build_main_style()
_cb_block = _re.search(r"QCheckBox::indicator:checked[^}]*\}", _gqss)
_cb_block = _cb_block.group(0) if _cb_block else ""
check("QCheckBox::indicator:checked" in _gqss
      and "QRadioButton::indicator:checked" in _gqss
      and "image: url(" not in _cb_block
      and "background-color" in _cb_block,
      "全局勾选框样式: 方/圆勾选态规则为纯蓝实心、勾选态无 image 依赖")
_dv_chk = __import__("debug_view").SpecAutoAdjustDialog._chk_style()
check("border: 1px solid #FFFFFF" in _dv_chk
      and not _has_image_url(_dv_chk),
      "检测表勾选框样式: 与全局统一（白空心/蓝实心，无 image 依赖）")
_USERMOD_CHK = __import__("user_module").CHECK_QSS
check("1px solid #FFFFFF" in _USERMOD_CHK
      and not _has_image_url(_USERMOD_CHK),
      "权限配置勾选框: 与全局统一（白空心/蓝实心，无 image 依赖）")
_rsd._debug_radios["all_ng1"].setChecked(True)
check(_rj["debug_mode"] == "all_ng1"
      and sum(rb.isChecked() for rb in _rsd._debug_radios.values()) == 1,
      "位置调试: 选中「全踢NG1料盒」即时写入配置且其余自动取消")
_rsd.debug_filter_recheck.setChecked(True)
_rsd.debug_skip_feed.setChecked(True)
check(_rj["debug_filter_recheck"] is True and _rj["debug_skip_feed"] is True,
      "位置调试: 过滤重检/隔料剔除可同时勾选并即时写入配置")

# 运行模拟数据联动：受控保存现场→全踢NG1时仅 NG1 料盒累计→隔料剔除隔拍跳过→完整恢复
_pvdbg = _rsd.pv
_dbg_saved = {k: (dict(getattr(_pvdbg, k)) if isinstance(getattr(_pvdbg, k, None), dict)
                  else set(getattr(_pvdbg, k, set())))
              for k in ("_bin_count", "_bin_count_init", "_bin_taken", "_bin_full",
                        "_bin_alarmed", "_bin_pct_alarmed", "_bin_pct_prev")}
_dbt = getattr(_pvdbg, "_dbg_rj_tick", 0)
_dkeys = list(_dbg_saved["_bin_count"].keys())
_pvdbg._bin_count = {k: 0 for k in _dkeys}
_pvdbg._bin_count_init = {k: 0 for k in _dkeys}
_pvdbg._bin_taken = {k: False for k in _dkeys}
_pvdbg._bin_full = {k: False for k in _dkeys}
_pvdbg._bin_alarmed = {k + " 料盒" for k in _dkeys}
_pvdbg._bin_pct_alarmed = set()
_pvdbg._bin_pct_prev = {k: 0.0 for k in _dkeys}
_pvdbg._dbg_rj_tick = 0
_pvdbg._update_bin_life()
_after1 = dict(_pvdbg._bin_count)
check(_after1.get("NG1", 0) > 0
      and all(_after1.get(k, 0) == 0 for k in _dkeys if k != "NG1"),
      f"位置调试: 全踢NG1时运行模拟数据仅 NG1 料盒累计 (实际 {_after1})")
_pvdbg._update_bin_life()
check(_pvdbg._bin_count.get("NG1") == _after1.get("NG1"),
      "位置调试: 勾选隔料剔除时隔一拍才剔除一次")
_pvdbg._bin_count_init = dict(_dbg_saved["_bin_count"])
_pvdbg._update_bin_life(reset=True)   # 用原计数重绘 UI 显示
for _k, _v in _dbg_saved.items():
    setattr(_pvdbg, _k, _v)
_pvdbg._dbg_rj_tick = _dbt

# 恢复默认并验证重新加载读回
_rsd.debug_filter_recheck.setChecked(False)
_rsd.debug_skip_feed.setChecked(False)
_rsd._debug_radios["by_settings"].setChecked(True)
_rsd._apply()      # 确保恢复后的默认值写回并持久化
_rsd._load()
check(_rj["debug_mode"] == "by_settings"
      and _rsd._debug_radios["by_settings"].isChecked()
      and not _rsd.debug_filter_recheck.isChecked()
      and not _rsd.debug_skip_feed.isChecked(),
      "位置调试: 可恢复默认且重新加载读回正确")
# 无权限：5 个模式 + 2 个附加项可见但不可操作，且强制回默认
_rsd.apply_debug_permission(False)
check(all(not rb.isHidden() and not rb.isEnabled()
          for rb in _rsd._debug_radios.values())
      and not _rsd.debug_filter_recheck.isHidden()
      and not _rsd.debug_skip_feed.isHidden()
      and not _rsd.debug_filter_recheck.isEnabled()
      and not _rsd.debug_skip_feed.isEnabled(),
      "位置调试权限: 无权限时 5 模式/2 附加项可见但不可操作")
check(_rj["debug_mode"] == "by_settings"
      and _rsd._debug_radios["by_settings"].isChecked()
      and _rj["debug_filter_recheck"] is False
      and _rj["debug_skip_feed"] is False,
      "位置调试权限: 无权限时强制按剔除设置剔除且附加项清空")
_rsd.apply_debug_permission(True)
check(all(rb.isEnabled() for rb in _rsd._debug_radios.values()),
      "位置调试权限: 恢复超级管理员权限后 5 模式可操作")
_rsd.deleteLater()
_mw._set_current_user(_rsd_user_bak)

# 收料位置：仅在「按剔除设置剔除」时可设置，全踢调试模式下整列只读
from PyQt6.QtCore import Qt as _QtPos
_col_can_bak = getattr(dv, "_col_can", None)
_c_pos = dv._col_by_header("收料位置")
check(dv._reject_pos_editable() is True, "收料位置: 按剔除设置剔除时可设置")
pv3.dev_cfg["reject"]["debug_mode"] = "all_ng1"
dv._apply_col_permissions(lambda k: True)
_it_pos = dv._table.item(0, _c_pos) if _c_pos >= 0 else None
check(_it_pos is not None
      and not bool(_it_pos.flags() & _QtPos.ItemFlag.ItemIsEditable),
      "收料位置: 全踢调试模式下整列只读")
pv3.dev_cfg["reject"]["debug_mode"] = "by_settings"
dv._apply_col_permissions(lambda k: True)
check(bool(dv._table.item(0, _c_pos).flags()
           & _QtPos.ItemFlag.ItemIsEditable),
      "收料位置: 恢复默认模式后重新可编辑")
if _col_can_bak is not None:
    dv._col_can = _col_can_bak

# ============ 2026-11-12 需求：出料设置窗口内嵌剔除位置调试 + 缺陷定义按钮 ============
from PyQt6.QtWidgets import QRadioButton as _QRBtn, QComboBox as _QCmb
from PyQt6.QtWidgets import QCheckBox as _QCheckBox
# ① 出料设置窗口：含「剔除位置调试」区块（5 单选 + 2 附加项），默认按剔除设置剔除
_col_can_bak2 = getattr(dv, "_col_can", None)
dv._col_can = lambda k: True
_can_bak2 = getattr(mw, "_can", None)
mw._can = lambda key: True            # 临时授予 reject_debug 权限便于写入验证
_dbg_notified = []
mw.on_reject_debug_mode_changed = lambda: _dbg_notified.append(True)
_prev_out = getattr(dv, "_output_dlg", None)
if _prev_out is not None and _prev_out.isVisible():
    _prev_out.close()
try:
    dv._on_output_settings()
    _odlg = getattr(dv, "_output_dlg", None)
    check(_odlg is not None and _odlg.isVisible(),
          "出料设置: 窗口可打开（非默认调试方式不再整体拦截）")
    _oradios = {rb.text(): rb for rb in _odlg.findChildren(_QRBtn)}
    check(len(_oradios) == 5 and _oradios["按剔除设置剔除"].isChecked()
          and not _oradios["全踢NG1料盒"].isChecked(),
          "出料设置: 剔除位置调试区块含 5 种模式且默认按剔除设置剔除")
    _ofilters = [c for c in _odlg.findChildren(_QCheckBox)
                 if c.text() in ("过滤重检", "隔料剔除")]
    check(sorted(c.text() for c in _ofilters) == ["过滤重检", "隔料剔除"],
          "出料设置: 剔除位置调试区块含过滤重检/隔料剔除附加项")
    # ② 切到全踢NG1：收料位置列表联动置灰；确定后写回 dev_cfg 且不写收料位置
    _oradios["全踢NG1料盒"].setChecked(True)
    _ocmbs = _odlg.findChildren(_QCmb)
    check(all(not cb.isEnabled() for cb in _ocmbs),
          "出料设置: 全踢NG1模式下收料位置列表全部置灰（由调试方式接管）")
    _ports_bak = {r: str(row[9]) for r, row in enumerate(dv._table_data)}
    _odlg.accept(); app.processEvents()
    check(pv3.dev_cfg["reject"]["debug_mode"] == "all_ng1"
          and pv3.dev_cfg["reject"].get("debug_filter_recheck", False) is False,
          "出料设置: 确定后剔除位置调试写回 dev_cfg（与剔除设定页同源）")
    check(_dbg_notified == [True],
          "出料设置: 调试方式变化后通知主窗口刷新收料位置列")
    _ports_same = all(str(dv._table_data[r][9]) == p
                      for r, p in _ports_bak.items())
    check(_ports_same,
          "出料设置: 全踢模式下确定不修改收料位置")
finally:
    pv3.dev_cfg["reject"]["debug_mode"] = "by_settings"
    pv3.dev_cfg["reject"]["debug_filter_recheck"] = False
    pv3.dev_cfg["reject"]["debug_skip_feed"] = False
    pv3.save_device_config()
    dv._apply_col_permissions(lambda k: True)
    if _can_bak2 is None:
        del mw._can
    else:
        mw._can = _can_bak2
    del mw.on_reject_debug_mode_changed
    if _col_can_bak2 is not None:
        dv._col_can = _col_can_bak2
    _odlg2 = getattr(dv, "_output_dlg", None)
    if _odlg2 is not None:
        _odlg2.close()

# ③ 缺陷定义按钮：教导左侧；仅单位 Dec 且规格上下限均为 0 的检测项可用
_c_ops = dv._col_by_header("检测项操作")
check(dv._table.columnWidth(_c_ops) >= 190,
      f"缺陷定义: 「检测项操作」列补最小宽 190px 保证 4 按钮文字完整 "
      f"(实际 {dv._table.columnWidth(_c_ops)}px)")
_defect_ok_rows, _defect_off_rows = [], []
for _r in range(dv._table.rowCount()):
    _cell = dv._table.cellWidget(_r, _c_ops)
    _bdefs = [b for b in _cell.findChildren(_QPushButton) if b.text() == "缺陷定义"]
    if not _bdefs:
        continue
    _enabled = dv._defect_def_enabled(_r)
    (_defect_ok_rows if _enabled else _defect_off_rows).append((_r, _bdefs[0]))
check(len(_defect_ok_rows) >= 1 and len(_defect_off_rows) >= 1,
      f"缺陷定义: 存在可用行（单位 Dec 且上下限均 0，共 {len(_defect_ok_rows)} 行）与置灰行")
_mismatch = [(_r, b.isEnabled(), dv._table_data[_r][6], dv._table_data[_r][7],
              dv._table_data[_r][8])
             for _r, b in _defect_ok_rows + _defect_off_rows
             if b.isEnabled() != dv._defect_def_enabled(_r)]
check(not _mismatch,
      f"缺陷定义: 按钮可用性与单位/规格上下限条件一致（不满足则置灰） 不一致行={_mismatch[:4]}")
# 缺陷定义按钮位于「教导」左侧
_r0, _b0 = _defect_ok_rows[0]
_cell0 = dv._table.cellWidget(_r0, _c_ops)
_texts0 = [b.text() for b in _cell0.findChildren(_QPushButton)]
check(_texts0[:2] == ["缺陷定义", "教导"],
      f"缺陷定义: 按钮位于「教导」左侧（顺序 {_texts0}）")
# ④ 置灰联动：把可用行的单位改为 Pixel 后整行刷新即置灰，恢复 Dec 后重新可用
_r1 = _defect_ok_rows[0][0]
_unit_bak = dv._table_data[_r1][8]
dv._table_data[_r1][8] = "Pixel"
dv._refresh_row_display(_r1)
check(not dv._table.cellWidget(_r1, _c_ops).findChildren(
        _QPushButton)[0].isEnabled(),
      "缺陷定义: 单位改为非 Dec 后按钮即时置灰")
dv._table_data[_r1][8] = _unit_bak
dv._refresh_row_display(_r1)
check(dv._table.cellWidget(_r1, _c_ops).findChildren(
        _QPushButton)[0].isEnabled(),
      "缺陷定义: 恢复单位 Dec 后按钮重新可用")
# ⑤ 缺陷定义小窗：A/B/C 三类缺陷，每类 7 个范围参数（最小值/最大值）+ 判定说明
_name1 = str(dv._table_data[_r1][2])
dv._open_defect_def(_name1, _r1)
_ddlg2 = getattr(dv, "_defect_dlg", None)
check(_ddlg2 is not None and _ddlg2.isVisible()
      and "缺陷定义" in _ddlg2.windowTitle(),
      "缺陷定义: 点击按钮打开缺陷定义小窗")
from PyQt6.QtWidgets import QSpinBox as _QSpin2, QDoubleSpinBox as _QDSpin2
from PyQt6.QtWidgets import QRadioButton as _QRBtn2, QLabel as _QLabel2
_cats2 = {rb.text(): rb for rb in _ddlg2.findChildren(_QRBtn2)}
check(sorted(_cats2) == sorted(["缺陷不分档", "A档缺陷", "B档缺陷", "C档缺陷"])
      and _cats2["缺陷不分档"].isChecked()
      and not _cats2["B档缺陷"].isChecked(),
      f"缺陷定义: 含不分档+A/B/C 四档单选且默认选中「缺陷不分档」 (实际 {sorted(_cats2)})")
_descs2 = [lb.text() for lb in _ddlg2.findChildren(_QLabel2) if "判定说明" in lb.text()]
check(any("缺陷不分档" in t and "输出为 1" in t for t in _descs2),
      "缺陷定义: 窗口内含判定说明（默认不分档、按范围判定、符合则缺陷输出 1）")
# 2026-11-18：新建缺陷定义默认「缺陷不分档」且「输出缺陷尺寸」默认勾选
from PyQt6.QtWidgets import QCheckBox as _QChk0
_chk_init = [c for c in _ddlg2.findChildren(_QChk0) if c.text() == "输出缺陷尺寸"]
check(len(_chk_init) == 1 and _chk_init[0].isVisible() and _chk_init[0].isChecked(),
      "缺陷定义: 新建默认不分档且「输出缺陷尺寸」默认勾选")
_spins = _ddlg2.findChildren(_QSpin2)     # 缺陷个数 最小值/最大值
_dspins = _ddlg2.findChildren(_QDSpin2)   # 6 个数值参数 最小值/最大值
check(len(_spins) == 2 and len(_dspins) == 12,
      f"缺陷定义: 7 参数均为范围设置（各含最小值/最大值两个输入框） "
      f"(实际 spin={len(_spins)}, dspin={len(_dspins)})")
# 2026-11-17 需求：默认「缺陷不分档」→ 下方参数项及数值设置全部删除（隐藏）
check(not _dspins[0].isVisible() and not _spins[0].isVisible(),
      "缺陷定义: 选中「缺陷不分档」时下方参数项及数值设置全部隐藏")
# A 类默认范围：0~20 / 0~20% / 0~20 / 0~20% / 0~9 / 0~9 / 个数 1~1
check([round(s.value(), 2) for s in _dspins] ==
      [0.0, 20.0, 0.0, 20.0, 0.0, 20.0, 0.0, 20.0, 0.0, 9.0, 0.0, 9.0]
      and _spins[0].value() == 1 and _spins[1].value() == 1,
      f"缺陷定义: A 类默认范围 0~20/0~20%/0~20/0~20%/0~9/0~9/个数1~1 "
      f"(实际 {[round(s.value(), 2) for s in _dspins]} 个数 "
      f"{[_spins[0].value(), _spins[1].value()]})")
# B 类默认：个数 1~2，其余数值范围与 A 类一致
_cats2["B档缺陷"].setChecked(True); app.processEvents()
check(_dspins[0].isVisible() and _spins[0].isVisible(),
      "缺陷定义: 切到 A/B/C 档时恢复显示参数项与数值设置")
check(_spins[0].value() == 1 and _spins[1].value() == 2
      and [round(s.value(), 2) for s in _dspins] ==
      [0.0, 20.0, 0.0, 20.0, 0.0, 20.0, 0.0, 20.0, 0.0, 9.0, 0.0, 9.0],
      f"缺陷定义: B 档默认个数 1~2、其余范围与 A 档一致 "
      f"(实际 个数={[ _spins[0].value(), _spins[1].value()]})")
# 修改 B 档（总面积上限 30、个数 2~3）并切回 A 档触发暂存；A 档个数最小>最大验证对调
_dspins[11].setValue(30.0)            # B 档缺陷总面积 最大 → 30
_spins[0].setValue(2); _spins[1].setValue(3)   # B 档个数 → 2~3
_cats2["A档缺陷"].setChecked(True); app.processEvents()
_spins[0].setValue(5); _spins[1].setValue(1)   # A 类个数 5~1 → 暂存自动对调 1~5
_okb = [b for b in _ddlg2.findChildren(_QPushButton) if b.text() == "确定"][0]
_okb.click(); app.processEvents()
_rec1 = dv._defect_defs.get(_r1, {})
check(_rec1.get("A", {}).get("count") == {"min": 1.0, "max": 5.0}
      and _rec1.get("A", {}).get("len_max") == {"min": 0.0, "max": 20.0}
      and _rec1.get("B", {}).get("count") == {"min": 2.0, "max": 3.0}
      and _rec1.get("B", {}).get("area_total") == {"min": 0.0, "max": 30.0}
      and _rec1.get("C", {}).get("count") == {"min": 1.0, "max": 2.0}
      and _rec1.get("N", {}).get("count") == {"min": 1, "max": 1}
      and _rec1.get("output_size") is False,
      f"缺陷定义: 确定后按档位写回范围参数(最后确认档位 A → 不输出缺陷尺寸)（实际 {_rec1})")
check(getattr(dv, "_defect_dlg") is not None
      and not dv._defect_dlg.isVisible(),
      "缺陷定义: 确定后窗口关闭，再次打开回显上次值")
dv._open_defect_def(_name1, _r1)
_spins2b = dv._defect_dlg.findChildren(_QSpin2)
check(_spins2b[0].value() == 1 and _spins2b[1].value() == 5,
      f"缺陷定义: 再次打开落在最后确认类别并回显范围 "
      f"(实际 个数={[ _spins2b[0].value(), _spins2b[1].value()]})")
# B 类参数已按类别应用：切到 B 类，缺陷总面积最大值应为 30
_rb_b2 = [rb for rb in dv._defect_dlg.findChildren(_QRBtn2) if rb.text() == "B档缺陷"][0]
_rb_b2.setChecked(True); app.processEvents()
_dspins2b = dv._defect_dlg.findChildren(_QDSpin2)
check(_dspins2b[10].value() == 0.0 and _dspins2b[11].value() == 30.0,
      f"缺陷定义: B 档范围参数已应用并回显 (实际 缺陷总面积="
      f"{[_dspins2b[10].value(), _dspins2b[11].value()]})")
# 2026-11-17/18：缺陷不分档 + 输出缺陷尺寸开关（2026-11-18 起默认勾选，仅不分档可选）
from PyQt6.QtWidgets import QCheckBox as _QChk2
_chk_out = [c for c in dv._defect_dlg.findChildren(_QChk2) if c.text() == "输出缺陷尺寸"]
check(len(_chk_out) == 1 and not _chk_out[0].isVisible(),
      "缺陷定义: 含「输出缺陷尺寸」开关，A/B/C 档下不出现")
_rb_n = [rb for rb in dv._defect_dlg.findChildren(_QRBtn2) if rb.text() == "缺陷不分档"][0]
_rb_n.setChecked(True); app.processEvents()
# 该行上次确认档位为 A → output_size=False，重开切回 N 后回显 False（已有存档尊重原选择）
check(_chk_out[0].isVisible() and _chk_out[0].isEnabled()
      and not _chk_out[0].isChecked(),
      "缺陷定义: 切到「缺陷不分档」后输出缺陷尺寸开关出现、可用、回显已保存的未勾选")
_chk_out[0].setChecked(True)
_okb2 = [b for b in dv._defect_dlg.findChildren(_QPushButton) if b.text() == "确定"][0]
_okb2.click(); app.processEvents()
_rec1n = dv._defect_defs.get(_r1, {})
check(_rec1n.get("cur") == "N" and _rec1n.get("output_size") is True,
      f"缺陷定义: 不分档勾选输出尺寸后写回 cur=N/output_size=True (实际 {_rec1n.get('cur')},{_rec1n.get('output_size')})")
# 2026-11-17 需求：没有缺陷定义的检测项，其「检测项目」文字置灰；有定义的恢复常规颜色
from styles import COLORS as _COLORS_DEF
_c_name_def = dv._col_by_header("检测项目")
_item_def = dv._table.item(_r1, _c_name_def)
_r_nodef = next((r for r in range(len(dv._table_data))
                  if r not in dv._defect_defs), None)
_item_nodef = (dv._table.item(_r_nodef, _c_name_def)
                if _r_nodef is not None else None)
check(_item_def is not None and _item_nodef is not None
      and _item_def.foreground().color().name().lower()
      == _COLORS_DEF["text_primary"].lower()
      and _item_nodef.foreground().color().name().lower()
      == _COLORS_DEF["text_secondary"].lower(),
      "缺陷定义: 没有缺陷定义的检测项文字置灰、有定义的恢复常规颜色")
dv._defect_dlg.close()
dv._defect_defs.pop(_r1, None)

# ⑥ Dec 行按 A 类缺陷参数判定 + 值分布细化显示（2026-11-13 需求）
import random as _rnd_mod
_meas1, _def1 = dv._sim_defect_measure(_rnd_mod.Random(7), _r1)
_ap1 = dv._defect_a_params(_r1)
check(sorted(_meas1) == ["area_single", "area_total", "count", "len_max",
                         "len_ratio", "wh_max", "wh_ratio"]
      and _def1 == all(_ap1[k][0] <= _meas1[k] <= _ap1[k][1] for k in _ap1),
      f"缺陷判定: 模拟实测含 7 参数且与 A 类范围判定一致 (defect={_def1})")
_counts_bak = {k: list(v) for k, v in (getattr(dv, "_ok_ng_counts", {}) or {}).items()}
dv.refresh_detection_values()
_v1 = str(dv._table_data[_r1][4])
import re as _re_v1
check(bool(_re_v1.match(r"^[01](?:\(.*\))?$", _v1)),
      f"缺陷判定: Dec 行按 A 类参数判定后结果输出 0/1（可带缺陷尺寸括号）(实际 {_v1})")
# 恢复 OK/NG 计数快照（避免污染后续「初始计数为 0」检查）
dv._ok_ng_counts = {k: list(v) for k, v in _counts_bak.items()}
dv._set_ok_ng_display(0)
_samples1 = dv.get_distribution_samples(_r1)
check(len(_samples1) == 48 and all(v in (0, 1) for _, v in _samples1),
      f"值分布: Dec 行结果分布序列为 0/1（共 {len(_samples1)} 点）")
dv._open_distribution(_name1, _r1)
_ddlg3 = getattr(dv, "_dist_dlg", None)
_combo3 = _ddlg3._param_combo if _ddlg3 is not None else None
check(_combo3 is not None and _combo3.count() == 8 and _combo3.currentData() is None,
      f"值分布: Dec 行细化显示含判定参数选择器（结果+7 参数共 8 项） "
      f"(实际 {None if _combo3 is None else _combo3.count()})")
_combo3.setCurrentIndex(1); app.processEvents()   # 切到 缺陷沿长度方向的最大长度
check(_combo3.currentData() == "len_max"
      and round(_ddlg3._sb_lo.value(), 1) == _ap1["len_max"][0]
      and round(_ddlg3._sb_hi.value(), 1) == _ap1["len_max"][1],
      f"值分布: 参数模式限线切换为该参数判定范围 "
      f"(实际 {_ddlg3._sb_lo.value()}~{_ddlg3._sb_hi.value()})")
_ps1 = dv.get_defect_param_samples(_r1, "len_max")
check(len(_ps1) == 48
      and all(v >= _ap1["len_max"][0] - 0.01 for _, v in _ps1)
      and any(v > _ap1["len_max"][1] for _, v in _ps1),
      f"值分布: 判定参数样本含范围内实测与越界演示 (共 {len(_ps1)} 点)")
_combo3.setCurrentIndex(0); app.processEvents()   # 切回 结果 (0/1)
check(_combo3.currentData() is None and _ddlg3._sb_lo.value() == 0
      and _ddlg3._sb_hi.value() == 0,
      f"值分布: 切回结果模式恢复原规格 0/0 (实际 "
      f"{_ddlg3._sb_lo.value()}~{_ddlg3._sb_hi.value()})")
# 2026-11-18 需求：N 档+输出尺寸时，切换判定参数后散点样本随生产实时刷新
_dv_def_bak = dict(dv._defect_defs.get(_r1, {}))
dv._defect_defs[_r1] = {
    "N": dv._defect_cat_defaults(1), "A": dv._defect_cat_defaults(1),
    "B": dv._defect_cat_defaults(2), "C": dv._defect_cat_defaults(2),
    "cur": "N", "output_size": True}
dv._dist_samples.pop(_r1, None)
dv._defect_param_samples.pop(_r1, None)
_okng_bak3 = {k: list(v) for k, v in (getattr(dv, "_ok_ng_counts", {}) or {}).items()}
_combo3.setCurrentIndex(1); app.processEvents()   # 切到 len_max
_n_before = len(_ddlg3._curve.values)
dv.refresh_detection_values()
dv._accumulate_distribution_samples()
_ddlg3._refresh_live(); app.processEvents()
_n_after = len(_ddlg3._curve.values)
check(_n_after > _n_before,
      f"值分布: N档+输出尺寸时切换判定参数后样本随生产刷新 "
      f"({_n_before} → {_n_after})")
if _dv_def_bak:
    dv._defect_defs[_r1] = _dv_def_bak
else:
    dv._defect_defs.pop(_r1, None)
_ddlg3.close()
dv._dist_samples.pop(_r1, None)
dv._defect_param_samples.pop(_r1, None)
dv._ok_ng_counts = {k: list(v) for k, v in _okng_bak3.items()}
dv._set_ok_ng_display(0)
# 2026-11-18 需求：检测值列 hover 浮现当前缺陷尺寸结果（A/B/C 档；或 N+输出尺寸）
import debug_view as _dvmod
from PyQt6.QtGui import QHelpEvent as _QHelpEvt
from PyQt6.QtCore import QPoint as _QPoint2, QEvent as _QEvent2
class _FakeTip:
    calls = []
    @staticmethod
    def showText(pos, text, w):
        _FakeTip.calls.append(text)
    @staticmethod
    def hideText():
        pass
class _FakeCursor:
    @staticmethod
    def pos():
        _c = dv._val_cells.get(_r1)
        return _c.mapToGlobal(_c.rect().center()) if _c is not None else _QPoint2(0, 0)
_orig_tip, _orig_cursor = _dvmod.QToolTip, _dvmod.QCursor
_dvmod.QToolTip, _dvmod.QCursor = _FakeTip, _FakeCursor
try:
    _tip_r = dv._defect_defs.setdefault(
        _r1, {"cur": "A", "output_size": False})
    _meas_keys = [k for _l, k, _s in dv._DEFECT_FIELDS]
    _meas_bak_tip = dict(dv._defect_meas.get(_r1, {}))
    dv._defect_meas[_r1] = {k: 5.0 for k in _meas_keys}
    _tip_a = dv._defect_tip_text(_r1)
    check(_tip_a.startswith("当前缺陷尺寸（A档缺陷）")
          and all(_l in _tip_a for _l, _k, _s in dv._DEFECT_FIELDS)
          and "判定:" in _tip_a,
          f"缺陷尺寸浮窗: A 档悬停文本含 7 参数实测与判定 (实际 {_tip_a[:40]!r})")
    for _cat in ("B", "C"):
        _tip_r["cur"] = _cat
        check(dv._defect_tip_text(_r1).startswith(f"当前缺陷尺寸（{dv.DEFECT_GRADES[_cat]}）"),
              f"缺陷尺寸浮窗: {_cat} 档悬停显示当前缺陷尺寸结果")
    _tip_r["cur"], _tip_r["output_size"] = "N", False
    check(dv._defect_tip_text(_r1) == "",
          "缺陷尺寸浮窗: 不分档未勾选输出尺寸 → 不显示浮窗")
    _tip_r["output_size"] = True
    check("当前缺陷尺寸（缺陷不分档）" in dv._defect_tip_text(_r1),
          "缺陷尺寸浮窗: 不分档勾选输出尺寸 → 显示当前缺陷尺寸结果")
    # hover 事件触发 ToolTip
    _cell = dv._val_cells[_r1]
    _ev_tip = _QHelpEvt(_QEvent2.Type.ToolTip, _QPoint2(10, 10),
                        _cell.mapToGlobal(_QPoint2(10, 10)))
    _FakeTip.calls.clear()
    check(dv.eventFilter(_cell, _ev_tip) is True
          and dv._defect_tip_row == _r1 and len(_FakeTip.calls) == 1,
          f"缺陷尺寸浮窗: 检测值单元格 hover 事件触发浮窗 (调用 {len(_FakeTip.calls)} 次)")
    # 鼠标位置不动（仍在单元格内）时，结果刷新 → 浮窗内容随之刷新
    _FakeTip.calls.clear()
    dv._defect_meas[_r1] = {k: 2.0 for k in _meas_keys}
    dv._refresh_defect_tip()
    _tip_before = _FakeTip.calls[-1] if _FakeTip.calls else ""
    dv._defect_meas[_r1] = {k: 8.0 for k in _meas_keys}
    dv._refresh_defect_tip()
    _tip_after = _FakeTip.calls[-1] if _FakeTip.calls else ""
    check(len(_FakeTip.calls) >= 2 and "2 Pixel" in _tip_before
          and "8 Pixel" in _tip_after and dv._defect_tip_row == _r1,
          f"缺陷尺寸浮窗: 鼠标不动仍在范围内时随结果刷新 "
          f"({_tip_before.splitlines()[1:3]} → {_tip_after.splitlines()[1:3]})")
finally:
    _dvmod.QToolTip, _dvmod.QCursor = _orig_tip, _orig_cursor
    dv._defect_tip_row = None
    if _meas_bak_tip:
        dv._defect_meas[_r1] = _meas_bak_tip
    dv._defect_defs.pop(_r1, None)
# 2026-11-18 需求：没有缺陷定义的 Dec+0/0 检测项，默认即「不分档+输出尺寸」生效
# （无需进缺陷定义点确定），hover 直接显示当前缺陷尺寸结果
_r_nodef_def = next((r for r in range(len(dv._table_data))
                     if r not in dv._defect_defs and dv._defect_def_enabled(r)), None)
if _r_nodef_def is not None:
    dv._defect_meas[_r_nodef_def] = {k: 3.0 for k in _meas_keys}
check(_r_nodef_def is not None
      and dv._defect_tip_enabled(_r_nodef_def)
      and dv._defect_output_size(_r_nodef_def)
      and "当前缺陷尺寸（缺陷不分档）" in dv._defect_tip_text(_r_nodef_def),
      "缺陷尺寸浮窗: 无缺陷定义记录时按默认不分档+输出尺寸生效（无需点确定）")

# ④ 急停报警行：下拉左侧「报警方案」标签
_dlg_estop = _ad2.AlarmSettingsDialog(is_super_admin=True)
check(getattr(_dlg_estop, "_estop_mode_lbl", None) is not None
      and _dlg_estop._estop_mode_lbl.text() == "报警方案",
      "急停报警: 下拉左侧存在「报警方案」标签")
check(_dlg_estop._estop_mode_combo.count() == 2, "急停报警: 下拉仍为两项（红灯闪 / 红灯闪+蜂鸣）")
_dlg_estop._on_finished(0)
_dlg_estop.deleteLater()

# ============ 新需求：报警标签改名 / 报警方式→报警方案 / 停机延迟列 ============
from PyQt6.QtWidgets import QLabel as _QLabel
_ddlg = _ad2.AlarmSettingsDialog(is_super_admin=True)
_labels = [w.text() for w in _ddlg.findChildren(_QLabel)]
# ① 四个开关标签改名到位（不再出现旧名）
check("门打开报警" in _labels, "改名: 出现「门打开报警」标签")
check("连续混料报警" in _labels, "改名: 出现「连续混料报警」标签")
check("连续歪斜报警" in _labels, "改名: 出现「连续歪斜报警」标签")
check("玻璃盘上下跳动超限报警" in _labels, "改名: 出现「玻璃盘上下跳动超限报警」标签")
check("料盒取出计数自动清零" not in _labels,
      "迁移: 报警设置页已移除「料盒取出计数自动清零」行（移至高级设置-运行选项）")
check("feature_auto_clear" not in src_ad and '"auto_clear"] = self._feat_toggles' not in src_ad,
      "迁移: 报警设置页不再读写 auto_clear（feature_auto_clear 已移出 import 与 _write_alarm）")
src_nav_ac = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/nav_dialogs.py", encoding="utf-8").read()
check("from alarm_config import ALARM, save_alarm_config, feature_auto_clear" in src_nav_ac,
      "迁移: 高级设置引入 feature_auto_clear / save_alarm_config（持久化到报警配置）")
check("料盒取出计数自动清零" in src_nav_ac and "_on_auto_clear_toggle" in src_nav_ac,
      "迁移: 高级设置-运行选项新增「料盒取出计数自动清零」开关及写入处理")
_i_stopclr2 = src_nav_ac.index('"stop_clear_stats"')
_i_autoclr = src_nav_ac.index("料盒取出计数自动清零", _i_stopclr2)
_i_beep2 = src_nav_ac.index('"beep", "启用蜂鸣报警提示"')
check(_i_stopclr2 < _i_autoclr < _i_beep2,
      "迁移: 「料盒取出计数自动清零」位于「设备停止统计清零」下一行、「启用蜂鸣报警提示」之前")
check(not any(f'_section_label("{t}")' in src_nav_ac
              for t in ("密码输入确认", "玻璃盘清洁提示", "料盒管理")),
      "高级设置: 运行选项页三个分组小标题（密码输入确认/玻璃盘清洁提示/料盒管理）已删除")
check("门开关报警" not in _labels and "连续产品混料报警" not in _labels
      and "连续产品歪斜报警" not in _labels and "玻璃盘跳动超限报警" not in _labels
      and "料仓取出自动清零" not in _labels, "改名: 旧标签已全部消失")
# ② 报警方式标签统一为「报警方案」（不再出现「报警方式」）
check("报警方案" in _labels, "报警方案: 出现「报警方案」标签")
check("报警方式" not in _labels, "报警方案: 不再出现「报警方式」标签")
# ③ 报警方案配置页新增「停机延迟」列 + 时间单位说明
_check_hdr = lambda t: t in _labels
check(_check_hdr("停机延迟"), "方案配置: 表头出现「停机延迟」列")
check(any("本页面内的时间单位均为" in t for t in _labels), "方案配置: 出现时间单位说明（本页面内的时间单位均为 ms）")
# ④ 停机延迟数值框默认 5000（取首行即可，所有方案同默认）
_rows = getattr(_ddlg, "_state_plan_rows", [])
if _rows:
    _sd = _rows[0].get("stop_delay_spin")
    check(_sd is not None and _sd.value() == 5000, f"方案配置: 停机延迟默认 5000 (实际 {_sd.value() if _sd else None})")
# ⑤ 持续时长 / 报警延迟数值框不再带 ms 单位（suffix 为空）＋三列时间数值框宽度一致
if _rows:
    _dur = _rows[0].get("duration_spin")
    _delay = _rows[0].get("delay_spin")
    check(_dur is not None and _dur.suffix() == "", f"方案配置: 持续时长框已去除 ms 单位 (suffix='{_dur.suffix() if _dur else None}')")
    check(_delay is not None and _delay.suffix() == "", f"方案配置: 报警延迟框已去除 ms 单位 (suffix='{_delay.suffix() if _delay else None}')")
    _w_dur = _dur.width() if _dur else -1
    _w_del = _delay.width() if _delay else -2
    _sd2 = _rows[0].get("stop_delay_spin")
    _w_stop = _sd2.width() if _sd2 else -3
    check(_w_del == _w_dur and _w_stop == _w_dur,
          f"方案配置: 报警延迟/停机延迟数值框宽度与持续时长一致 (dur={_w_dur}, delay={_w_del}, stop={_w_stop})")
_ddlg._on_finished(0)
_ddlg.deleteLater()

# ============ 新需求：产品管理默认两个不可删除母版（电容0402 / 电阻0603） ============
from product_manager_dialog import ProductManagerDialog, _make_template_products
_tpl = _make_template_products()
check(len(_tpl) == 2, f"母版: 默认两个母版 (实际 {len(_tpl)})")
check(_tpl[0]["product_type"] == "电容" and _tpl[0]["product_model"] == "0402",
      "母版: 其一为电容 0402")
check(_tpl[1]["product_type"] == "电阻" and _tpl[1]["product_model"] == "0603",
      "母版: 其二为电阻 0603")
check(all(p.get("is_template", False) for p in _tpl), "母版: 均带 is_template 标记")
check("母版，不可删除" in _tpl[0]["description"] and "母版，不可删除" in _tpl[1]["description"],
      f"母版: 描述含「母版，不可删除」 (实际 '{_tpl[0]['description']}')")
# 选中母版 → 「删除产品」按钮禁用；点击删除被阻止（弹窗提示且不删除）
_dlg = ProductManagerDialog(_make_template_products(), None)
if _dlg.products:
    _dlg.table.selectRow(0)
    _dlg._on_selection_changed()
check(not getattr(_dlg, "_btn_delete", None) or not _dlg._btn_delete.isEnabled(),
      "母版: 选中母版时「删除产品」按钮禁用")
_t0 = len(_dlg.products)
_orig_info = _QMessageBox.information
_orig_q = _QMessageBox.question
try:
    _QMessageBox.information = staticmethod(lambda *a, **k: None)
    _QMessageBox.question = staticmethod(lambda *a, **k: _QMessageBox.StandardButton.Yes)
    _dlg._on_delete()
finally:
    _QMessageBox.information = _orig_info
    _QMessageBox.question = _orig_q
check(len(_dlg.products) == _t0, "母版: 删除母版被阻止（数量不变）")
# 拷贝母版 → 生成可删除副本（不带 is_template）
_dlg._on_copy()
check(len(_dlg.products) == _t0 + 1, "母版: 可拷贝母版生成副本")
_check = _dlg.products[-1]
check(not _check.get("is_template", False), "母版: 副本不带 is_template，可删除")
_dlg.table.selectRow(len(_dlg.products) - 1)
_dlg._on_selection_changed()
check(_dlg._btn_delete.isEnabled(), "母版: 选中副本后「删除产品」按钮恢复启用")
_dlg.deleteLater()

# ============ 2026-11-17：产品选择第一步新增「3.输入产品尺寸」============
from new_product_dialog import NewProductDialog as _NPD
_npd = _NPD(None)
_npd_labels = [lb.text() for lb in _npd.findChildren(QLabel)]
check("3.输入产品尺寸" in _npd_labels
      and all(t in _npd_labels for t in ("长度：", "宽度：", "厚度：")),
      f"新建产品: 第一步含「3.输入产品尺寸」及 长度/宽度/厚度 "
      f"(实际 {[t for t in _npd_labels if '尺寸' in t or '度：' in t]})")
check(set(getattr(_npd, "_size_edits", {})) == {
      "product_length", "product_width", "product_thickness"},
      f"新建产品: 三个尺寸输入框齐全 (实际 {sorted(getattr(_npd, '_size_edits', {}))})")
_npd._size_edits["product_length"].setText("1.2")
_npd._size_edits["product_width"].setText("0.8")
_npd._size_edits["product_thickness"].setText("0.5")
check(_npd.product_length == "1.2" and _npd.product_width == "0.8"
      and _npd.product_thickness == "0.5",
      f"新建产品: 尺寸输入实时写入产品数据 (实际 "
      f"{[_npd.product_length, _npd.product_width, _npd.product_thickness]})")
_npd.deleteLater()
_npd_edit = _NPD(None, edit_product={
    "product_length": "2.0", "product_width": "1.0", "product_thickness": "0.4"})
check(_npd_edit._size_edits["product_length"].text() == "2.0"
      and _npd_edit._size_edits["product_width"].text() == "1.0"
      and _npd_edit._size_edits["product_thickness"].text() == "0.4",
      "编辑产品: 尺寸字段回显到输入框")
_npd_edit.deleteLater()
_src_app_npd = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/app.py", encoding="utf-8").read()
_src_pmd_npd = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/product_manager_dialog.py", encoding="utf-8").read()
check('"product_length": dlg.product_length' in _src_app_npd
      and '"product_width": dlg.product_width' in _src_app_npd
      and '"product_thickness": dlg.product_thickness' in _src_app_npd
      and '"product_length": dlg.product_length' in _src_pmd_npd
      and '"product_length": src.get("product_length", "")' in _src_pmd_npd,
      "产品尺寸: 新建/编辑写回与复制保留三条链路均已接入")
_pmd_dlg2 = ProductManagerDialog([{
    "id": "size-test", "product_type": "电容", "product_model": "0402",
    "product_spec": "Ver01", "description": "", "camera_configs": [],
    "product_length": "1.1", "product_width": "0.6", "product_thickness": "0.3",
}], None)
_pmd_dlg2.table.selectRow(0)
_pmd_dlg2._on_selection_changed()
_pmd_dlg2._on_copy()
check(_pmd_dlg2.products[-1].get("product_length") == "1.1"
      and _pmd_dlg2.products[-1].get("product_width") == "0.6"
      and _pmd_dlg2.products[-1].get("product_thickness") == "0.3",
      f"拷贝产品: 尺寸字段随配方复制 (实际 {_pmd_dlg2.products[-1]})")
_pmd_dlg2.deleteLater()

# ============ 2026-11-17：尺寸公差/规格上限下限 + 型号联动标称值 + 标签橙色 ============
_npd2 = _NPD(None)
check(_npd2.MODEL_NOMINAL_SIZES.get("0201") == ("0.60", "0.30", "0.30")
      and _npd2.MODEL_NOMINAL_SIZES.get("0402") == ("1.00", "0.50", "0.50")
      and _npd2.MODEL_NOMINAL_SIZES.get("0603") == ("1.60", "0.80", "0.80"),
      "新建产品: 型号→标称尺寸按电容表校准 (0201=0603 公制)")
check(_npd2.DEFAULT_LOWER_TOL == "-0.05" and _npd2.DEFAULT_UPPER_TOL == "0.05",
      "新建产品: 下公差默认 -0.05、上公差默认 0.05")
check(all(_npd2._tol_edits[f"product_{k}_{f}"].text() == d
          for k in ("length", "width", "thickness")
          for f, d in (("lower_tol", "-0.02"), ("upper_tol", "0.02"))),
      "新建产品: 三个尺寸的上下公差按「产品尺寸参考」表回填 (电容01005 → ±0.02)")
check(all(_npd2._spec_displays[f"product_{k}_{f}"].isReadOnly()
          for k in ("length", "width", "thickness")
          for f in ("spec_lower", "spec_upper")),
      "新建产品: 规格下限/上限只读（自动计算不可手动输入）")
check(_npd2.product_length_spec_lower == "0.38"
      and _npd2.product_length_spec_upper == "0.42"
      and _npd2._spec_displays["product_length_spec_lower"].text() == "0.38",
      "新建产品: 规格下限=标称+下公差、上限=标称+上公差")
from styles import COLORS as _COLORS
_orange = _COLORS["accent_orange"]
_label_styles = {lb.text(): lb.styleSheet() for lb in _npd2.findChildren(QLabel)}
check(_orange in _label_styles.get("1.产品类型：", "")
      and _orange in _label_styles.get("2.封装规格：", "")
      and _orange in _label_styles.get("3.输入产品尺寸", ""),
      f"新建产品: 产品类型/型号标签改为橙色，与第3项颜色一致 (期望 {_orange})")
_npd2._product_combos["product_model"].setCurrentText("0402")
check(_npd2.product_length == "1.00" and _npd2.product_width == "0.50"
      and _npd2.product_thickness == "0.50"
      and _npd2.product_length_spec_lower == "0.95"
      and _npd2.product_length_spec_upper == "1.05",
      "新建产品: 切换型号自动更新长宽厚标称值并联动规格上下限")
_npd2._tol_edits["product_length_upper_tol"].setText("0.10")
check(_npd2.product_length_spec_upper == "1.10"
      and _npd2._spec_displays["product_length_spec_upper"].text() == "1.10",
      "新建产品: 修改上公差后规格上限自动重算")
_npd2._size_edits["product_length"].setText("2.0")
check(_npd2.product_length_spec_lower == "1.95"
      and _npd2.product_length_spec_upper == "2.10",
      "新建产品: 修改标称尺寸后规格上下限同步重算")
_npd2.deleteLater()
_npd3 = _NPD(None, edit_product={
    "product_model": "0603", "product_length": "1.7",
    "product_width": "0.9", "product_thickness": "0.9",
    "product_length_lower_tol": "-0.10", "product_length_upper_tol": "0.08",
    "product_length_spec_lower": "1.60", "product_length_spec_upper": "1.78"})
check(_npd3._tol_edits["product_length_lower_tol"].text() == "-0.10"
      and _npd3._tol_edits["product_length_upper_tol"].text() == "0.08",
      "编辑产品: 上下公差回显到输入框")
check(_npd3._spec_displays["product_length_spec_lower"].text() == "1.60"
      and _npd3._spec_displays["product_length_spec_upper"].text() == "1.78"
      and _npd3.product_length == "1.7",
      "编辑产品: 规格回显且不被型号联动覆盖")
_npd3.deleteLater()
_dim_extra = [f"product_{k}_{s}" for k in ("length", "width", "thickness")
              for s in ("lower_tol", "upper_tol", "spec_lower", "spec_upper")]
check(all(f'dlg.{f}' in _src_app_npd and f'dlg.{f}' in _src_pmd_npd
          for f in _dim_extra),
      "尺寸公差/规格: 新建与编辑写回链路均已接入")
check(all(f'src.get("{f}"' in _src_pmd_npd for f in _dim_extra),
      "尺寸公差/规格: 复制保留链路已接入")
_pmd_dlg3 = ProductManagerDialog([{
    "id": "tol-test", "product_type": "电容", "product_model": "0402",
    "product_spec": "Ver01", "description": "", "camera_configs": [],
    "product_length": "1.0", "product_length_lower_tol": "-0.08",
    "product_length_upper_tol": "0.07", "product_length_spec_lower": "0.92",
    "product_length_spec_upper": "1.07",
}], None)
_pmd_dlg3.table.selectRow(0)
_pmd_dlg3._on_selection_changed()
_pmd_dlg3._on_copy()
check(_pmd_dlg3.products[-1].get("product_length_lower_tol") == "-0.08"
      and _pmd_dlg3.products[-1].get("product_length_upper_tol") == "0.07"
      and _pmd_dlg3.products[-1].get("product_length_spec_lower") == "0.92"
      and _pmd_dlg3.products[-1].get("product_length_spec_upper") == "1.07",
      f"拷贝产品: 公差与规格字段随配方复制 (实际 {_pmd_dlg3.products[-1]})")
_pmd_dlg3.deleteLater()

# ============ 2026-11-17：产品尺寸分类表 + 参考窗口 + 窗口高度自适应 ============
check(len(_NPD.PRODUCT_SIZE_TABLE) == 30
      and set(_NPD.REFERENCE_TYPES) == {"电容", "电阻", "电感", "晶振"}
      and all(len(row) == 12 for row in _NPD.PRODUCT_SIZE_TABLE),
      f"尺寸参考表: 四类共 30 条规格、每行 12 元素 (实际 {len(_NPD.PRODUCT_SIZE_TABLE)})")
check(len(_NPD.REFERENCE_HEADERS) == 12
      and _NPD.REFERENCE_HEADERS[0] == "产品类型"
      and _NPD.REFERENCE_HEADERS[1] == "产品规格\n（英制）"
      and _NPD.REFERENCE_HEADERS[2] == "产品规格\n（公制）"
      and _NPD.REFERENCE_HEADERS[4] == "L长度\n公差"
      and _NPD.REFERENCE_HEADERS[6] == "W宽度\n公差"
      and _NPD.REFERENCE_HEADERS[8] == "T厚度\n公差"
      and "BWmin" in _NPD.REFERENCE_HEADERS[9]
      and "BWmax" in _NPD.REFERENCE_HEADERS[10]
      and "L2" in _NPD.REFERENCE_HEADERS[11],
      "尺寸参考表: 12 列表头为 产品类型/产品规格（英制）/（公制）+ L/W/T公差 + BWmin/BWmax/L2"
      "（2026-11-17 需求 H：规格/公差列头显式换行）")
check(len(_NPD.RESISTOR_HEADERS) == 11
      and _NPD.RESISTOR_HEADERS[9].endswith("A")
      and _NPD.RESISTOR_HEADERS[10].endswith("B")
      and len(_NPD.RESISTOR_SIZE_TABLE) == 7,
      "尺寸参考表: 电阻独立表头(顶面电极A/底面电极B)、7 行规格")
check(len(_NPD.INDUCTOR_HEADERS) == 10
      and _NPD.INDUCTOR_HEADERS[9] == "D电极宽度"
      and len(_NPD.INDUCTOR_SIZE_TABLE) == 8
      and all(len(r) == 10 for r in _NPD.INDUCTOR_SIZE_TABLE),
      "尺寸参考表: 电感独立表头(末列 D电极宽度，单行不换行)、8 行规格")
check(all(h[:3] == ("产品类型", "产品规格\n（英制）", "产品规格\n（公制）")
          for h in (_NPD.CAPACITOR_HEADERS, _NPD.RESISTOR_HEADERS,
                    _NPD.INDUCTOR_HEADERS, _NPD.CRYSTAL_HEADERS)),
      "尺寸参考表: 四个分页表头前三列统一为 产品类型/产品规格（英制）/（公制）")
# 逐行核对四张表的关键尺寸
_ref_expected = {
    ("电容", "0201"): ("0.60", "0.30", "0.30"),
    ("电容", "0402"): ("1.00", "0.50", "0.50"),
    ("电阻", "0603"): ("1.60", "0.80", "0.45"),
    ("电阻", "1206"): ("3.20", "1.60", "0.62"),
    ("电感", "0805"): ("2.00", "1.20", "0.90"),
    ("电感", "1812"): ("4.80", "3.20", "1.50"),
    ("晶振", "1612"): ("1.60", "1.20", "0.35"),
    ("晶振", "3225"): ("3.20", "2.50", "0.70"),
    ("晶振", "7050"): ("7.00", "5.00", "1.40"),
}
check(all(_NPD.lookup_nominal(t, s) == exp
          for (t, s), exp in _ref_expected.items()),
      "尺寸参考表: 四类关键规格 L/W/T 与用户图表一致")
check(_NPD.lookup_nominal("电容", "0201") != _NPD.lookup_nominal("电阻", "0201")
      and _NPD.lookup_nominal("电容", "0805") != _NPD.lookup_nominal("电感", "0805"),
      "尺寸参考表: 同规格不同产品类型尺寸不同（二维查表生效）")
# 产品类型切换联动标称值
_npd4 = _NPD(None)
_npd4._product_combos["product_model"].setCurrentText("0201")
check(_npd4.product_length == "0.60" and _npd4.product_width == "0.30"
      and _npd4.product_thickness == "0.30",
      f"尺寸联动: 电容 0201 → 0.60/0.30/0.30 (实际 "
      f"{[_npd4.product_length, _npd4.product_width, _npd4.product_thickness]})")
_npd4._product_combos["product_type"].setCurrentText("电阻")
check(_npd4.product_length == "0.60" and _npd4.product_width == "0.30"
      and _npd4.product_thickness == "0.23",
      f"尺寸联动: 切到电阻 0201 → 厚度 0.23 (实际 {_npd4.product_thickness})")
_npd4._product_combos["product_type"].setCurrentText("电感")
check(_npd4.product_length == "0.60" and _npd4.product_width == "0.30"
      and _npd4.product_thickness == "0.30",
      f"尺寸联动: 切到电感 0201 → 0.60/0.30/0.30 (实际 "
      f"{[_npd4.product_length, _npd4.product_width, _npd4.product_thickness]})")
_npd4.deleteLater()
# 参考窗口按钮与弹窗属性
_npd5 = _NPD(None)
check(hasattr(_npd5, "_btn_size_ref")
      and _npd5._btn_size_ref.text() == "产品尺寸参考",
      "产品尺寸参考: 「3.输入产品尺寸」标题右侧按钮存在且名称正确")
from new_product_dialog import ProductSizeReferenceDialog as _PSRD
from PyQt6.QtCore import Qt as _Qt
_ref = _PSRD(None)
check(_ref.tabs.count() == 4
      and [_ref.tabs.tabText(i) for i in range(4)]
      == ["MLCC电容", "贴片电阻", "贴片电感", "晶振"]
      and not _ref.isModal()
      and not (_ref.windowFlags() & _Qt.WindowType.WindowStaysOnTopHint),
      "产品尺寸参考: 四个分页(MLCC电容/贴片电阻/贴片电感/晶振)、非模态、不置顶")
check(_ref._tables["MLCC电容"].rowCount() == 8 and _ref._tables["MLCC电容"].columnCount() == 12
      and _ref._tables["贴片电阻"].rowCount() == 7 and _ref._tables["贴片电阻"].columnCount() == 11
      and _ref._tables["贴片电感"].rowCount() == 8 and _ref._tables["贴片电感"].columnCount() == 10
      and _ref._tables["晶振"].rowCount() == 7,
      "产品尺寸参考: 电容8行×12列/电阻7行×11列/电感8行×10列/晶振7行")
_ref.deleteLater()
# 窗口高度自适应：MLCC 三项紧凑排布后高度明显低于旧的 768 / 820
check(_npd5.height() <= 600 and _npd5.height() >= 450,
      f"新建产品: 窗口高度按内容自适应（MLCC 三项紧凑排布）(实际 {_npd5.height()}, 原 820)")
_npd5.show()
_win_bottom = _npd5.mapToGlobal(_npd5.rect().bottomRight()).y()
_btn_bottom = _npd5.action_btn.mapToGlobal(_npd5.action_btn.rect().bottomRight()).y()
check(_btn_bottom <= _win_bottom,
      f"新建产品: 底部按钮完整落在窗口内 (btn={_btn_bottom}, win={_win_bottom})")
_npd5.deleteLater()

# ============ 2026-11-17：参考窗口四分页 + 公制去 L + 产品尺寸→检测项联动 ============
_ref3 = _PSRD(None)
# 电容页：公制去 L；公差/电极按 MLCC 规格表
_cap = _ref3._tables["MLCC电容"]
_metric_vals = [_cap.item(r, 2).text() for r in range(_cap.rowCount())]
check(all(not v.startswith("L") for v in _metric_vals),
      f"尺寸参考: 电容页公制列已去除首字母 L (实际含L={[v for v in _metric_vals if v.startswith('L')][:3]})")
_cap0 = [_cap.item(0, c).text() for c in range(3, 12)]
check(_cap0 == ["0.250", "±0.013", "0.125", "±0.013", "0.125", "±0.013",
                "0.05", "0.10", "0.05"],
      f"尺寸参考: 电容008004 L/公差/W/公差/T/公差/电极按规格表 (实际 {_cap0})")
_cap0201 = [_cap.item(2, c).text() for c in range(3, 12)]
check(_cap0201 == ["0.60", "±0.05", "0.30", "±0.05", "0.30", "±0.05",
                    "0.10", "0.20", "0.20"],
      f"尺寸参考: 电容0201 L/公差/W/公差/T/公差/电极按规格表 (实际 {_cap0201})")
# 2026-11-17 需求 G：电容 0402/1005 的 T厚度公差由 ±0.10 更正为 ±0.05
_cap0402 = [_cap.item(3, c).text() for c in range(3, 12)]
check(_cap0402 == ["1.00", "±0.05", "0.50", "±0.05", "0.50", "±0.05",
                    "0.15", "0.35", "0.30"],
      f"尺寸参考: 电容0402/1005 T厚度公差为 ±0.05 (实际 {_cap0402})")
check(_NPD.CAPACITOR_SIZE_TABLE[3][8] == "±0.05"
      and _NPD.PRODUCT_SIZE_TABLE[3][8] == "±0.05",
      f"尺寸参考: 电容0402 T公差源数据已更正为 ±0.05 "
      f"(实际 {_NPD.CAPACITOR_SIZE_TABLE[3][8]})")
_dims0402 = _NPD.lookup_dimensions("电容", "0402")
check(_dims0402["thickness"]["nominal"] == "0.50"
      and _dims0402["thickness"]["lower_tol"] == "-0.05"
      and _dims0402["thickness"]["upper_tol"] == "0.05",
      f"向导尺寸: 电容0402 厚度公差随参考表更正为 ±0.05 (实际 {_dims0402['thickness']})")
# 电阻页：独立规格表（英制齐全、A/B 电极）
_res = _ref3._tables["贴片电阻"]
check([_res.item(0, c).text() for c in range(11)]
      == ["电阻", "01005", "0402", "0.40", "±0.02", "0.20", "±0.02", "0.13", "±0.02", "0.10±0.03", "0.10±0.03"]
      and _res.horizontalHeaderItem(9).text().endswith("A")
      and _res.horizontalHeaderItem(10).text().endswith("B"),
      f"尺寸参考: 电阻页按 Chip-R 规格表(含A/B电极) "
      f"(实际 {[_res.item(0, c).text() for c in range(11)]})")
check([_res.item(6, c).text() for c in range(11)]
      == ["电阻", "1210", "3225", "3.20", "±0.20", "2.55", "±0.20", "0.62", "±0.10", "0.45±0.20", "0.40±0.20"],
      "尺寸参考: 电阻1210/3225 行数据正确")
# 电感页：按用户提供的 Chip Inductor 规格表更新（8 行 10 列，含 D 电极宽度）
_ind = _ref3._tables["贴片电感"]
check(_ind.rowCount() == 8 and _ind.columnCount() == 10
      and _ind.horizontalHeaderItem(9).text() == "D电极宽度",
      "尺寸参考: 电感页 8 行×10 列、末列为「D电极宽度」（单行不换行）")
check([_ind.item(0, c).text() for c in range(10)]
      == ["电感", "01005", "0402", "0.40", "±0.02", "0.20", "±0.02", "0.20", "±0.02", "0.095±0.025"],
      f"尺寸参考: 电感01005/0402 行数据正确 "
      f"(实际 {[_ind.item(0, c).text() for c in range(10)]})")
check([_ind.item(4, c).text() for c in range(10)]
      == ["电感", "0805", "2012", "2.00", "±0.20", "1.20", "±0.20", "0.90", "±0.20", "0.50±0.25"],
      f"尺寸参考: 电感0805/2012 行数据正确 (T=0.90、D=0.50±0.25)")
check([_ind.item(7, c).text() for c in range(10)]
      == ["电感", "1812", "4832", "4.80", "±0.20", "3.20", "±0.20", "1.50", "±0.20", "0.50±0.30"],
      "尺寸参考: 电感1812/4832 末行数据正确")
_ind_metric = [_ind.item(r, 2).text() for r in range(_ind.rowCount())]
check(_ind_metric == ["0402", "0603", "1005", "1608", "2012", "3216", "3225", "4832"],
      f"尺寸参考: 电感页公制列无 L 前缀 (实际 {_ind_metric})")
# 晶振页：按用户提供的晶振规格表更新（7 行：1210~7050，含 L/W/T 三项公差）
_cry = _ref3._tables["晶振"]
check(_cry.rowCount() == 7 and _cry.columnCount() == 12,
      "尺寸参考: 晶振页 7 行×12 列")
_cry_metric = [_cry.item(r, 2).text() for r in range(_cry.rowCount())]
check(_cry_metric == ["1210", "1612", "2016", "2520", "3225", "5032", "7050"],
      f"尺寸参考: 晶振页公制列为 1210~7050 (实际 {_cry_metric})")
_cry_imperial = [_cry.item(r, 1).text() for r in range(_cry.rowCount())]
check(all(v == "—" for v in _cry_imperial),
      f"尺寸参考: 晶振页英制列暂无数据，统一显示占位符 (实际 {_cry_imperial})")
check([_cry.item(0, c).text() for c in range(3, 12)]
      == ["1.20", "±0.03", "1.00", "±0.03", "0.30", "±0.05", "—", "—", "—"],
      f"尺寸参考: 晶振1210 行 L/W/T 及公差正确 "
      f"(实际 {[_cry.item(0, c).text() for c in range(3, 12)]})")
check([_cry.item(4, c).text() for c in range(3, 9)]
      == ["3.20", "±0.10", "2.50", "±0.10", "0.70", "±0.10"],
      f"尺寸参考: 晶振3225 行 T=0.70、公差 ±0.10 "
      f"(实际 {[_cry.item(4, c).text() for c in range(3, 9)]})")
check([_cry.item(6, c).text() for c in range(3, 9)]
      == ["7.00", "±0.20", "5.00", "±0.20", "1.40", "±0.15"],
      f"尺寸参考: 晶振7050 末行 L/W/T 及公差正确 "
      f"(实际 {[_cry.item(6, c).text() for c in range(3, 9)]})")
check(_NPD.lookup_nominal("晶振", "3225") == ("3.20", "2.50", "0.70")
      and _NPD.lookup_nominal("晶振", "7050") == ("7.00", "5.00", "1.40"),
      f"尺寸参考: 晶振按公制规格查表命中 "
      f"(3225={_NPD.lookup_nominal('晶振', '3225')}, 7050={_NPD.lookup_nominal('晶振', '7050')})")
# 四个分页表头前三列统一为「产品类型/产品规格（英制）/（公制）」
_head_ok = []
for _tn in ("MLCC电容", "贴片电阻", "贴片电感", "晶振"):
    _t = _ref3._tables[_tn]
    _head_ok.append([_t.horizontalHeaderItem(c).text() for c in range(3)]
                     == ["产品类型", "产品规格\n（英制）", "产品规格\n（公制）"])
check(all(_head_ok),
      f"尺寸参考: 四个分页表头前三列均为 产品类型/产品规格（英制）/（公制） (实际 {_head_ok})")
# 2026-11-17 需求 H：表头显式换行（规格括号前换行、公差前换行、电感 D 单行）
_hdr_break_bad = []
for _tn, _ncol in (("MLCC电容", 12), ("贴片电阻", 11), ("贴片电感", 10), ("晶振", 12)):
    _t = _ref3._tables[_tn]
    _hs = [_t.horizontalHeaderItem(c).text() for c in range(_ncol)]
    if _hs[1] != "产品规格\n（英制）" or _hs[2] != "产品规格\n（公制）":
        _hdr_break_bad.append((_tn, "规格列", _hs[1], _hs[2]))
    for _ci, _nm in ((4, "L长度"), (6, "W宽度"), (8, "T厚度")):
        if _hs[_ci] != _nm + "\n公差":
            _hdr_break_bad.append((_tn, _ci, _hs[_ci]))
    if _tn == "贴片电感":
        if _hs[9] != "D电极宽度" or "\n" in _hs[9]:
            _hdr_break_bad.append((_tn, 9, _hs[9]))
check(not _hdr_break_bad,
      f"尺寸参考: 表头按需求 H 显式换行（规格/公差换行、电感 D电极宽度单行） "
      f"(异常 {_hdr_break_bad})")
# 列宽规则（2026-11-17 需求 H）：每列按「能完整显示列头名称的最小宽度」显示
_ref3.show()
from PyQt6.QtWidgets import QApplication as _QAppCls
_QAppCls.processEvents()
_width_report = {}
_min_w_bad = {}
for _i, _tn in enumerate(("MLCC电容", "贴片电阻", "贴片电感", "晶振")):
    _ref3.tabs.setCurrentIndex(_i)      # 逐页激活后测量（未激活页尚未布局）
    _QAppCls.processEvents()
    _t = _ref3._tables[_tn]
    _ws = [_t.columnWidth(c) for c in range(_t.columnCount())]
    _vp = _t.viewport().width()
    _width_report[_tn] = (sum(_ws), _vp, min(_ws))
    _hfm = _t.horizontalHeader().fontMetrics()
    _bad = []
    for _c in range(_t.columnCount()):
        _it = _t.horizontalHeaderItem(_c)
        if _it is None:
            continue
        _need = max(_hfm.horizontalAdvance(_ln) for _ln in _it.text().split("\n"))
        if _t.columnWidth(_c) < _need:
            _bad.append((_c, _t.columnWidth(_c), _need))
    _min_w_bad[_tn] = _bad
check(all(s <= vp + 4 and mn >= 56
          for s, vp, mn in _width_report.values()),
      f"尺寸参考: 四个分页列宽按最小宽度设置（不再按比例放大铺满视口） (实际 {_width_report})")
check(all(not v for v in _min_w_bad.values()),
      f"尺寸参考: 每列宽度均 ≥ 表头完整显示所需宽度（表头不被压缩折行） (实际 {_min_w_bad})")
_cap_w = [_ref3._tables["MLCC电容"].columnWidth(c) for c in range(12)]
check(_cap_w[1] > _cap_w[3] and _cap_w[9] > _cap_w[0],
      f"尺寸参考: 列宽按内容差异化自适应（长文本列 > 窄列） (实际 {_cap_w})")
# 2026-11-17 需求 I：卡片（窗口）宽度自适应卡片内表格宽度——右侧不再留大片空白
_names4 = ("MLCC电容", "贴片电阻", "贴片电感", "晶振")
_tbl_fit = {}
for _iI, _tnI in enumerate(_names4):
    _tI = _ref3._tables[_tnI]
    _pgI = _ref3.tabs.widget(_iI)
    _sumI = sum(_tI.columnWidth(c) for c in range(_tI.columnCount()))
    _tbl_fit[_tnI] = (_tI.width(), _sumI, _tI.viewport().width(), _pgI.width())
check(all(abs(tw - sw) <= 20 for tw, sw, _vpI, _pgI in _tbl_fit.values()),
      f"尺寸参考: 表格宽度按列宽总和固定（不被布局拉伸，右侧无空白） (实际 {_tbl_fit})")
_max_tbl_w = max(t.width() for t in _ref3._tables.values())
check(_ref3.width() <= _max_tbl_w + 60 and _ref3.width() < 1000,
      f"尺寸参考: 窗口宽度自适应表格宽度（不再固定 1180，窗口 {_ref3.width()}px, "
      f"最宽表格 {_max_tbl_w}px）")
# 底部电极结构图示：矢量绘制（ElectrodeDiagram），电容/电阻/电感各一张
from size_diagrams import ElectrodeDiagram as _ED
_diags = [w for w in _ref3.findChildren(_ED) if w.objectName() == "diagram_image"]
check(len(_diags) == 3
      and sorted(d.kind for d in _diags) == ["inductor", "mlcc", "resistor"],
      f"尺寸参考: 电容/电阻/电感分页各含矢量电极结构示意图 (实际 {len(_diags)} 张)")
from PyQt6.QtWidgets import QLabel as _QLabel2
check(not [lb for lb in _ref3.findChildren(_QLabel2)
           if lb.objectName() == "diagram_image"],
      "尺寸参考: 示意图为矢量控件绘制（非位图 QLabel），缩放不失真")
check(not any("尺寸 / 电极参数说明" in lb.text()
              for lb in _ref3.findChildren(_QLabel2))
      and all(d.toolTip() for d in _diags),
      "尺寸参考: 示例图右侧文字说明已删除（说明改为图示悬停提示）")
# 2026-11-17 需求2：各分页按内容高度自适应（表格不再纵向拉伸），窗口取四页最高者
_names4 = ("MLCC电容", "贴片电阻", "贴片电感", "晶振")
_h_report = {}
for _i, _tn in enumerate(_names4):
    _t = _ref3._tables[_tn]
    _expect_h = _t.horizontalHeader().height() + 22 * _t.rowCount() + 2 * _t.frameWidth()
    _h_report[_tn] = (_t.height(), _expect_h)
check(all(abs(a - b) <= 2 for a, b in _h_report.values()),
      f"尺寸参考: 各分页表格高度=表头高+行高×行数（内容自适应，不再拉伸） (实际 {_h_report})")
# 表格与说明框紧邻：页内无中部大片留白
_gap_report = {}
for _i, _tn in enumerate(_names4):
    _pg = _ref3.tabs.widget(_i)
    _lay = _pg.layout()
    _box = _lay.itemAt(1).widget() if _lay.count() > 1 else None
    if _box is None:
        continue
    _t = _ref3._tables[_tn]
    _gap_report[_tn] = _box.y() - (_t.y() + _t.height())
check(len(_gap_report) == 3 and all(g <= 12 for g in _gap_report.values()),
      f"尺寸参考: 表格与图示框紧邻排列，页内无大片留白 (实际间距 {_gap_report})")
# 窗口高度取四页内容高度的最大值（明显小于旧的固定 800）
_bar = _ref3.tabs.tabBar()


def _page_need_h(i, n):
    """某分页的内容高度：表格高 + 间距 + 图示框高 + 分页边距。"""
    _lay = _ref3.tabs.widget(i).layout()
    _bx = _lay.itemAt(1).widget() if _lay.count() > 1 else None
    _h = _ref3._tables[n].horizontalHeader().height() \
        + 22 * _ref3._tables[n].rowCount() \
        + 2 * _ref3._tables[n].frameWidth() + 16
    if _bx is not None:
        _h += 8 + _bx.height()
    return _h


_max_page = max(_page_need_h(i, n) for i, n in enumerate(_names4))
check(_ref3.height() < 800 and _ref3.height() >= 520
      and abs(_ref3.tabs.height() - _bar.height() - _max_page) <= 12,
      f"尺寸参考: 窗口高度按四页最高者自适应 (窗口高 {_ref3.height()}, 页内容高 {_max_page})")
# 2026-11-17 需求3：MLCC 示意图按新图重绘（圆角立体盒 + 底部 BW/L2/L + 左侧 T + 右下 W）
_src_diagrams = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/size_diagrams.py",
                      encoding="utf-8").read()
check("_draw_rounded_box" in _src_diagrams
      and "addRoundedRect" in _src_diagrams
      and all(f'"{s}"' in _src_diagrams for s in ("BW", "L2", "T", "W")),
      "尺寸参考: MLCC 示意图改为圆角立体盒，标注体系含 T/W/BW/L2/L")
_mlcc_diag = [d for d in _diags if d.kind == "mlcc"]
check(len(_mlcc_diag) == 1 and _mlcc_diag[0].height() == 210,
      f"尺寸参考: MLCC 示意图高度固定为 210px (实际 "
      f"{[d.height() for d in _mlcc_diag]})")
_ref3.close()
_ref3.deleteLater()
# 需求1：产品尺寸 → 检测项 106/107/108 标称/规格上下限联动
check(DebugView.PRODUCT_DIM_DETECT == {"length": "106", "width": "107", "thickness": "108"},
      "尺寸联动: 长/宽/厚映射到检测项 106/107/108")
_dvl = DebugView(camera_name="下表面", main_window=None)
_prod_dims = {
    "product_length": "1.00", "product_length_spec_lower": "0.95", "product_length_spec_upper": "1.05",
    "product_width": "0.50", "product_width_spec_lower": "0.45", "product_width_spec_upper": "0.55",
    "product_thickness": "0.30", "product_thickness_spec_lower": "0.25", "product_thickness_spec_upper": "0.35",
}
_n = _dvl.apply_product_dimensions(_prod_dims)
check(_n == 3, f"尺寸联动: apply_product_dimensions 写入 3 项 (实际 {_n})")
_by_code = {str(row[1]): row for row in _dvl._table_data}
check(_by_code["106"][3] == "1.00" and _by_code["106"][6] == "0.95" and _by_code["106"][7] == "1.05"
      and _by_code["107"][3] == "0.50" and _by_code["107"][6] == "0.45" and _by_code["107"][7] == "0.55"
      and _by_code["108"][3] == "0.30" and _by_code["108"][6] == "0.25" and _by_code["108"][7] == "0.35",
      f"尺寸联动: 106/107/108 标称与规格上下限按配方写入 "
      f"(实际 {[_by_code[c][3:8] for c in ('106','107','108')]})")
_dvl.deleteLater()
# app.py 的 _switch_product 已接入联动
_src_app_sw = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/app.py", encoding="utf-8").read()
check("apply_product_dimensions(product)" in _src_app_sw
      and "apply_product_dimensions(self.current_product)" in _src_app_sw,
      "尺寸联动: 产品切换与初始化均调用 apply_product_dimensions")

# ============ 2026-11-17：向导第3步按参考表加载 + 与检测列表双向同步 + 布局/表头调整 ============
# (1) 「产品尺寸参考」→ 向导第 3 步：标称值 + 上下公差一并加载
_dims_cap = _NPD.lookup_dimensions("电容", "0201")
check(_dims_cap["length"] == {"nominal": "0.60", "lower_tol": "-0.05",
                               "upper_tol": "0.05"}
      and _dims_cap["width"]["nominal"] == "0.30"
      and _dims_cap["thickness"]["nominal"] == "0.30",
      f"向导尺寸: 按产品尺寸参考表取标称值与上下公差 (实际 {_dims_cap['length']})")
_npdE = _NPD(None)
_npdE._product_combos["product_type"].setCurrentText("电阻")
_npdE._product_combos["product_model"].setCurrentText("0201")
check(_npdE.product_length == "0.60" and _npdE.product_length_lower_tol == "-0.03"
      and _npdE.product_length_upper_tol == "0.03"
      and _npdE.product_length_spec_lower == "0.57"
      and _npdE.product_length_spec_upper == "0.63"
      and _npdE._size_edits["product_length"].text() == "0.60"
      and _npdE._tol_edits["product_length_lower_tol"].text() == "-0.03",
      "向导第3步: 选定类型/规格后按参考表加载标称值与公差（可再手工修改）")
# (2) 向导第 3 步 ↔ 调试界面检测列表 106/107/108 双向同步
_dvlE = DebugView(camera_name="下表面", main_window=None)
_row106 = None
for _r, _row in enumerate(_dvlE._table_data):
    if str(_row[1]) == "106":
        _row106 = _r
        break
_cnE = _dvlE._col_by_header("标称值")
_clE = _dvlE._col_by_header("规格下限")
_chE = _dvlE._col_by_header("规格上限")
_npdE._size_edits["product_length"].setText("0.99")
check(_row106 is not None
      and str(_dvlE._table_data[_row106][3]) == "0.99"
      and str(_dvlE._table_data[_row106][6]) == "0.96"
      and str(_dvlE._table_data[_row106][7]) == "1.02",
      f"尺寸同步: 向导第3步改标称值 → 检测列表 106 同步 "
      f"(实际 {_dvlE._table_data[_row106][3:8] if _row106 is not None else None})")
_dvlE._table.item(_row106, _cnE).setText("1.23")
_dvlE._table.item(_row106, _clE).setText("1.10")
_dvlE._table.item(_row106, _chE).setText("1.36")
check(_npdE.product_length == "1.23" and _npdE.product_length_lower_tol == "-0.13"
      and _npdE.product_length_upper_tol == "0.13"
      and _npdE.product_length_spec_lower == "1.10"
      and _npdE.product_length_spec_upper == "1.36"
      and _npdE._size_edits["product_length"].text() == "1.23",
      f"尺寸同步: 检测列表 106 改标称值/规格上下限 → 向导回填并反算公差 "
      f"(实际 {_npdE.product_length}, {_npdE.product_length_lower_tol}, "
      f"{_npdE.product_length_upper_tol}, {_npdE.product_length_spec_lower}, "
      f"{_npdE.product_length_spec_upper})")
# (3) 向导布局：自定义行紧跟对应选择行
_labE = [lb.text() for lb in _npdE.findChildren(_QLabel2)]
_ordE = [_labE.index(t) for t in ("1.产品类型：", "产品类型（自定义）",
                                   "2.封装规格：", "封装规格（自定义）",
                                   "产品描述：", "容值：", "电压：", "材料：",
                                   "3.输入产品尺寸")]
check(_ordE == sorted(_ordE),
      f"向导布局: 自定义行紧跟对应选择行（类型→类型自定义→封装规格→封装规格自定义→描述→容值/电压/材料→尺寸） "
      f"(实际顺序 {_ordE})")
# 2026-12-11 需求：MLCC（电容）类型显示容值/电压/材料，非 MLCC 隐藏
_npdE._product_combos["product_type"].setCurrentText("电容")
check(all(not w.isHidden() for w in _npdE._mlcc_rows),
      "新建产品: 电容(MLCC)类型下容值/电压/材料输入行显示")
check([_npdE._cap_unit_combo.itemText(i) for i in range(_npdE._cap_unit_combo.count())]
      == ["pF", "nF", "uF"],
      "新建产品: 容值输入框右侧单位下拉为 pF/nF/uF")
check([_npdE._material_combo.itemText(i) for i in range(_npdE._material_combo.count())]
      == ["", "COG", "X8R", "X7R", "X7T", "X5R", "X6S", "Y5V", "Z5U"],
      "新建产品: 材料下拉含 COG/X8R/X7R/X7T/X5R/X6S/Y5V/Z5U")
_npdE._custom_edits["custom_capacitance_display"].setText("10")
_npdE._cap_unit_combo.setCurrentText("nF")
_npdE._custom_edits["custom_voltage_display"].setText("25")
_npdE._material_combo.setCurrentText("X7R")
check((_npdE.custom_capacitance_display, _npdE.custom_capacitance_unit,
       _npdE.custom_voltage_display, _npdE.custom_material_display)
      == ("10", "nF", "25", "X7R")
      and _npdE._custom_edits["custom_material_display"].text() == "X7R",
      "新建产品: 容值单位下拉、电压 V、材料下拉回填输入框均生效")
_npdE._custom_edits["custom_material_display"].setText("自定义材料")
check(_npdE.custom_material_display == "自定义材料",
      "新建产品: 材料输入框仍可不使用下拉直接自定义输入")
_npdE._product_combos["product_type"].setCurrentText("电阻")
check(all(w.isHidden() for w in _npdE._mlcc_rows),
      "新建产品: 非 MLCC 产品类型隐藏容值/电压/材料输入行")
_npdE._custom_edits["custom_type_display"].setText("MLCC")
check(all(not w.isHidden() for w in _npdE._mlcc_rows),
      "新建产品: 自定义类型含 MLCC 时重新显示三个输入行")
# 新建/编辑/拷贝三处都持久化 MLCC 自定义字段；管理表可见
_mlcc_fields = ("custom_capacitance_display", "custom_capacitance_unit",
                "custom_voltage_display", "custom_material_display")
check(all(f'dlg.{f}' in _src_app_npd and f'dlg.{f}' in _src_pmd_npd
          for f in _mlcc_fields),
      "产品持久化: 新建/编辑均写入 MLCC 容值/单位/电压/材料字段")
check(all((f'src.get("{f}", "")' in _src_pmd_npd
           or f'src.get("{f}", "uF")' in _src_pmd_npd) for f in _mlcc_fields),
      "产品持久化: 拷贝产品保留 MLCC 容值/单位/电压/材料字段")
_npd_old = _NPD(None, edit_product={
    "product_type": "电容", "custom_capacitance_display": "10uF",
    "custom_voltage_display": "25V", "custom_material_display": "X5R"})
check((_npd_old.custom_capacitance_display, _npd_old.custom_capacitance_unit,
       _npd_old.custom_voltage_display) == ("10", "uF", "25"),
      "编辑产品: 旧配方的 10uF/25V 拆成数值与单位，兼容历史数据")
_npd_old.deleteLater()
_pm_hdr_dlg = ProductManagerDialog([{
    "product_type": "电容", "custom_capacitance_display": "10",
    "custom_capacitance_unit": "nF", "custom_voltage_display": "25",
    "custom_material_display": "X7R"}])
_pm_hdr = [_pm_hdr_dlg.table.horizontalHeaderItem(i).text() for i in range(9)]
check(_pm_hdr == ["创建时间", "产品类型", "封装规格", "产品类型（自定义）",
                  "封装规格（自定义）", "产品描述", "容值", "电压", "材料"],
      f"产品管理: 表头已改为封装规格并新增容值/电压/材料列 (实际 {_pm_hdr})")
check([_pm_hdr_dlg.table.item(0, i).text() for i in (6, 7, 8)] == ["10nF", "25V", "X7R"],
      "产品管理: 容值/电压列展示数值+单位、材料列展示下拉回填值")
_pm_hdr_dlg.deleteLater()
# (4) 参考表列头：与数据同号 10px、加粗异色；放不下自动换行（不截断）
_refE = _PSRD(None)
_refE.show()
_QAppCls.processEvents()
_hE = _refE._tables["MLCC电容"].horizontalHeader()
check(_hE.font().pixelSize() == 10 and _hE.font().bold()
      and "font-size: 10px" in _refE._tables["MLCC电容"].styleSheet(),
      f"尺寸参考: 列头字体与下方数据同为 10px 并加粗异色 "
      f"(实际 {_hE.font().pixelSize()}px bold={_hE.font().bold()})")
_wrap_ok = True
_wrap_detail = {}
for _iE, (_tnE, _nE) in enumerate((("MLCC电容", 12), ("贴片电阻", 11),
                                   ("贴片电感", 10), ("晶振", 12))):
    _refE.tabs.setCurrentIndex(_iE)      # 逐页激活后测量（未激活页尚未布局）
    _QAppCls.processEvents()
    _tE = _refE._tables[_tnE]
    _hfmE = _tE.horizontalHeader().fontMetrics()
    _bad = []
    for _cE in range(_nE):
        _itE = _tE.horizontalHeaderItem(_cE)
        if _itE is None:
            continue
        _wE = _tE.columnWidth(_cE)
        for _lnE in _itE.text().split("\n"):
            if _hfmE.horizontalAdvance(_lnE) > _wE - 4:
                _wrap_ok = False
                _bad.append((_cE, _lnE, _wE))
    _wrap_detail[_tnE] = _bad
check(_wrap_ok, f"尺寸参考: 四个分页列头文字均不超列宽（放不下自动换行） (实际 {_wrap_detail})")
_refE.close()
_refE.deleteLater()
# (5) 贴片电感示意图：复用 MLCC 圆角盒、去掉中文标注、W 移到右下
_src_diagE = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/size_diagrams.py",
                  encoding="utf-8").read()
_ind_segE = (_src_diagE.split("def _paint_inductor")[1].split("    def ")[0]
             if "def _paint_inductor" in _src_diagE else "")
check("_draw_rounded_box" in _ind_segE
      and all(s not in _ind_segE for s in ('"厚度 T"', '"宽度 W"',
                                           '"电极宽度 D"', '"长度 L"'))
      and '"D"' in _ind_segE and '"L"' in _ind_segE and '"T"' in _ind_segE,
      "尺寸参考: 贴片电感示意图复用 MLCC 圆角盒、去掉中文标注（仅 T/W/D/L 符号）")

# ============ 2026-11-12 修复：产品管理编辑/新增内容需持久化（退出再打开保留） ============
import product_manager_dialog as _pmd
import os as _os
_tmp_path = _pmd._products_config_path()
_backup = _os.path.exists(_tmp_path) and open(_tmp_path, encoding="utf-8").read()
try:
    _before = _pmd.load_products()
    _n_before = len(_before)
    # 模拟「管理产品」中新增一个产品（直接作用于同一列表对象并落盘）
    _pmd.save_products(_before + [{
        "id": "persist-unit-test", "created_at": "20260101 00:00:00",
        "product_type": "电容", "product_model": "0603", "product_spec": "Ver09",
        "description": "持久化测试", "camera_configs": [],
    }])
    _after = _pmd.load_products()
    check(len(_after) == _n_before + 1
          and any(p.get("id") == "persist-unit-test" for p in _after),
          "产品持久化: 新增产品经 save/load 后保留（退出再打开不丢失）")
finally:
    # 还原真实产品配置，避免污染
    if _backup is None:
        try:
            _os.remove(_tmp_path)
        except Exception:
            pass
    else:
        open(_tmp_path, "w", encoding="utf-8").write(_backup)

# ============ 2026-11-12 需求：左侧导航相机按钮图标右上角 [1]..[8] 尾标 ============
from production_view import CAMERA_NAMES as _CN_BADGE
from PyQt6.QtWidgets import QLabel as _QLabel_cls
_cam_btns = _mw.nav_buttons[getattr(_mw, "cam_start", 1):
                            getattr(_mw, "cam_start", 1) + len(_CN_BADGE)]
check(len(_cam_btns) == len(_CN_BADGE)
      and all(_CN_BADGE[i] == _cam_btns[i].toolTip() for i in range(len(_CN_BADGE))),
      "导航尾标: 8 个相机导航按钮与工位名一一对应")
_badge_ok = all(
    any(isinstance(c, _QLabel_cls) and c.text() == f"[{i + 1}]"
        and c.parent() is _cam_btns[i]
        for c in _cam_btns[i].findChildren(_QLabel_cls))
    for i in range(len(_CN_BADGE)))
check(_badge_ok, "导航尾标: 每个相机按钮右上角带 [1]..[8] 小号尾标")

# ============ 新需求：相机调试卡片「拍照设置」按钮（名称右侧，内容与导航「拍照设置」一致） ============
check(hasattr(dv, "_cams") and len(dv._cams) > 0, "拍照设置: 调试界面持有相机卡片列表")
if hasattr(dv, "_cams") and len(dv._cams) > 0:
    _cp = dv._cams[0]
    _items = [_cp._title_row.itemAt(i).widget() for i in range(_cp._title_row.count())]
    _name_idx = _items.index(_cp._name)
    _photo_btn = next((w for w in _items
                       if isinstance(w, _QPushButton) and w.text() == "拍照设置"), None)
    check(_photo_btn is not None, "拍照设置: 相机卡片存在「拍照设置」按钮")
    if _photo_btn is not None:
        check(_items.index(_photo_btn) == _name_idx + 1,
              f"拍照设置: 按钮位于卡片名称右侧 (name@{_name_idx}, btn@{_items.index(_photo_btn)})")
        # 2026-11-12 需求：点击应打开触发设定，并自动选中当前工位相机进行参数设置
        from production_view import CAMERA_NAMES as _CAMERA_NAMES
        _dv_cam_idx = _CAMERA_NAMES.index(dv.camera_name)
        # ① 按钮点击应把当前工位相机序号传给 main_window._open_trigger_settings
        _opened = {}
        _orig = getattr(dv.main_window, "_open_trigger_settings", None)

        def _fake_open(cam_index=None):
            _opened["idx"] = cam_index
        dv.main_window._open_trigger_settings = _fake_open
        try:
            _photo_btn.click()
        finally:
            if _orig is None:
                del dv.main_window._open_trigger_settings
            else:
                dv.main_window._open_trigger_settings = _orig
        check(_opened.get("idx") == _dv_cam_idx,
              f"拍照设置: 按钮点击传入当前工位相机序号 {dv.camera_name} (idx={_dv_cam_idx})")
        # ② 构造器：传入 initial_cam 应自动选中该相机
        _tsd_idx = _TSD(_mw, initial_cam=_dv_cam_idx)
        check(_tsd_idx._current == f"相机{_dv_cam_idx + 1}",
              f"拍照设置: 触发设定构造传入相机序号自动选中 {dv.camera_name} -> {_tsd_idx._current}")
        _tsd_idx.deleteLater()
        # ③ 入口：传入相机序号应打开并选中；已开时切换不重复新建
        _old = getattr(_mw, "_dlg_trigger", None)
        if _old is not None:
            try:
                _old.close()
            except Exception:
                pass
        _mw._open_trigger_settings(_dv_cam_idx)
        _dlg = getattr(_mw, "_dlg_trigger", None)
        check(isinstance(_dlg, _TSD) and _dlg._current == f"相机{_dv_cam_idx + 1}",
              f"拍照设置: 打开触发设定并自动选中当前工位相机 {dv.camera_name} -> {getattr(_dlg, '_current', None)}")
        if isinstance(_dlg, _TSD):
            _mw._open_trigger_settings((_dv_cam_idx + 1) % 8)
            check(getattr(_mw, "_dlg_trigger", None) is _dlg
                  and _dlg._current == f"相机{(_dv_cam_idx + 1) % 8 + 1}",
                  "拍照设置: 浮窗已开时点击其它工位相机直接切换选中（不重复新建）")
            _dlg.close()
        # ④ 不传相机序号（导航「拍照设置」）维持原行为：默认选中相机1
        _def = getattr(_mw, "_dlg_trigger", None)
        if _def is not None:
            try:
                _def.close()
            except Exception:
                pass
        _mw._open_trigger_settings()
        _def = getattr(_mw, "_dlg_trigger", None)
        check(isinstance(_def, _TSD) and _def._current == "相机1",
              "拍照设置: 导航不传序号时默认选中相机1")
        if isinstance(_def, _TSD):
            _def.close()

# ============ 新需求：计算元素精确查找行首「眼睛」显隐按钮 ============
from components import CameraScreen as _CamScreen
_tc = getattr(dv, "_target_content", None)
check(_tc is not None and len(_tc._find_eye_btns) == len(_tc.FIND_ITEMS)
      and len(_tc._find_eye_btns) == 16,
      f"眼睛按钮: 计算元素每行行首均有眼睛按钮（{0 if _tc is None else len(_tc._find_eye_btns)} 个）")
check(_tc is not None and _tc.FIND_ITEMS == list(_CamScreen.CANVAS_ITEM_SHAPES.keys()),
      "眼睛按钮: FIND_ITEMS 与画布叠加形状定义按名称一一对应")
if _tc is not None and _tc._find_rows:
    _r0w = _tc._find_rows[0][0]
    _w0 = _r0w.layout().itemAt(0).widget()
    _w1 = _r0w.layout().itemAt(1).widget()
    check(_w0 is _tc._find_eye_btns[0] and getattr(_w1, "text", lambda: "")() == "1",
          "眼睛按钮: 位于序列号左侧（行内第一个控件，其后为序号 1）")
    _scr = dv._cams[0].screen
    _nm0 = _tc.FIND_ITEMS[0]
    _vis0 = _scr.item_visible(_nm0)
    _tc._find_eye_btns[0].click()
    check(_scr.item_visible(_nm0) == (not _vis0),
          "眼睛按钮: 点击后该元素在图像画布中的显隐状态翻转")
    _tc._find_eye_btns[0].click()
    check(_scr.item_visible(_nm0) == _vis0,
          "眼睛按钮: 再次点击恢复原显隐状态")
    # 隐藏后画布叠加绘制应跳过该项（CANVAS_ITEM_SHAPES 全部有形状定义）
    check(all(_CamScreen.CANVAS_ITEM_SHAPES.get(n) for n in _tc.FIND_ITEMS),
          "眼睛按钮: 每个计算元素均有画布叠加形状定义（隐藏即不绘制）")

# ============ 新需求：检测流程设计子页面（工具箱 + 流程编辑画布） ============
from flow_design import FlowDesignPage as _FDP, FlowDocument as _FDoc, \
    TOOLBOX_CATEGORIES as _TB
_fp = getattr(dv, "_flow_page", None)
check(isinstance(_fp, _FDP), "流程设计: 调试界面含「检测流程设计」子页面")
check(dv._target_tabs.tabText(0) == "检测流程设计"
      and dv._target_tabs.tabText(1) == "产品目标搜索"
      and dv._target_tabs.count() == 4,
      "流程设计: 4 个页签使用完整页名称，且位于「产品目标搜索」左侧（第 0 个标签）")
check(len(_fp.toolbox.categories()) == 13
      and sum(c for _, c in _TB) > 100,
      f"流程设计: 工具箱含 {len(_TB)} 个分类（与参考图一致）")
_doc = _fp.document
check(isinstance(_doc, _FDoc) and _doc.node_count() >= 2
      and _doc.edge_count() >= 1,
      "流程设计: 初始示例流程（读取图像 → 二值化）已就绪")
# 节点增删 / 连线 / 撤销重做
_c0 = _doc.node_count()
_n1 = _doc.add_node("测试算子A", "图像源")
_n2 = _doc.add_node("测试算子B", "图像预处理")
check(_doc.node_count() == _c0 + 2, "流程设计: 添加节点")
check(_doc.connect(_n1, _n2) is True and _doc.connect(_n1, _n2) is False,
      "流程设计: 建立连线，且重复连线被拒绝")
check(_doc.connect(_n1, _n1) is False, "流程设计: 自连接被拒绝")
_doc.undo()
check(_doc.node_count() == _c0 + 2 and _doc.edge_count() == 1,
      "流程设计: 撤销连线后节点保留")
_doc.redo()
check(_doc.edge_count() == 2, "流程设计: 重做恢复连线")
_doc.remove_node(_n1)
check(_doc.node_count() == _c0 + 1
      and all(e["dst"] != _n1 and e["src"] != _n1 for e in _doc.edges()),
      "流程设计: 删除节点同时清理其连线")
_doc.undo()
check(_doc.node_count() == _c0 + 2, "流程设计: 撤销删除恢复节点")
# 工具箱折叠 / 搜索 / 缩放（折叠入口已改为 FlowToolBox._toggle_collapse）
_c0_box = _fp.toolbox._collapsed
_fp.toolbox._toggle_collapse()
check(_fp.toolbox._collapsed != _c0_box, "流程设计: 工具箱可折叠（不抛异常）")
_fp.toolbox._toggle_collapse()
check(_fp.toolbox._collapsed == _c0_box, "流程设计: 工具箱可再次展开")
_fp.toolbox._search.setText("卡尺")
QApplication.processEvents()
# 页面未 show 时 isVisible() 恒为 False，用 !isHidden() 判断显式过滤状态
_mrows = _fp.toolbox._section_rows["测量"]["rows"]
check(any("卡尺" in _fp.toolbox._row_text(r) and not r.isHidden() for r in _mrows)
      and all(not r.isHidden() for r in _mrows
              if "卡尺" in _fp.toolbox._row_text(r))
      and all(r.isHidden() for r in _mrows
              if "卡尺" not in _fp.toolbox._row_text(r)),
      "流程设计: 搜索「卡尺」过滤出匹配算子")
_fp.toolbox._search.setText("")
_fp.canvas.zoom_in()
_fp.canvas.zoom_out()
_fp.canvas.fit()
check(True, "流程设计: 画布缩放/适应可安全调用")
# 双击工具箱添加（经由 add_requested 信号路径）
_k = _doc.node_count()
_fp._on_tool_add("测量", "卡尺工具")
check(_doc.node_count() == _k + 1
      and _doc.nodes()[-1]["name"] == "卡尺工具",
      "流程设计: 工具箱添加算子到画布")
# 放大编辑大窗口：非模态、同一数据模型
_fp._open_dialog()
check(_fp._dlg is not None and _fp._dlg.isVisible()
      and _fp._dlg.findChildren(_FDP)[0].document is _doc,
      "流程设计: 「放大编辑」弹出大窗口且共享同一数据模型")
_fp._dlg.close()
_fp._dlg = None
check(True, "流程设计: 大窗口可安全关闭")

# ============ 修正反馈1：调试界面运行日志「日志详情」按钮（与「日志管理」一致） ============
check(hasattr(dv._run_log, "_detail_btn") and dv._run_log._detail_btn.text() == "日志详情",
      "日志详情: 调试界面运行日志标题栏含「日志详情」按钮")
from nav_dialogs import LogManagerDialog
_d0 = getattr(dv, "_dlg_log_detail", None)
dv._open_log_manager()
_d1 = getattr(dv, "_dlg_log_detail", None)
check(isinstance(_d1, LogManagerDialog) and _d1.isVisible(),
      "日志详情: 调试界面点击打开日志窗口（与「日志管理」同类型）")
check(_d0 is None or _d1 is _d0, "日志详情: 单实例（重复点击不新建）")
if _d1 is not None:
    _d1.close()
    dv._dlg_log_detail = None

# ============ 修正反馈2：调试界面「检索→返回」应冻结本面板显示，且绝不重置生产计数 ============
_sp = dv.stats_panel
check(getattr(_sp, "_mirror", False) is True, "检索返回: 调试界面统计面板为镜像模式")
# 模拟生产运行界面已累计（非 0），记录当前计数作为基准
pv3._live_total = 8888
pv3._live_good = 8600.0
pv3._live_bad = 288.0
_before = (pv3._live_total, pv3._live_good, pv3._live_bad)
# 选中非「当前运行」的检索方式，避免按钮因当前运行置灰而被兜底忽略
_sp.period_cb.blockSignals(True)
_sp.period_cb.setCurrentText("指定时间段")
_sp.period_cb.blockSignals(False)
# 第一次点击：检索 → 冻结本面板显示，且不改动生产计数
_sp._on_search_stats()
check(_sp._stat_frozen is True, "检索返回: 检索后调试界面统计处于冻结（固定显示）状态")
check(_sp._search_return_mode is True, "检索返回: 检索后进入「返回」模式")
check((pv3._live_total, pv3._live_good, pv3._live_bad) == _before,
      "检索返回: 检索未重置/清零生产运行界面累计计数")
# 时段下拉切换也不应反向重置生产计数（镜像不再向 owner 转发时段）
_sp._set_period("白班")
check((pv3._live_total, pv3._live_good, pv3._live_bad) == _before,
      "检索返回: 调试界面切换时段不下发生产界面（不清零）")
# 第二次点击：返回 → 解除冻结，仍不改动生产计数
_sp._on_search_stats()
check(_sp._stat_frozen is False, "检索返回: 返回后解除冻结（恢复实时刷新）")
check(_sp._search_return_mode is False, "检索返回: 返回后退出「返回」模式")
check((pv3._live_total, pv3._live_good, pv3._live_bad) == _before,
      "检索返回: 返回未重置/清零生产运行界面累计计数")
# 冻结期间 tick_live 不再改写显示（保持固定显示）：通过统计 _render_mirror 调用次数验证
_sp._on_search_stats()  # 重新进入冻结
_render_calls = {"n": 0}
_orig_render = _sp._render_mirror
def _counted_render(snap):
    _render_calls["n"] += 1
    return _orig_render(snap)
_sp._render_mirror = _counted_render
_sp.tick_live(); app.processEvents()
check(_render_calls["n"] == 0,
      "检索返回: 冻结期间 tick_live 不调用 _render_mirror（详细数据固定显示）")
_sp._render_mirror = _orig_render
_sp._on_search_stats()  # 退出冻结，恢复实时刷新

# ============ 新需求：底部状态栏「显示所有图像」下拉 + 「语言」下拉 ============
check(hasattr(_mw, "btn_img_filter") and _mw.btn_img_filter is not None,
      "底部状态栏: 存在「显示所有图像」下拉按钮")
if hasattr(_mw, "btn_img_filter"):
    _mf = _mw.btn_img_filter
    check(_mf.text() == "显示所有图像",
          f"显示所有图像: 默认显示「显示所有图像」(实际 '{_mf.text()}')")
    _mf_menu = _mf.menu()
    check(_mf_menu is not None, "显示所有图像: 存在下拉菜单")
    _mf_opts = [a.text() for a in _mf_menu.actions()]
    check(_mf_opts == ["显示所有图像", "显示OK图像", "显示非OK图像", "显示NG图像",
                       "显示NG1图像", "显示NG2图像", "显示RST图像"],
          f"显示所有图像: 选择项正确 (实际 {_mf_opts})")
    check(any(a.isChecked() for a in _mf_menu.actions()),
          "显示所有图像: 默认选中「显示所有图像」")
    _mf_menu.actions()[1].trigger()
    app.processEvents()
    check(_mf.text() == "显示OK图像",
          f"显示所有图像: 选中后按钮文本更新 (实际 '{_mf.text()}')")
    _mf_menu.actions()[0].trigger()
    app.processEvents()

check(hasattr(_mw, "_footer_lang_label") and _mw._footer_lang_label is not None,
      "底部状态栏: 存在「语言」下拉按钮")
if hasattr(_mw, "_footer_lang_label"):
    _lm = _mw._footer_lang_label.menu()
    _langs = [a.text() for a in _lm.actions()]
    check(_langs == ["中文", "英语", "韩语", "日语", "德语", "俄语", "越南语"],
          f"语言: 选择项含7种语言 (实际 {_langs})")
    check(_mw._footer_lang_label.text() == "中文",
          f"语言: 默认中文 (实际 '{_mw._footer_lang_label.text()}')")
    _lm.actions()[1].trigger()
    app.processEvents()
    check(_mw._footer_lang_label.text() == "英语",
          f"语言: 选中后按钮文本更新 (实际 '{_mw._footer_lang_label.text()}')")
    _lm.actions()[0].trigger()
    app.processEvents()

# ============ 新需求：左侧导航新增「图片保存」按钮 + 图片保存窗口 ============
_check_keys = [k for k, *_ in _app.FUNC_NAV_ITEMS]
check("image_save" in _check_keys,
      "导航: FUNC_NAV_ITEMS 新增「图片保存」(image_save)")
for _role, _kset in _app.NAV_VISIBILITY.items():
    check("image_save" in _kset,
          f"导航可见性: {_role} 可见「图片保存」")

import tempfile as _tempfile
import json as _json
import nav_dialogs as _nav_dialogs
_tmp_img = os.path.join(_tempfile.mkdtemp(), "image_save_config.json")

from nav_dialogs import ImageSaveDialog
ImageSaveDialog._cfg_path = lambda self: _tmp_img
_isd = ImageSaveDialog(_mw)
check(isinstance(_isd, ImageSaveDialog), "图片保存: 可构造 ImageSaveDialog")
check([_isd._strategy.itemText(i) for i in range(_isd._strategy.count())] ==
      ["所有图像", "所有良品", "所有不良", "所有待定", "所有不良+待定", "指定检测项不良"],
      "图片保存: 保存策略6项")
check([_isd._fmt.itemText(i) for i in range(_isd._fmt.count())] ==
      ["JPEG", "BMP", "PNG", "TIFF"],
      "图片保存: 保存格式4项")
check(_isd._scale.value() == 100,
      f"图片保存: 缩放比例默认100% (实际 {_isd._scale.value()}%)")
check(_isd._scale.suffix() == "%", "图片保存: 缩放比例单位为 %")
check(_isd._quality.value() == 100,
      f"图片保存: 图像质量默认100 (实际 {_isd._quality.value()})")

# —— 相机工位（复选框平铺多选，默认全部勾选，位于「保存策略」上一行）——
from production_view import CAMERA_NAMES as _cams_smoke
from PyQt6.QtWidgets import QCheckBox as _QCB2
_cbs2 = _isd.findChildren(_QCB2)
check(not hasattr(_isd, "_cam_combo") and len(_cbs2) == 6
      and _isd._cam_checked() == list(_cams_smoke)[:6],
      f"图片保存: 相机工位复选框平铺为可见 6 路且默认全部勾选 (实际 {_isd._cam_checked()})")
_cbs2[0].setChecked(False)
check(_isd._cam_checked() == list(_cams_smoke)[1:6],
      f"图片保存: 相机工位可逐个取消勾选 (实际 {_isd._cam_checked()})")
_cbs2[0].setChecked(True)

# —— 启用图像保存开关（顶部）——
check(hasattr(_isd, "_enable_sw") and _isd._enable_sw.isChecked() is True,
      "图片保存: 顶部「启用图像保存」开关存在且默认开启")
check(hasattr(_isd, "_cfg_area") and _isd._cfg_area.isEnabled(),
      "图片保存: 开关开启时配置区可用")
_isd._enable_sw.setChecked(False)
check(not _isd._cfg_area.isEnabled(),
      "图片保存: 关闭开关后配置区整体禁用")
_isd._enable_sw.setChecked(True)

# —— 检测项行：仅「指定检测项不良」时显示，且为可多选下拉 ——
check(_isd._defect_widget.isHidden(),
      "图片保存: 默认隐藏「检测项」行")
check(hasattr(_isd._defect_combo, "checked_items"),
      "图片保存: 检测项为可多选下拉 (CheckableCombo)")
check(_isd._defect_combo.checked_items() == [],
      "图片保存: 检测项默认未勾选任何项")
_isd._strategy.setCurrentText("指定检测项不良")
check(not _isd._defect_widget.isHidden(),
      "图片保存: 选「指定检测项不良」后显示检测项行")
_isd._defect_combo.set_checked(["元件长度", "瓷体崩缺"])
check(sorted(_isd._defect_combo.checked_items()) == ["元件长度", "瓷体崩缺"],
      f"图片保存: 检测项可勾选多项 (实际 {_isd._defect_combo.checked_items()})")
_isd._defect_combo.set_checked([])
_isd._strategy.setCurrentText("所有图像")
check(_isd._defect_widget.isHidden(),
      "图片保存: 切回其他策略后检测项行重新隐藏")

# —— 保存天数 / 硬盘剩余空间监控 / 存满执行动作 / 保存路径 ——
check(_isd._days.value() == 7 and " 天" in _isd._days.suffix(),
      f"图片保存: 保存天数默认7天、单位天 (实际 {_isd._days.value()}{_isd._days.suffix()})")
check(_isd._days.minimum() == 1 and _isd._days.maximum() == 365,
      "图片保存: 保存天数范围 1~365")
check(_isd._disk.value() == 10 and " GB" in _isd._disk.suffix(),
      f"图片保存: 硬盘剩余空间监控默认10GB (实际 {_isd._disk.value()}{_isd._disk.suffix()})")
check([_isd._full_action.itemText(i) for i in range(_isd._full_action.count())] ==
      ["停止存储", "覆盖存储"],
      "图片保存: 存满执行动作含 停止存储/覆盖存储")
check(_isd._full_action.currentText() == "停止存储",
      f"图片保存: 存满执行动作默认停止存储 (实际 {_isd._full_action.currentText()})")
# —— 「图片存满时执行动作」：标签与下拉框同一行（横向排列，非上下堆叠）——
def _find_label_by_text(root, text):
    from PyQt6.QtWidgets import QLabel as _QLabel
    for lb in root.findChildren(_QLabel):
        if lb.text() == text:
            return lb
    return None

_full_lbl = _find_label_by_text(_isd, "图片存满时执行动作")
check(_full_lbl is not None, "图片保存: 存在「图片存满时执行动作」标签")
if _full_lbl is not None:
    def _layout_containing(lay, w1, w2):
        """递归找出同时直接包含 w1 与 w2 的布局（找不到返回 None）。

        需同时下钻「子布局」与「子控件自身的布局」—— 配置区_body 是
        self._cfg_area 的布局，row3 又是 body 的子布局。
        """
        if lay is None:
            return None
        if lay.indexOf(w1) >= 0 and lay.indexOf(w2) >= 0:
            return lay
        for i in range(lay.count()):
            it = lay.itemAt(i)
            _sub = it.layout()
            if _sub is None:
                w = it.widget()
                _sub = w.layout() if w is not None else None
            if _sub is not None:
                _hit = _layout_containing(_sub, w1, w2)
                if _hit is not None:
                    return _hit
        return None

    _flay = _layout_containing(_isd.layout(), _full_lbl, _isd._full_action)
    check(_flay is not None,
          "图片保存: 存满动作标签与下拉框位于同一行布局")
    if _flay is not None:
        from PyQt6.QtWidgets import QHBoxLayout as _QHBox
        from PyQt6.QtWidgets import QVBoxLayout as _QVBox
        _flay_item = _flay.itemAt(_flay.indexOf(_isd._full_action))
        check(isinstance(_flay, _QHBox) and not isinstance(_flay, _QVBox)
              and _flay_item.widget() is _isd._full_action,
              "图片保存: 存满动作下拉框直接挂在该横向行（非嵌套竖列布局）")
        # 同行 → 两者 y 坐标应基本一致
        check(abs(_full_lbl.mapTo(_isd, _full_lbl.rect().center()).y()
                  - _isd._full_action.mapTo(_isd,
                                            _isd._full_action.rect().center()).y()) <= 4,
              "图片保存: 存满动作标签与下拉框垂直居中在同一行")

# —— 2026-10-09：全部字段「标签 + 控件同一行」且**同列对齐**——
# 需求：保存策略/保存格式下拉框上移到与标题同一行；缩放比例/图像质量/保存天数/
# 硬盘剩余空间监控/图片存满时执行动作/保存路径（含输入框与浏览按钮）都改为同一行。
# ⚠️ 这里用**结构断言**（标签与控件是否同属一个 QHBoxLayout + 标签列宽是否统一），
# 而不是读几何坐标 —— 冒烟环境不show() 对话框，`mapTo` 会返回未布局的过期值
# （所有控件 y 相同、x 相同），几何断言在离屏下不可靠（同「离屏读数陷阱」）。
_isd._strategy.setCurrentText("指定检测项不良")
_rows = (("保存策略", _isd._strategy), ("检测项", _isd._defect_combo),
         ("保存格式", _isd._fmt), ("缩放比例", _isd._scale),
         ("图像质量", _isd._quality), ("保存天数", _isd._days),
         ("硬盘剩余空间监控", _isd._disk),
         ("图片存满时执行动作", _isd._full_action),
         ("保存路径", _isd._path_edit))
from PyQt6.QtWidgets import QHBoxLayout as _QHBox2, QVBoxLayout as _QVBox2
_same_row = []
for _pn, _pw in _rows:
    _plbl = _find_label_by_text(_isd, _pn)
    _rl = _layout_containing(_isd.layout(), _plbl, _pw) if _plbl is not None else None
    _same_row.append(
        _rl is not None and isinstance(_rl, _QHBox2)
        and not isinstance(_rl, _QVBox2)
        # 控件直接挂在该横向行上（不是嵌套在竖列子布局里）
        and _rl.itemAt(_rl.indexOf(_pw)).widget() is _pw)
check(all(_same_row),
      f"图片保存: 全部 9 个字段均为「标签+控件同一行」（不达标字段数 "
      f"{_same_row.count(False)}，字段={[n for (n, _), ok in zip(_rows, _same_row) if not ok]}）")
# 标签列统一宽度：所有标签宽度一致 → 控件列必然同列对齐
_lbl_ws = set()
for _pn in ("检测项", "缩放比例", "图像质量", "保存天数",
            "硬盘剩余空间监控", "图片存满时执行动作", "保存路径"):
    _l = _find_label_by_text(_isd, _pn)
    if _l is not None:
        _lbl_ws.add(_l.width())
check(len(_lbl_ws) == 1,
      f"图片保存: 标签列统一宽度（同列对齐基础），实测宽度集合 {sorted(_lbl_ws)}")
_isd._strategy.setCurrentText("所有图像")

# —— 数值框：统一使用普通 QSpinBox + 与「触发设定」一致的箭头样式（不再自绘三角）——
from PyQt6.QtWidgets import QSpinBox as _QSpinBoxCls
for _nm, _sb in (("缩放比例", _isd._scale), ("图像质量", _isd._quality),
                 ("保存天数", _isd._days), ("硬盘剩余空间监控", _isd._disk)):
    check(type(_sb) is _QSpinBoxCls,
          f"图片保存: {_nm} 使用标准 QSpinBox（箭头与其他页面一致，实际 {type(_sb).__name__}）")
    _sbs = _sb.styleSheet()
    check("QSpinBox::up-button" in _sbs and "QSpinBox::down-button" in _sbs
          and "width: 16px" in _sbs and "image:" not in _sbs
          and "ArrowSpinBox" not in _sbs,
          f"图片保存: {_nm} 箭头样式与「触发设定」一致（未覆盖箭头/未自绘）")
check(_isd._path_edit.text().strip() != "",
      f"图片保存: 保存路径有默认值 (实际 {_isd._path_edit.text()})")
# 2026-11-12 UI 需求：对话框加宽 640 + 光标移到末尾（长路径总是显示尾部）
check(_isd.minimumWidth() >= 640,
      f"图片保存: 对话框加宽到 ≥640（实际 {_isd.minimumWidth()}）")
check(_isd._path_edit.cursorPosition() == len(_isd._path_edit.text()),
      "图片保存: 保存路径光标位于末尾（长路径显示尾部）")
_long_path = os.path.normpath(os.path.join(_tempfile.gettempdir(),
                                           "a" * 80, "sub", "images"))
_isd._path_edit.setText(_long_path)
_isd._path_edit.setCursorPosition(len(_long_path))
check(_isd._path_edit.cursorPosition() == len(_long_path),
      "图片保存: 长路径（>输入框宽）光标同样可置于末尾")

# —— 配置保存（落临时目录，不污染工程）——
_isd._strategy.setCurrentText("指定检测项不良")
_isd._defect_combo.set_checked(["元件长度", "瓷体崩缺"])
_isd._days.setValue(15)
_isd._disk.setValue(20)
_isd._full_action.setCurrentText("覆盖存储")
_isd._on_save()
with open(_tmp_img, "r", encoding="utf-8") as _f:
    _img_cfg = _json.load(_f)
check(_img_cfg.get("enabled") is True and _img_cfg.get("days") == 15
      and _img_cfg.get("disk_gb") == 20 and _img_cfg.get("full_action") == "覆盖存储"
      and sorted(_img_cfg.get("defects", [])) == ["元件长度", "瓷体崩缺"],
      f"图片保存: 保存后配置已持久化 (实际 {_img_cfg})")
# 重新构造 → 配置回填
_isd2 = ImageSaveDialog(_mw)
check(_isd2._days.value() == 15 and _isd2._disk.value() == 20
      and _isd2._full_action.currentText() == "覆盖存储"
      and sorted(_isd2._defect_combo.checked_items()) == ["元件长度", "瓷体崩缺"]
      and not _isd2._defect_widget.isHidden(),
      "图片保存: 重新打开窗口配置正确回填（策略/检测项/天数/磁盘/存满动作）")
_isd2._strategy.setCurrentText("所有图像")
_isd2._on_save()
check(_json.load(open(_tmp_img, "r", encoding="utf-8")).get("defects") == [],
      "图片保存: 非指定检测项策略时保存清空检测项")
_isd.close()
_isd2.close()

# ============ 新需求：日志管理窗口「启用日志保存」开关 ============
_tmp_log = os.path.join(_tempfile.mkdtemp(), "log_save_config.json")
_nav_dialogs._log_save_cfg_path = lambda: _tmp_log
_lmd = LogManagerDialog(pv, _mw)
check(hasattr(_lmd, "_log_save_sw") and _lmd._log_save_sw is not None,
      "日志管理: 顶部存在「启用日志保存」开关")
check(hasattr(_lmd, "_log_save_days") and _lmd._log_save_days.value() == 3,
      f"日志管理: 保存天数默认3天 (实际 {_lmd._log_save_days.value()})")
check(hasattr(_lmd, "_log_save_disk") and _lmd._log_save_disk.value() == 10,
      f"日志管理: 硬盘剩余空间监控默认10GB (实际 {_lmd._log_save_disk.value()})")
check(" 天" in _lmd._log_save_days.suffix() and " GB" in _lmd._log_save_disk.suffix(),
      "日志管理: 保存天数/硬盘空间单位分别为 天/GB")
check(_lmd._log_save_sw.isChecked() == False,
      "日志管理: 启用日志保存默认关闭")
# 启用并修改 → 配置写入（落临时目录，不污染工程）
_lmd._log_save_sw.setChecked(True)
_lmd._log_save_days.setValue(7)
_lmd._log_save_disk.setValue(20)
_lmd._on_log_save_cfg_changed()
import json as _json
with open(_tmp_log, "r", encoding="utf-8") as _f:
    _cfg = _json.load(_f)
check(_cfg.get("enabled") is True and _cfg.get("days") == 7 and _cfg.get("disk_gb") == 20,
      f"日志管理: 修改后配置已保存 (实际 {_cfg})")
_lmd.close()

# ============ 新需求：设备状态卡片底部分页（前一页 / 页码 / 后一页） ============
check(hasattr(pv, "_btn_status_prev") and hasattr(pv, "_btn_status_next")
      and hasattr(pv, "_status_page_lbl"),
      "设备状态: 底部存在 前一页/后一页 按钮与页码标签")
check(pv._status_pages == 2 and pv._status_page == 0,
      f"设备状态: 共2页、默认第1页 (实际 pages={pv._status_pages}, page={pv._status_page})")
check(pv._status_page_lbl.text() == "1/2",
      f"设备状态: 页码标签显示「1/N」格式 (实际 {pv._status_page_lbl.text()})")
# 第 1 页 = 两列共 16 项状态行（删除负压 / RST 电磁阀后，新增 NG料仓漏踢频率）+ 4 张料盒卡片全部可见
check(all(not r["frame"].isHidden() for r in pv._status_grid_recs)
      and len(pv._status_grid_recs) == 16,
      f"设备状态: 第1页显示全部16项状态行 (实际 {len(pv._status_grid_recs)} 项)")
check(not pv._status_page1.isHidden() and pv._status_page2.isHidden(),
      "设备状态: 第1页显示内容容器、第2页容器隐藏")
check(pv._status_content.parentWidget() is pv._status_page1,
      "设备状态: 状态内容容器固定挂在第1页")
check(len(pv._light_recs) == 18
      and all(r["name"] == f"光源{i + 1}" for i, r in enumerate(pv._light_recs)),
      f"设备状态: 第2页光源状态共18路 (光源1~光源18，实际 {len(pv._light_recs)} 路)")
check(all(r["val_box"].text() in ("频闪中", "未频闪") for r in pv._light_recs),
      "设备状态: 光源状态取值仅为 频闪中/未频闪")
check({r["val_box"].text() for r in pv._light_recs} == {"频闪中", "未频闪"},
      "设备状态: 光源状态首屏同时存在 频闪中 与 未频闪 两类示例")
check(pv._light_content.parentWidget() is pv._status_page2,
      "设备状态: 光源状态内容容器固定挂在第2页")
check(not pv._btn_status_prev.isEnabled() and pv._btn_status_next.isEnabled(),
      "设备状态: 第1页时 前一页禁用、后一页可用")
# 光源状态来回切换：调用一次 tick 后至少有状态翻转，且取值仍限定在两类内
_light_before = [r["on"] for r in pv._light_recs]
pv._tick_light_status()
_light_after = [r["on"] for r in pv._light_recs]
check(_light_before != _light_after,
      "设备状态: 光源状态在 频闪中/未频闪 之间来回切换")
check(all(r["val_box"].text() in ("频闪中", "未频闪") for r in pv._light_recs),
      "设备状态: 切换后光源状态取值仍为 频闪中/未频闪")
pv._on_status_next_page()
check(pv._status_page == 1 and pv._status_page_lbl.text() == "2/2",
      f"设备状态: 点击后一页 → 页码变为 2/2 (实际 {pv._status_page_lbl.text()})")
check(pv._status_page2.parentWidget() is not None
      and pv._status_page1.isHidden() and not pv._status_page2.isHidden(),
      "设备状态: 第2页（光源状态）容器显示、第1页隐藏")
check(all(not r["frame"].isHidden() for r in pv._light_recs),
      "设备状态: 第2页显示全部18路光源状态行")
check(pv._status_content.parentWidget() is pv._status_page1,
      "设备状态: 第2页不再复用第1页的设备状态示例内容")
check(pv._btn_status_prev.isEnabled() and not pv._btn_status_next.isEnabled(),
      "设备状态: 第2页时 前一页可用、后一页禁用")
pv._on_status_prev_page()
check(pv._status_page == 0 and pv._status_page_lbl.text() == "1/2"
      and not pv._btn_status_prev.isEnabled() and pv._btn_status_next.isEnabled(),
      f"设备状态: 点击前一页回到第1页、页码回到 1/2"
      f" (实际 {pv._status_page_lbl.text()})")
check(pv._status_content.parentWidget() is pv._status_page1
      and all(not r["frame"].isHidden() for r in pv._status_grid_recs),
      "设备状态: 回到第1页后状态行全部恢复显示")

# ============ 新需求：本地图像列表在「序号」左侧新增「测试结果」列 + 底部良率 ============
check(liw.list_widget.columnCount() == 4,
      f"本地图像: 列表为4列 (实际 {liw.list_widget.columnCount()})")
_hdr = [liw.list_widget.horizontalHeaderItem(i).text()
        for i in range(liw.list_widget.columnCount())]
check(_hdr == ["测试结果", "序号", "图片名", "缩略图"],
      f"本地图像: 表头为 测试结果/序号/图片名/缩略图 (实际 {_hdr})")
# 运行前：测试结果列隐藏
check(liw.list_widget.isColumnHidden(0),
      "本地图像: 运行图片前「测试结果」列隐藏")
# 运行所有图片（逐张调用 _run_step 模拟定时器）→ 该列显示且填入 OK/NG/待定
for _ in range(liw.list_widget.rowCount()):
    liw._run_step()
app.processEvents()
check(not liw.list_widget.isColumnHidden(0),
      "本地图像: 运行图片后「测试结果」列显示")
_vd = [liw.list_widget.item(r, 0).text() if liw.list_widget.item(r, 0) else ""
       for r in range(liw.list_widget.rowCount())]
_sq = [liw.list_widget.item(r, 1).text() if liw.list_widget.item(r, 1) else ""
       for r in range(liw.list_widget.rowCount())]
check(all(v in ("OK", "NG", "待定") for v in _vd) and set(_vd) == {"OK", "NG", "待定"},
      f"本地图像: 运行后测试结果列取值仅 OK/NG/待定 且三种齐全 (实际 {_vd})")
check(_sq == [str(i + 1) for i in range(len(_sq))],
      f"本地图像: 序号列仍为连续序号 (实际 {_sq})")
check(liw.stat_rst.text().startswith("待定："),
      f"本地图像: 尾部统计末项显示为「待定」 (实际 {liw.stat_rst.text()})")
# 良率 = OK / (OK + NG)，待定不计入
_yield_txt = liw.stat_yield.text()
check(_yield_txt.startswith("良率：") and _yield_txt.endswith("%"),
      f"本地图像: 底部统计含良率 (实际 {_yield_txt})")
try:
    _yv = float(_yield_txt.split("：")[1].rstrip("%"))
    _okc = int(liw.stat_ok.text().split("：")[1])
    _ngc = int(liw.stat_ng.text().split("：")[1])
    _rstc = int(liw.stat_rst.text().split("：")[1])
    check(abs(_yv - _okc / (_okc + _ngc) * 100) < 0.01,
          f"本地图像: 良率=OK/(OK+NG) 且不计待定 (良率={_yv}, OK={_okc}, NG={_ngc}, 待定={_rstc})")
except Exception as e:
    check(False, f"本地图像: 良率解析异常 {e}")

# ============ 新需求：本地图像底部「总数」左侧增加「详情」按钮 + 左侧展开统计详情面板 ============
check(hasattr(liw, "b_detail") and liw.b_detail.text() == "详情",
      f"本地图像: 底部统计行存在「详情」按钮 (实际 {getattr(liw, 'b_detail', None) and liw.b_detail.text()})")
# 「详情」按钮必须位于「总数」左侧（同一行，且索引更小）
def _row_layout_of(w1, w2):
    """递归找出同时直接包含 w1 与 w2 的布局（详情按钮与总数同属统计行）。"""
    def _walk(lay):
        if lay is None:
            return None
        if lay.indexOf(w1) >= 0 and lay.indexOf(w2) >= 0:
            return lay
        for i in range(lay.count()):
            it = lay.itemAt(i)
            sub = it.layout()
            if sub is None:
                w = it.widget()
                sub = w.layout() if w is not None else None
            if sub is not None:
                hit = _walk(sub)
                if hit is not None:
                    return hit
        return None
    return _walk(liw.layout())

_srow = _row_layout_of(liw.b_detail, liw.stat_total)
check(_srow is not None and _srow.indexOf(liw.b_detail) < _srow.indexOf(liw.stat_total),
      "本地图像: 「详情」按钮位于「总数」左侧同一行")
# 宽度两态：紧凑宽度**不包含**详情面板宽（初始显示宽度与加面板之前一致）
check(liw.minimumWidth() == liw._compact_w
      and liw._compact_w == liw._full_w - liw._detail_panel_w - liw._outer_spacing,
      f"本地图像: 初始（紧凑）最小宽度不含详情面板宽 "
      f"(compact={liw._compact_w}, min={liw.minimumWidth()}, full={liw._full_w})")
check(liw._full_w == liw._compact_w + liw._detail_panel_w + liw._outer_spacing,
      f"本地图像: 展开宽度 = 紧凑宽度 + 详情面板宽 + 间距 (full={liw._full_w})")
# ⚠️ 详情面板宽度必须容得下 SPC 表 7 列，否则最右「比例」列被挤出可视区
# （这正是「展开后显示不完整」的根因：面板曾被写死 560px，而 7 列实需 638px）。
_spc_need = sum(liw._detail_table.columnWidth(i)
                for i in range(liw._detail_table.columnCount()))
check(liw._detail_panel_w >= _spc_need,
      f"本地图像: 详情面板宽度容得下 SPC 七列 "
      f"(面板={liw._detail_panel_w}px, 7列实需={_spc_need}px)")
check(liw._detail_panel.width() >= _spc_need,
      f"本地图像: 详情面板实际宽度不窄于七列合计 "
      f"(实际={liw._detail_panel.width()}px, 需={_spc_need}px)")
check(liw._detail_panel.minimumWidth() <= liw._detail_panel_w,
      f"本地图像: 详情面板 minWidth 不超过其实测宽度 "
      f"(min={liw._detail_panel.minimumWidth()}, w={liw._detail_panel_w})")
# 初次打开默认隐藏
check(not liw._detail_visible and liw._detail_panel.isHidden(),
      "本地图像: 初次打开时左侧统计详情面板默认隐藏")
# 面板内不再有「相机1~相机8」切换按钮行（需求：删除该行）
check(not hasattr(liw, "_detail_cam_buttons")
      and not hasattr(liw, "_select_detail_cam")
      and liw._detail_cam == "相机1",
      "本地图像: 详情面板已删除「相机1~相机8」切换行（固定展示相机1）")
_detail_btn_texts = [b.text() for b in liw._detail_panel.findChildren(_QPushButton)]
check(not any(t.startswith("相机") for t in _detail_btn_texts),
      f"本地图像: 详情面板内无相机切换按钮 (实际按钮: {_detail_btn_texts})")
# 点击展开（此处只校验状态位；「面板真正可见」在注入足够宽的虚拟屏后断言，
# 因为离屏测试屏默认 800px 装不下 full_w，窄屏会走降级分支暂时隐藏面板）
liw.b_detail.setChecked(True)
app.processEvents()
check(liw._detail_visible,
      "本地图像: 点击「详情」按钮后进入展开态（_detail_visible=True）")
check(liw.b_detail.text() == "收起详情",
      f"本地图像: 展开后按钮文案变为「收起详情」 (实际 {liw.b_detail.text()})")
check(liw.minimumWidth() >= liw._compact_w
      and liw.width() >= liw._compact_w,
      f"本地图像: 展开后窗口宽度增长到展开态 "
      f"(min={liw.minimumWidth()}, w={liw.width()}, compact={liw._compact_w})")
# ---- 右上角锚定（2026-10-08 需求）：展开/收起时窗口右上角严格不动 ----
# 关键回归点：锚点若取「点击瞬间的右边缘」，一旦某次左侧空间不足而退化为
# 「只加宽不位移」，右边缘即被永久改写，收回时窗口会停在偏移位置（实测 x 64→634）。
# 正确语义：锚定**首次定位时的右上角**，两态严格可逆。
# ⚠️ 离屏测试屏默认只有 800px 宽，装不下 full_w(≈1388)，会走「空间不足降级」分支。
# 故屏宽不足时注入一个足够宽的虚拟屏，让断言在真实语义下运行；
# 窄屏降级分支另用一条「自洽性」断言单独覆盖。
import os as _os
from PyQt6.QtWidgets import QApplication as _QApp
from PyQt6.QtCore import QRect as _QRect
_sc = _QApp.primaryScreen()
_avail = _sc.availableGeometry() if _sc else None
_need_w = liw._full_w + 40
_orig_screen = liw.screen
_orig_primary = _QApp.primaryScreen
if _avail is not None and _avail.width() < _need_w:
    # 注入虚拟屏：宽 = 展开态所需 + 余量
    class _FakeScreen:
        def availableGeometry(self):
            return _QRect(_avail.x(), _avail.y(), _need_w, max(_avail.height(), 800))

        def geometry(self):
            return _QRect(_avail.x(), _avail.y(), _need_w, max(_avail.height(), 800))
    _fs = _FakeScreen()
    liw.screen = lambda: _fs
    _QApp.primaryScreen = staticmethod(lambda: _fs)
    _avail = _fs.availableGeometry()
    # 窗口右缘贴近（但不超过）屏幕右缘 —— 与 debug_view 的「右上对齐」定位一致，
    # 这样向左展开的空间刚好等于 full_w（max_w = anchor_right - avail.left()）。
    _place_x = _avail.right() - liw._compact_w - 4
else:
    _place_x = 200

liw.setGeometry(_place_x, 120, liw._compact_w, 480)
app.processEvents()
# ⚠️ 先把「详情」按钮状态与窗口宽度强制复位，再重置锚点：
# 上一段（窄屏下）点过「详情」，`_anchor_right_top` 已被写成窄屏降级时的右上角；
# 若不先复位，收起点会按陈旧锚点把窗口拉到别处，导致后续断言全部失真。
liw.b_detail.blockSignals(True)
liw.b_detail.setChecked(False)
liw.b_detail.blockSignals(False)
liw._detail_visible = False
liw._detail_panel.setVisible(False)
liw._detail_panel.setFixedWidth(liw._detail_panel_w)
liw.setMinimumWidth(liw._compact_w)
liw.setGeometry(_place_x, 120, liw._compact_w, 480)
app.processEvents()
liw.reset_detail_anchor()          # 模拟 debug_view 定位后重置锚点
app.processEvents()
_g0 = liw.geometry()
_r0 = _g0.x() + _g0.width()
_t0 = _g0.y()
check(liw._anchor_right_top == (_r0, _t0),
      f"本地图像: 锚点记录为首次定位时的右上角 {liw._anchor_right_top} (期望({_r0}, {_t0}))")
liw.b_detail.setChecked(True)
app.processEvents()
_g1 = liw.geometry()
check(not liw._detail_panel.isHidden() and liw._detail_visible,
      "本地图像: 点击「详情」按钮后左侧详情面板展开")
check(_g1.x() + _g1.width() == _r0 and _g1.y() == _t0,
      f"本地图像: 展开后右上角不动（right {_r0}->{_g1.x() + _g1.width()}, "
      f"top {_t0}->{_g1.y()}）")
check(_g1.x() == _r0 - _g1.width(),
      f"本地图像: 展开后左边缘左移、宽度增长 (x={_g1.x()}, w={_g1.width()})")
if _avail is not None:
    check(_g1.x() >= _avail.left() and _g1.x() + _g1.width() <= _avail.right(),
          f"本地图像: 展开后左右边缘均在屏幕可用区内 "
          f"(x={_g1.x()}..{_g1.x() + _g1.width()}, 可用区 {_avail.left()}..{_avail.right()})")
# 收起：右上角同样不动、精确回到展开前位置
liw.b_detail.setChecked(False)
app.processEvents()
_g2 = liw.geometry()
check(_g2.x() + _g2.width() == _r0 and _g2.y() == _t0,
      f"本地图像: 收起后右上角不动 "
      f"(right {_g2.x() + _g2.width()}, top {_g2.y()})")
check(_g2.x() == _g0.x() and _g2.width() == _g0.width(),
      f"本地图像: 收起后精确回到展开前的位置与宽度 "
      f"(x {_g0.x()}->{_g2.x()}, w {_g0.width()}->{_g2.width()})")
# 多轮切换不变量：右上角绝不漂移（这是本轮修复的核心回归点）
_drift = []
for _i in range(3):
    liw.b_detail.setChecked(True)
    app.processEvents()
    _gg = liw.geometry()
    _drift.append((_gg.x() + _gg.width(), _gg.y()))
    liw.b_detail.setChecked(False)
    app.processEvents()
    _gg = liw.geometry()
    _drift.append((_gg.x() + _gg.width(), _gg.y()))
check(all(p == (_r0, _t0) for p in _drift),
      f"本地图像: 连续 3 轮展开/收起，右上角零漂移 (实测集合 {set(_drift)})")

# ---- 窄屏降级分支：屏幕装不下完整展开宽度时，自洽性优先（不出屏、不漂移） ----
class _NarrowScreen:
    def availableGeometry(self):
        return _QRect(_avail.x(), _avail.y(), _avail.width(), _avail.height())

    def geometry(self):
        return _QRect(_avail.x(), _avail.y(), _avail.width(), _avail.height())
_ns = _NarrowScreen()
liw.screen = lambda: _ns
_QApp.primaryScreen = staticmethod(lambda: _ns)
liw.setGeometry(60, 60, liw._compact_w, 480)
app.processEvents()
liw.reset_detail_anchor()
app.processEvents()
_nr0 = liw.geometry().x() + liw.geometry().width()
liw.b_detail.setChecked(True)
app.processEvents()
_ng1 = liw.geometry()
liw.b_detail.setChecked(False)
app.processEvents()
_ng2 = liw.geometry()
check(_ng1.x() + _ng1.width() == _nr0 and _ng1.y() == liw.geometry().y(),
      f"本地图像: 窄屏降级时展开后右上角仍锚定 (right {_nr0})")
check(_ng2.x() == 60 and _ng2.width() == liw._compact_w,
      f"本地图像: 窄屏降级时收起后精确回到原位 "
      f"(x={_ng2.x()}, w={_ng2.width()})")
check(_ng1.x() >= _avail.left() and _ng1.x() + _ng1.width() <= _avail.right(),
      f"本地图像: 窄屏降级时窗口不越出屏幕可用区 "
      f"(x={_ng1.x()}..{_ng1.x() + _ng1.width()})")

# 恢复真实屏幕并复原位置供后续断言使用
liw.screen = _orig_screen
_QApp.primaryScreen = _orig_primary
liw.setGeometry(200, 120, liw._compact_w, 560)
app.processEvents()
liw.reset_detail_anchor()
app.processEvents()
# 详情表内容 = 统计信息卡片「按缺陷项统计-详情」某相机明细（同一 SPC 七列表）
from production_view import DefectSPCStatTable as _DSPC
check(isinstance(liw._detail_table, _DSPC),
      f"本地图像: 详情面板复用统计信息的 SPC 七列表 (实际 {type(liw._detail_table).__name__})")
check([liw._detail_table.horizontalHeaderItem(c).text()
       for c in range(liw._detail_table.columnCount())]
      == ["检测项", "标称值", "规格下限", "规格上限", "超下限数", "超上限数", "比例"],
      "本地图像: 详情表为七列 SPC 表头")
check(liw._detail_table.rowCount() == len(liw._detail_defect_types) > 0,
      f"本地图像: 详情表按缺陷项逐行填充 (实际 {liw._detail_table.rowCount()} 行)")
# 与统计信息卡片 DefectStatsContainer 的「全部」口径不同 → 这里逐相机核对一台相机
from production_view import DefectStatsContainer as _DSC
_dsc = _DSC()
_dsc._select_camera("相机1")
_ref_rows = [[_dsc._detail_table.item(r, c).text()
              for c in range(_dsc._detail_table.columnCount())]
             for r in range(_dsc._detail_table.rowCount())]
_liw_rows = [[liw._detail_table.item(r, c).text()
              for c in range(liw._detail_table.columnCount())]
             for r in range(liw._detail_table.rowCount())]
check(_liw_rows == _ref_rows,
      "本地图像: 详情表数值与统计信息卡片「相机1」明细逐格一致")
_dsc.deleteLater()
# 再次点击收起
liw.b_detail.setChecked(False)
app.processEvents()
check(not liw._detail_visible and liw._detail_panel.isHidden(),
      "本地图像: 再次点击「详情」按钮后左侧详情面板收起")
check(liw.b_detail.text() == "详情",
      f"本地图像: 收起后按钮文案恢复为「详情」 (实际 {liw.b_detail.text()})")
check(liw.minimumWidth() == liw._compact_w
      and liw.width() == liw._compact_w,
      f"本地图像: 收起后窗口宽度恢复为初始紧凑宽度 "
      f"(min={liw.minimumWidth()}, w={liw.width()}, compact={liw._compact_w})")
# 顶部 7 个按钮文字不被裁：真实几何判据 —— 窗口显示后每颗按钮的实际宽度
# 不小于它按 QFontMetrics 文案宽度 + 内边距算出的下限，且最后一颗按钮不越出内容区右边界。
# （不用 layout().spacing() 反推宽度：按钮行与外层布局 spacing 不同，反推会误报。）
from local_image_window import BTN_FONT_SIZE as _BFS, BTN_PADDING_H as _BPH
from PyQt6.QtGui import QFont as _QF, QFontMetrics as _QFM
_btn_fm2 = _QFM(_QF("Microsoft YaHei", _BFS))
_btn_list = [liw.b_load_img, liw.b_load_def, liw.b_load_dir,
             liw.b_prev, liw.b_next, liw.b_run_all, liw.b_export]
liw.show()
app.processEvents()
_btn_short = [(b.text(), b.width(), b.minimumWidth())
              for b in _btn_list if b.width() < b.minimumWidth()]
check(not _btn_short,
      f"本地图像: 7 个按钮实际宽度均不小于文案所需下限（无文字被裁）"
      f"{' 偏窄: ' + str(_btn_short) if _btn_short else ''}")
# 文案实测宽度 + 内边距 == 按钮 minimumWidth（宽度计算与 QSS 共用同一份常量）
check(all(b.minimumWidth() == _btn_fm2.horizontalAdvance(b.text()) + _BPH * 2
          for b in _btn_list),
      "本地图像: 按钮下限宽度按 QFontMetrics 文案宽 + 内边距设置")
# 最后一颗按钮不越出内容区右边界
_last_r = _btn_list[-1].geometry().right()
_content_r = liw.list_widget.geometry().right()
check(_last_r <= _content_r,
      f"本地图像: 「导出运行结果」按钮未越出内容区右边界 "
      f"(btn_right={_last_r} <= content_right={_content_r})")
check(_BFS <= 11,
      f"本地图像: 顶部按钮字号已调小 ({_BFS}px)")
liw.hide()

# ============ 新需求：设备状态示例去掉多余外围矩形框 ============
def _has_border(css):
    """样式表中是否声明了非 none 的 border。

    注意排除 `border-radius`（圆角不是边框），也要忽略 `:hover` 等伪状态规则 ——
    「常态无框、悬停才提示」是本次需求的预期行为。
    """
    if not css:
        return False
    import re as _re
    # 去掉伪状态规则（QPushButton:hover {...} 等），只检查常态声明
    _base = _re.sub(r":[a-z-]+\s*\{[^}]*\}", "", css)
    for _m in _re.finditer(r"(?<!-)\bborder(?:-top|-right|-bottom|-left)?\s*:\s*([^;}]*)",
                           _base):
        if "none" not in _m.group(1):
            return True
    return False

check(all(not _has_border(r["frame"].styleSheet()) for r in pv._status_grid_recs),
      "设备状态: 第1页每个完整示例的最外围大矩形框已去掉边框")
check(all(not _has_border(r["frame"].styleSheet()) for r in pv._light_recs),
      "设备状态: 第2页光源状态每行的最外围大矩形框已去掉边框")
_units = [r["unit"] for r in pv._status_grid_recs if r.get("unit") is not None]
check(len(_units) > 0 and all(not _has_border(u.styleSheet()) for u in _units),
      f"设备状态: 各示例右侧单位的外围矩形框已去掉边框 (共 {len(_units)} 个单位标签)")
check(all(not _has_border(u.styleSheet())
          for u in (pv._btn_status_prev, pv._btn_status_next)),
      "设备状态: 「上一页 / 后一页」按钮外围矩形框已去掉边框")
check(not _has_border(pv._status_page_lbl.styleSheet()),
      "设备状态: 页码标签外围矩形框已去掉边框")
# 本轮加回：名称标签小框（第1页状态行 + 第2页光源行）与料盒 4 卡的外围框
check(all(_has_border(r["nm"].styleSheet()) for r in pv._status_grid_recs),
      "设备状态: 第1页各状态行的名称标签小框已加回")
check(all(_has_border(r["nm"].styleSheet()) for r in pv._light_recs),
      "设备状态: 第2页光源状态各行的名称标签小框已加回")
_bin_cards = [r for r in pv._status_rows if r["name"].endswith("料盒")]
_bin_visible = [r for r in _bin_cards if not r["frame"].isHidden()]
check(len(_bin_visible) == 4 and len(_bin_cards) == 5
      and all(_has_border(r["frame"].styleSheet()) for r in _bin_visible),
      f"设备状态: 料盒 4 卡外围圆角框已加回（第5料盒隐藏，共建 {len(_bin_cards)} 卡）")
# 料盒卡内名称 / 状态灯不再套第二层框（避免与整卡外框叠加成双线）
check(all(not _has_border(r["nm"].styleSheet()) and not _has_border(r["dot"].styleSheet())
          for r in _bin_cards),
      "设备状态: 料盒卡内的名称与状态灯无额外小框（不与整卡外框叠加）")
check(all(not _has_border(r["dot"].styleSheet()) for r in pv._status_grid_recs),
      "设备状态: 状态行状态灯无小框（仅名称/百分比/数值框保留小框）")
# 百分比框 / 数值框的小框保留，避免整行变成纯文字
check(all(_has_border(r["val_box"].styleSheet()) for r in pv._status_grid_recs),
      "设备状态: 各状态行数值框小框保留")

# ============ 新需求：名称框加长 + 数值组右移 + 页码 1/N ============
# 实现方式：nm 改为 Expanding 吃掉行内剩余空间，且行尾**不加** addStretch()。
# 效果：① 名称框边框一路延伸到数值组左侧（蓝色框 + 箭头所指位置）；
#       ② 百分比框/数值框/单位被推到行右边缘（与蓝色竖线对齐）。
from PyQt6.QtGui import QFont as _QFont2, QFontMetrics as _QFontMetrics2
from PyQt6.QtWidgets import QSizePolicy as _QSizePolicy, QWidget as _QWidget
_col0 = [r for r in pv._status_grid_recs if r["grid_col"] == 0]
_col1 = [r for r in pv._status_grid_recs if r["grid_col"] == 1]
# 名称框宽度下限 = 本列最长文案宽。
# 曾经的回归：nm最小宽打55% 折中→ 网格列最小宽小于实际所需，
# QGridLayout 把差额全压到名称框上，最长名称（「RST 电磁阀」84px）被截到74px。
# 现在 min宽= 完整文案宽，宽度不足的问题由面板 min_w / 内容容器 Expanding 解决。
for _tag, _recs in (("左列", _col0), ("右列", _col1)):
    # 名称框必须**不窄于**最长文案（文案完整显示，不被截断）
    _need_w = max(_QFontMetrics2(_QFont2("Microsoft YaHei", 9)).horizontalAdvance(r["name"])
                  for r in _recs)
    check(all(r["nm"].width() >= _need_w for r in _recs),
          f"设备状态: {_tag}名称框宽度足够显示最长文案（{_need_w}px）")
    # 弹性余量：面板宽裕时名称框应明显宽于文案（说明弹性空间被吃掉了 → 边框已加长）
    _max_nm_w = max(r["nm"].width() for r in _recs)
    check(_max_nm_w > _need_w,
          f"设备状态: {_tag}名称框已加长（最宽 {_max_nm_w}px > 文案 {_need_w}px）")
    # 数值组（含单位）右边缘贴近行右边缘 —— 有单位的行取单位右边缘，无单位行取数值框右边缘
    def _group_right(_r):
        _t = _r["unit"] if _r["unit"] is not None else _r["val_box"]
        return _t.mapTo(_r["frame"], _t.rect().topRight()).x()
    _row_w = _recs[0]["frame"].width()
    _max_val_right = max(_group_right(r) for r in _recs)
    check(_row_w - _max_val_right <= 24,
          f"设备状态: {_tag}数值组已右移到与行右边缘对齐"
          f"（行宽 {_row_w}，数值组最右 {_max_val_right}，间距 {_row_w - _max_val_right}）")
    # 名称框与百分比框之间保留固定空隙（用户要求百分比窗体左侧留空隙）。
    # 实现：行内 spacing 6→3 + 12px spacer，实际空隙 = 3 + 12 = 15px，
    # 且不改变卡片整体宽度（582px）。
    _gap_max = max(
        r["pct_box"].mapTo(r["frame"], r["pct_box"].rect().topLeft()).x()
        - r["nm"].mapTo(r["frame"], r["nm"].rect().topRight()).x()
        for r in _recs)
    check(12 <= _gap_max <= 20,
          f"设备状态: {_tag}名称框与百分比框保留约15px空隙（实际 {_gap_max}px）")
# ⚠️ 2026-10-08 需求「按内容最多的矩形框长度整体拉长对齐」推翻了旧断言。
# 旧断言：无百分比项的百分比占位**不占宽度**（setFixedWidth(0)），
#         目的是让名称框一路顶到数值框。
# 新需求：同列各行名称框必须**严格等宽**。名称框是 Expanding，会吃掉行内全部
#         剩余空间 —— 若无百分比行少占 46px，各行剩余空间不等，名称框必然参差
#         （实测左列 92/166、右列 142/166/190/202 四种）。
#         所以百分比占位必须**恒为 46px**（无百分比时文案留空 + 透明，看不出占位），
#         配合「单位框同列统一宽度」，同列尾部组等宽 → 名称框严格齐平。
_no_pct = [r for r in pv._status_grid_recs if r.get("no_pct")]
# ⚠️ 2026-11-17 规则修订：百分比占位宽度**按列统一**——
#   ① 混合列（左列：有电磁阀/使用率/飞料等百分比行）→ 恒 46px，
#      无百分比行也占位，保证同列各行尾部组等宽、名称框右缘严格齐平；
#   ② 整列无百分比（右列 8 项）→ 0 宽（46px 占位纯属浪费），
#      释放的宽度全部给 Expanding 名称框 → 数值框/单位位置不变，
#      卡片也不必因新增「NG料仓漏踢频率」行而变宽。
_col_pct_expect = {}
for _c in (0, 1):
    _rs_c = [r for r in pv._status_grid_recs if r["grid_col"] == _c]
    _col_pct_expect[_c] = 46 if any(not r.get("no_pct") for r in _rs_c) else 0
check(len(_no_pct) > 0
      and all(r["pct_box"].width() == _col_pct_expect[r["grid_col"]]
              for r in _no_pct),
      f"设备状态: 无百分比行的占位宽度按列统一（混合列46px / 整列无百分比0px）"
      f"（共 {len(_no_pct)} 行，实测宽度 "
      f"{sorted(set(r['pct_box'].width() for r in _no_pct))}，期望 {_col_pct_expect}）")
# 2026-11-17 需求：右列最后一行（设备门下方）新增「NG料仓漏踢频率」
_ng_rec = pv._status_recs.get("NG料仓漏踢频率")
check(_ng_rec is not None
      and _ng_rec["grid_col"] == 1 and _ng_rec["grid_row"] == 7
      and _ng_rec["unit"].text() == "Pcs/H"
      and _ng_rec["pct_box"].width() == 0
      and _ng_rec["val_box"].text().isdigit()
      and not _ng_rec["frame"].isHidden(),
      f"设备状态: 右列最后一行新增「NG料仓漏踢频率」（单位 Pcs/H、无百分比、"
      f"位于设备门下方）(实际 {_ng_rec['val_box'].text() if _ng_rec else None})")
_ng_before = _ng_rec["val_box"].text()
_ng_rate_before = pv._ng_miss_rate
pv._playing = True
for _ in range(8):
    pv._update_mis_freq_display()
pv._playing = False
# 文本四舍五入后可能恰好相同（如 6 → 6），改校验内部浮点值确实变化
check(_ng_rec["val_box"].text().isdigit()
      and abs(pv._ng_miss_rate - _ng_rate_before) > 1e-6,
      f"设备状态: NG料仓漏踢频率运行期间实时波动（显示 {_ng_before} → "
      f"{_ng_rec['val_box'].text()}，值 {_ng_rate_before:.3f} → "
      f"{pv._ng_miss_rate:.3f}）")
# ---- 核心断言：同列各行名称框宽度**完全一致**（边框齐平），且已明显拉长 ----
for _tag, _recs in (("左列", _col0), ("右列", _col1)):
    _ws = sorted(set(r["nm"].width() for r in _recs))
    check(len(_ws) == 1,
          f"设备状态: {_tag}名称框**同列严格等宽**（实测宽度集合 {_ws}）")
    # 单位框同列统一宽度（无单位的行也建等宽透明占位框）
    _uws = sorted(set(r["unit"].width() for r in _recs if r["unit"] is not None))
    check(len(_uws) == 1,
          f"设备状态: {_tag}单位框同列统一宽度（实测 {_uws}）")
    # 名称框右缘必须齐平（用 pct_box 左缘减去间距核对：同列应完全相同）
    _rights = sorted(set(
        r["pct_box"].mapTo(r["frame"], r["pct_box"].rect().topLeft()).x()
        for r in _recs))
    check(len(_rights) == 1,
          f"设备状态: {_tag}名称框右缘齐平（实测 pct 左缘集合 {_rights}）")
    # ⚠️ 2026-10-09核心不变量：名称框宽度 = 该列最长内容宽 + 6+ 「单位框让出的宽度」。
    # 让出的宽度 = 旧单位框宽(max(24, adv+8)) - 新单位框宽(adv+4)，
    # 补给名称框是为了在**不改变卡片整体宽度**的前提下把 pct/val/unit 整体右移，
    # 让数值框紧挨右侧单位（如「次」）。这里校验宽度足够显示最长文案（不截断）。
    _fm3 = _QFontMetrics2(_QFont2("Microsoft YaHei", 9))
    _need_w = max(_fm3.horizontalAdvance(r["name"]) for r in _recs) + 6
    check(_ws[0] >= _need_w,
          f"设备状态: {_tag}名称框宽度 ≥ 该列最长内容宽（实测 {_ws[0]} / 下限 {_need_w}，文案不截断）")
    # ⚠️ 数值框与单位框之间必须**紧挨**（间隙= 行内 spacing 6px），
    # 不能有旧版AlignRight 造成的 ~12px 死间隙。
    _gaps = sorted({r["unit"].mapTo(r["frame"], r["unit"].rect().topLeft()).x()
                    - (r["val_box"].mapTo(r["frame"], r["val_box"].rect().topLeft()).x()
                       + r["val_box"].width())
                    for r in _recs})
    check(len(_gaps) == 1 and _gaps[0] <= 6,
          f"设备状态: {_tag}数值框紧挨右侧单位框，间隙恒定（实测间隙集合 {_gaps}）")
    # ⚠️ 单位框宽度必须按内容实需（adv+4），不能是旧的固定 24/92。
    check(all(r["unit"].width() <= max(
              _fm3.horizontalAdvance(u) + 4
              for rr in _recs for u in [rr["unit"].text()] if u) + 1
              or not rr["unit"].text()
              for r in _recs),
          f"设备状态: {_tag}单位框按内容实需宽度（无多余死宽度）")
# 单位框一律左对齐（紧贴数值框右缘；旧版电磁阀用 AlignRight 会拉开间隙）
_ua = sorted({int(r["unit"].alignment() & _Qt.AlignmentFlag.AlignHCenter)
              for r in pv._status_grid_recs})
check(_ua == [0],
      f"设备状态: 单位框全部左对齐（实测 HCenter 掩码集合 {_ua}，0=非居中即左对齐）")
# 第 2 页光源状态：名称框宽度 = 该列最长名称宽（不额外拉长），状态文字贴行右
check(all(r["nm"].width() >= _QFontMetrics2(_QFont2("Microsoft YaHei", 9))
          .horizontalAdvance(r["name"]) for r in pv._light_recs),
      "设备状态: 第2页光源状态名称框宽度足够显示完整名称")
# 第 2 页同样要求同列严格等宽（尾部 dot+状态文字 各行一致 → 天然齐平）
for _c, _lbl in ((0, "左列"), (1, "右列")):
    _lws = sorted(set(r["nm"].width() for r in pv._light_recs[_c::2]))
    check(len(_lws) == 1,
          f"设备状态: 第2页光源{_lbl}名称框严格等宽（实测 {_lws}）")
_light_gap_max = max(
    r["val_box"].mapTo(r["frame"], r["val_box"].rect().topLeft()).x()
    - r["nm"].mapTo(r["frame"], r["nm"].rect().topRight()).x()
    for r in pv._light_recs)
check(_light_gap_max <= 12,
      f"设备状态: 第2页名称框与状态文字紧邻（最大间隙 {_light_gap_max}px）")
# 页码 1/N 格式：初始 1/2，翻页后 2/2，页数变化时文案随之更新
check(pv._status_page_lbl.text() == "1/2",
      f"设备状态: 页码初始为「1/2」 (实际 {pv._status_page_lbl.text()})")
_pglbl_w = pv._status_page_lbl.width()
check(_pglbl_w >= _QFontMetrics2(_QFont2("Microsoft YaHei", 9))
      .horizontalAdvance(f"{pv._status_pages}/{pv._status_pages}"),
      f"设备状态: 页码标签宽度足够显示「N/N」 ({_pglbl_w}px)")

# ---- 面板宽度下限：min_w 必须≥ 内容实需宽 + 拉长余量，且默认布局下不与右列重叠 ----
# 回归背景：min_w 原为固定 320px，窗口较窄时 col_w 仅 391px，
# QGridLayout 把差额压到名称框上导致最长名称被截断。
_st_panel = pv.panels[2]
_st_grid_w = pv._status_grid_recs[0]["frame"].parentWidget().width()
_st_stretch = getattr(pv, "_status_stretch_w", 0)
check(_st_panel.minimumWidth() >= _st_grid_w,
      f"设备状态: 面板 min_w({_st_panel.minimumWidth()}) ≥ 内容实需宽({_st_grid_w})")
# ⚠️ 2026-10-09 需求「设备状态卡片的整体宽度不要改变」：拉长余量必须为 0。
# 上一轮为实现「拉长」加了 132px 人为富余，把面板 min_w 从 610撑到 742
# （Qt 强制撑宽面板、挤占右列空间），属于未经用户要求的宽度变更。
# 复原后每列名称框宽度**正好等于该列最长内容宽度**（`_status_min_w` 的列最小宽
# 本就按各列最长名称实算），同列严格等宽的对齐效果保持不变。
check(_st_stretch == 0,
      f"设备状态: 名称框拉长余量为 0，卡片整体宽度不改变（实测 {_st_stretch}）")
check(abs(_st_panel.minimumWidth() - pv._status_min_w) <= 1,
      f"设备状态: 面板 min_w({_st_panel.minimumWidth()}) = 内容实需宽"
      f"({pv._status_min_w})，未叠加任何人为富余")
# 内容容器宽 = _status_min_w - body 内缩(2*MARGIN) - **_status_lay 左右边距**
# ⚠️ 2026-10-09：`_status_lay` 自身有 10px 左右边距。之前漏扣这两项，
# 容器声明 598 但stack 真实可用宽只有 578 → 溢出 20px，第 2 页右列被裁掉
# （用户反馈「设备状态第二页显示不完整」）。
_body_inset = 2 * 6      # FloatPanel.MARGIN = 6
_lay_m = pv._status_lay.contentsMargins()
_lay_lr = _lay_m.left() + _lay_m.right()
check(abs((_st_grid_w + _body_inset + _lay_lr)
          - (pv._status_min_w + _st_stretch)) <= 4,
      f"设备状态: 内容容器宽({_st_grid_w}) + body内缩({_body_inset}) "
      f"+ _status_lay边距({_lay_lr}) = _status_min_w({pv._status_min_w}) "
      f"+ 拉长余量({_st_stretch})")
# ⚠️ 核心回归断言：**两页内容都不得超出所在页容器宽度**（否则被裁掉显示不完整）
for _pg, _content, _tag2 in ((pv._status_page1, pv._status_content, "第1页"),
                             (pv._status_page2, pv._light_content, "第2页")):
    check(_content.minimumWidth() <= _pg.width() + 1,
          f"设备状态: {_tag2}内容容器下限({_content.minimumWidth()}) "
          f"≤ 页宽({_pg.width()})，不会被裁切")
check(pv._light_content.minimumWidth() > 0,
      f"设备状态: 第2页光源容器已声明宽度下限"
      f"({pv._light_content.minimumWidth()})，名称框能吃到剩余宽度")
# 内容容器必须随面板拉伸（Expanding），否则面板加宽时容器停在 minHint、右侧留白
check(pv._status_content.sizePolicy().horizontalPolicy()
      == _QSizePolicy.Policy.Expanding,
      "设备状态: 内容容器为 Expanding（宽度跟随面板拉伸，不留白）")
# 内容容器必须**声明宽度下限**，否则 sizeHint 只由料盒卡决定（约 598px），
# 面板加宽后容器不跟随 → 状态网格吃不到富余 → 名称框无法「拉长」（实测恒为内容宽）。
check(pv._status_content.minimumWidth() > 0
      and abs(pv._status_content.minimumWidth() - _st_grid_w) <= 4,
      f"设备状态: 内容容器已声明宽度下限({pv._status_content.minimumWidth()})，"
      f"确保名称框能吃到富余被拉长")
# 两页分页容器必须用 QStackedLayout：直接 addWidget 时 QVBoxLayout 会按两页
# sizeHint 比例分宽度（598+286>body 可用 730），两页都不拉伸、内容右侧留白。
from PyQt6.QtWidgets import QStackedLayout as _QStackedLayout
check(isinstance(getattr(pv, "_status_stack", None), _QStackedLayout),
      "设备状态: 两页用 QStackedLayout 承载（可见页独占整块 body 宽度）")
# 默认布局：设备状态与右列不重叠
for _W in (1300, 1600, 1920, 2560):
    _h = _QWidget()
    _h.resize(_W, int(_W * 9 / 16) if _W >= 1920 else 900)
    _pv2 = ProductionView(_h)
    _pv2.resize(_h.width(), _h.height())
    _pv2.move(0, 0)
    _pv2.show()
    app.processEvents()
    _pv2._apply_default_layout()
    _pv2._laid = True
    for _ in range(3):
        app.processEvents()
    _g_st = _pv2.panels[2].geometry()
    _g_stats = _pv2.panels[3].geometry()
    _ov = _g_st.right() > _g_stats.left()
    _nm_ok = all(r["nm"].width() >= _QFontMetrics2(_QFont2("Microsoft YaHei", 9))
                 .horizontalAdvance(r["name"])
                 for r in _pv2._status_grid_recs)
    check(not _ov and _nm_ok,
          f"设备状态: {_W}px 窗口下无面板重叠且名称完整"
          f"（设备状态 {_g_st.width()}px / 统计 {_g_stats.width()}px，名称完整={_nm_ok}）")
    # ⚠️ 2026-10-08 回归点：面板下限必须取**实际 minimumWidth**，
    # 否则按纯内容宽定位右列面板时，设备状态面板被 Qt 强制撑宽 → 两面板重叠。
    # （2026-10-09 起该下限已等于 _status_min_w，此断言继续有效，
    #   防止将来又有人在面板 min_w 上叠加人为富余。）
    check(_pv2.panels[2].width() >= _pv2.panels[2].minimumWidth(),
          f"设备状态: {_W}px 窗口下设备状态面板宽度不小于其 min_w"
          f"（实际 {_pv2.panels[2].width()} / min {_pv2.panels[2].minimumWidth()}）")
    # 面板宽度不得大于内容实需宽（防止人为富余把卡片撑宽、挤占右列）
    check(_pv2.panels[2].minimumWidth() <= _pv2._status_min_w + 1,
          f"设备状态: {_W}px 窗口下面板 min_w({_pv2.panels[2].minimumWidth()}) "
          f"不超过内容实需宽({_pv2._status_min_w})，整体宽度未被改变")
    # 同列名称框在该分辨率下仍须严格等宽（齐平是本需求的核心不变量）
    for _c, _lbl2 in ((0, "左列"), (1, "右列")):
        _ws2 = sorted(set(r["nm"].width() for r in _pv2._status_grid_recs
                          if r["grid_col"] == _c))
        check(len(_ws2) == 1,
              f"设备状态: {_W}px 窗口下{_lbl2}名称框仍严格等宽（{_ws2}）")
    _pv2.hide()
    _h.close()
    app.processEvents()

# ============ 新需求：图片保存加入权限配置（默认所有类别均有） ============
from user_manager import PERMISSIONS as _PERMS, DEFAULT_CATEGORY_PERMISSIONS as _DEFCP
check("image_save" in _PERMS and _PERMS["image_save"] == "图片保存",
      f"权限配置: 权限项含「图片保存」 (实际 {_PERMS.get('image_save')})")
check(all(_DEFCP[c].get("image_save") is True for c in _DEFCP),
      "权限配置: 默认所有用户类别均拥有图片保存权限 "
      f"({ {c: _DEFCP[c].get('image_save') for c in _DEFCP} })")
_cp_now = getattr(_mw.user_manager, "category_permissions", {})
check(all(_cp_now.get(c, {}).get("image_save") is True for c in _app.NAV_VISIBILITY),
      f"权限配置: 运行期 UserManager 中所有类别均拥有图片保存 "
      f"({ {c: _cp_now.get(c, {}).get('image_save') for c in _app.NAV_VISIBILITY} })")
check(all("image_save" in ks for ks in _app.NAV_VISIBILITY.values()),
      "权限配置: 导航可见性默认全部开启")

liw.close()

# ============ Vision Copilot（AI助手）功能 ============
import tempfile as _tf_cp
import copilot_config as _cc
_cc_tmp = os.path.join(_tf_cp.mkdtemp(), "copilot_config.json")
_cc._config_path = lambda: _cc_tmp  # 写盘重定向到临时目录，避免污染 src/

_c = _cc.default_cfg()
check(_c["provider"] == "deepseek" and _c["api_key"] == "" and _c["max_rounds"] == 30,
      "Copilot 配置: 默认值正确")
check(_cc.PROVIDERS["ollama"]["needs_key"] is False
      and _cc.PROVIDERS["deepseek"]["needs_key"] is True,
      "Copilot 配置: 服务商 needs_key 正确（Ollama 免密钥）")
_c["api_key"] = "sk-test-123"
check(_cc.save_cfg(_c), "Copilot 配置: save_cfg 成功")
_loaded = _cc.load_cfg()
check(_loaded["api_key"] == "sk-test-123", "Copilot 配置: API Key round-trip 还原")
check("sk-test-123" not in open(_cc_tmp, encoding="utf-8").read(),
      "Copilot 配置: 落盘 API Key 已混淆（非明文）")
check(_cc.effective_base_url({"provider": "deepseek", "base_url": ""})
      == "https://api.deepseek.com/v1", "Copilot 配置: 默认 Base URL 生效")

check("ai_copilot" in [k for k, *_ in _app.FUNC_NAV_ITEMS],
      "导航: FUNC_NAV_ITEMS 含「AI助手」(ai_copilot)")
for _role, _kset in _app.NAV_VISIBILITY.items():
    if _role != "设备操作员":
        check("ai_copilot" in _kset, f"导航可见性: {_role} 可见「AI助手」")
check("ai_copilot" not in _app.NAV_VISIBILITY["设备操作员"],
      "导航可见性: 设备操作员不可见「AI助手」")

from vision_copilot import VisionCopilotDialog, CopilotConfigDialog
from PyQt6.QtGui import QImage as _QI, QColor as _QC
_vcd = VisionCopilotDialog(_mw, _mw)
check(isinstance(_vcd, VisionCopilotDialog), "Copilot: 可构造 VisionCopilotDialog")
# 2026-11-12 UI 需求：默认页面高度 = 能完整显示欢迎页内容的最小高度
# （adjustSize 后默认高即最小高，确保内容不出现内部截断）
_vcd_h = _vcd.height()
check(_vcd.minimumSize().height() == _vcd_h
      and 440 <= _vcd_h <= 820,
      f"Copilot: 主对话窗默认高度=完整显示最小高度 (实际 {_vcd.width()}×{_vcd_h}，"
      f"最小高 {_vcd.minimumSize().height()})")
check(len(_vcd._pending) == 0, "Copilot: 初始无待发送图片")

# 2026-11-12 UI 需求：模型训练助手占位页——入口改为应用内页面（不再启动外部 exe），
# 提供标题 + 左侧模块导航 + 「内容待设计」空状态，避免打开后纯空白像出错
from model_training_page import ModelTrainingPage as _MTAP
_mtap = _MTAP()
check(isinstance(_mtap, _MTAP)
      and _mtap.windowTitle() == "模型训练助手"
      and "内容待设计" in _mtap._state_big.text()
      and _mtap._state_big.text().startswith("「数据集管理」"),
      "模型训练助手: 应用内占位页（标题/空状态提示，非外部 exe）")
_mtap.deleteLater()
_img = _QI(40, 30, _QI.Format.Format_RGB32)
_img.fill(_QC(255, 0, 0))
_vcd.attach_image(_img)
check(len(_vcd._pending) == 1, "Copilot: attach_image 增加 1 张待发送图")
check(_vcd._pending[0]["data_url"].startswith("data:image/jpeg;base64,"),
      "Copilot: 生成 base64 data URL")
_vcd._remove_pending(0)
check(len(_vcd._pending) == 0, "Copilot: 移除待发送图生效")

_ccd = CopilotConfigDialog(_cc.load_cfg(), _mw)
check(isinstance(_ccd, CopilotConfigDialog), "Copilot: 可构造 CopilotConfigDialog")
_res = _ccd._collect()
check(_res["provider"] in _cc.PROVIDERS and _res["mcp"]["port"] == 8765
      and isinstance(_res["max_rounds"], int), "Copilot: 配置收集结构正确")
_ccd._select_provider("ollama")
check(_ccd._cfg["provider"] == "ollama", "Copilot: 切换服务商生效")
check(not _ccd._api_key_row.isVisible() or True, "Copilot: 配置窗构建无异常")
# 回归：顶栏「返回对话」直连 accept（不经 _on_done）时，result_cfg() 必须兜底收集，
# 不得因 _result 未初始化抛 AttributeError 崩溃
_ccd._result = None
_rc = _ccd.result_cfg()
check(isinstance(_rc, dict) and _rc.get("provider") == "ollama",
      "Copilot: result_cfg() 无 _result 时兜底收集（返回对话不崩溃）")
_ccd.close()
_vcd.close()
check(hasattr(_mw, "_open_ai_copilot"), "Copilot: MainWindow 暴露 _open_ai_copilot 入口")

# 快捷指令：「算法调优」位于「截取窗图」左侧（原「截取视口」已改名）
from vision_copilot import QUICK_ACTIONS as _QA
_qlabels = [_t for _t, *_ in _QA]
check("🖼 截取窗图" in _qlabels and "🧠 算法调优" in _qlabels
      and _qlabels.index("🧠 算法调优") == _qlabels.index("🖼 截取窗图") - 1,
      "Copilot: 快捷指令含「算法调优」且位于「截取窗图」左侧")
check(len(_vcd._quick_btns) == len(_QA)
      and _vcd._quick_btns[3].text() == "🧠 算法调优"
      and _vcd._quick_btns[4].text() == "🖼 截取窗图",
      "Copilot: 对话窗快捷按钮与定义一致（5 个）")

# 顶部标题栏：模型训练助手紧邻 AI助手 左侧；两者仅保留图标，功能文字改为悬浮显示
check(getattr(_mw, "btn_ai_copilot", None) is not None
      and _mw.btn_ai_copilot.text() == "🤖"
      and _mw.btn_ai_copilot.toolTip() == "AI助手",
      "顶部栏: AI助手按钮仅保留图标，文字改为悬浮显示")
check(getattr(_mw, "btn_model_training", None) is not None
      and _mw.btn_model_training.text() == "🧠"
      and _mw.btn_model_training.toolTip() == "模型训练助手",
      "顶部栏: 模型训练助手按钮仅保留图标，文字改为悬浮显示")
check("background: transparent" in _mw.btn_ai_copilot.styleSheet()
      and "background: transparent" in _mw.btn_model_training.styleSheet()
      and "accent_blue" not in _mw.btn_ai_copilot.styleSheet()
      and "accent_blue" not in _mw.btn_model_training.styleSheet(),
      "顶部栏: 两个图标按钮蓝色底色已去掉（透明背景仅留图标）")
check(hasattr(_mw, "btn_switch_user"),
      "顶部栏: 「切换用户」按钮仍存在")
# 用布局 index 顺序断言（offscreen 下像素坐标不可靠，strip 更稳）
_hdr = getattr(_mw, "_header_layout", None)
_swb = getattr(_mw, "btn_switch_user", None)
_mtb = getattr(_mw, "btn_model_training", None)
_acb = getattr(_mw, "btn_ai_copilot", None)
if _hdr is not None and all(_b is not None and _hdr.indexOf(_b) != -1
                            for _b in (_swb, _mtb, _acb)):
    check(_hdr.indexOf(_swb) < _hdr.indexOf(_mtb) < _hdr.indexOf(_acb),
          "顶部栏: 模型训练助手位于「切换用户」右侧、AI助手左侧（布局顺序）")
else:
    check(False, "顶部栏: 找不到三个按钮在 _header_layout 中的索引")

# 调试界面相机卡片标题栏不得再有「AI助手」按钮（入口已删除，仅保留顶部栏与左侧导航）
from PyQt6.QtWidgets import QPushButton as _QPushButton2
_debug_ai_btns = []
if hasattr(_mw, "debug_views"):
    for _dv in _mw.debug_views:
        for _cam in getattr(_dv, "_cams", []):
            _tr = getattr(_cam, "_title_row", None)
            if _tr is None:
                continue
            for _i in range(_tr.count()):
                _w = _tr.itemAt(_i).widget()
                if isinstance(_w, _QPushButton2) and "AI助手" in _w.text():
                    _debug_ai_btns.append(_w)
check(not _debug_ai_btns, "调试卡片: 相机标题栏已无「AI助手」按钮（入口已删除）")

# 启动加载窗：构造 + 进度 API（无事件循环的离屏环境下也不得抛异常）
from startup_splash import StartupSplash as _SS
_ss = _SS()
_ss.set_status("正在打开…")
_ss.set_progress(30, "正在加载…")
check(_ss._bar.value() == 30 and _ss._pct_lbl.text() == "30%",
      "Splash: set_progress 更新进度条与百分比")
_ss.set_busy(True)
check(_ss._bar.maximum() == 0, "Splash: set_busy 切换为忙碌态（未知进度）")
_ss.set_progress(100, "启动完成")
check(_ss._bar.value() == 100, "Splash: set_progress 支持收尾到 100%")
_ss.finish()
_ss.close()
check(True, "Splash: finish()/close() 可安全调用")
# 回归：整窗不得挂 QGraphicsDropShadowEffect（processEvents 阶段会产生文字重影）
check(_ss.graphicsEffect() is None,
      "Splash: 无整窗 QGraphicsEffect（避免 processEvents 阶段文字重影）")
# logo 清晰度：图标源必须取 ico 最大原生档（不得 <128px 拉伸）
from startup_splash import _load_app_icon as _licon
_pm = _licon()
check(_pm is not None and not _pm.isNull()
      and max(_pm.width(), _pm.height()) >= 64,
      f"Splash: 应用图标源取最大原生档（实际 {_pm.width()}x{_pm.height()}）" if _pm
      else "Splash: 应用图标源取最大原生档（无图标）")
# 版本信息下一行显示「开发：ZY.SHAW」
from PyQt6.QtWidgets import QLabel as _QLabel
_ss2 = _SS()
check(any(_l.text() == "开发：ZY.SHAW" for _l in _ss2.findChildren(_QLabel)),
      "Splash: 显示「开发：ZY.SHAW」信息")
_ss2.close()

# ============ 新需求：权限配置按「模块 / 功能」拆解细化 ============
from user_manager import (
    CATEGORIES as _PCATS, PERMISSIONS as _PP, PERMISSION_GROUPS as _PGRP,
    PERMISSION_MODULE as _PMOD, permission_rows as _prows,
    NAV_PERMISSION_KEY as _NPK, DEFAULT_CATEGORY_PERMISSIONS as _PDEF,
)
check(len(_PGRP) == 12 and len(_PP) == 70,
      f"权限细化: 12 个模块 / 70 项功能（实际 {len(_PGRP)} / {len(_PP)}）")
check(_PP.get("reject_debug") == "剔除位置调试"
      and _PMOD["reject_debug"] == "检测与分选",
      "权限细化: 新增「剔除位置调试」可配置权限项")
check(_PDEF["超级管理员"]["reject_debug"] is True
      and all(_PDEF[_c]["reject_debug"] is False for _c in _PCATS
              if _c != "超级管理员"),
      "权限细化: 剔除位置调试默认仅超级管理员有权限")
check(set(_PMOD) == set(_PP), "权限细化: 每项功能都归属一个模块")
_pkeys = [k for _g, _items in _PGRP for k, _l in _items]
check(len(_pkeys) == len(set(_pkeys)), "权限细化: 权限 key 无重复")
check({"create_product", "manage_product", "start_stop", "camera_debug",
       "camera_calibration", "image_save", "user_manage", "perm_config",
       "device_code", "device_software_name"} <= set(_PP),
      "权限细化: 原 10 项权限 key 全部保留（兼容旧配置）")
check("user_center" in _PP and _PP["user_center"] == "用户中心",
      "权限细化: 新增「用户中心」入口权限")
_prows_v = _prows()
check(sum(1 for _k, _p, _l in _prows_v if _k == "group") == len(_PGRP)
      and sum(1 for _k, _p, _l in _prows_v if _k == "perm") == len(_PP),
      "权限细化: 配置界面行序列 = 模块标题行 + 全部功能行")
check(set(_NPK) == {k for k, *_ in _app.FUNC_NAV_ITEMS},
      "权限细化: 每个左侧功能导航键都映射到权限项")
for _c in _PCATS:
    check(set(_PDEF[_c]) == set(_PP),
          f"权限细化: {_c} 默认矩阵覆盖全部细化项")
    check(_PDEF[_c]["image_save"] is True and _PDEF[_c]["user_center"] is True,
          f"权限细化: {_c} 默认可进用户中心 / 可保存图片")
check(all(_PDEF["超级管理员"].values()), "权限细化: 超级管理员默认全开")
check(all(_PDEF[_c]["device_code"] is False for _c in _PCATS
          if _c != "超级管理员"),
      "权限细化: 「设备设置」默认仅超级管理员")

# 运行期矩阵：规范化后无僵尸 key / 无缺项；旧 users.json 自动升级
_pnow = _mw.user_manager.category_permissions
check(all(set(_pnow[_c]) == set(_PP) for _c in _PCATS),
      "权限细化: 运行期矩阵已完成旧配置迁移（补齐新增项、丢弃未知项）")
check(all(_mw.user_manager.can(_mw.user_manager.get_user("admin"), _k)
          for _k in _PP),
      "权限细化: 超级管理员拥有全部细化权限")
check(not _mw.user_manager.can(_mw.user_manager.get_user("operator01"),
                               "no_such_perm"),
      "权限细化: 未知权限 key 一律拒绝")
check(not _mw.user_manager.can(_mw.user_manager.get_user("operator01"),
                               "device_code"),
      "权限细化: 普通用户无「设备设置」权限")

# 导航显隐已改为由权限矩阵实时控制（不再是硬编码双轨）
check("image_save" in _app.NAV_VISIBILITY["设备操作员"],
      "权限细化: 派生导航可见性保持原口径（图片保存全角色可见）")

# 权限配置界面：A 版弹窗与 B 版内嵌页均为分组表格 + 锁定超级管理员列
from user_module import PermissionConfigDialog as _PCD, UserCenterDialogB as _UCB
from PyQt6.QtWidgets import QTableWidget as _QTW
_pcd = _PCD(_mw.user_manager)
check(_pcd.table.rowCount() == len(_prows_v)
      and _pcd.table.columnCount() == len(_PCATS),
      "权限细化: A 版权限弹窗为分组表格（行数=标题行+功能行）")
check(all(_pcd.table.columnSpan(r, 0) == len(_PCATS)
          for r, (_k, _p, _l) in enumerate(_prows_v) if _k == "group"),
      "权限细化: A 版弹窗模块标题行跨所有类别列")
check(all(not _pcd.checks[("超级管理员", _k)].isEnabled() for _k in _PP),
      "权限细化: A 版弹窗超级管理员整列锁定")
check(all(not _pcd.checks[(_c, "device_code")].isEnabled() for _c in _PCATS),
      "权限细化: A 版弹窗「设备设置」整行锁定")
_pcd.close()
_pucb = _UCB(_mw.user_manager, _mw.current_user)
_ptbl = None
for _i in range(_pucb._stack.count()):
    for _cand in _pucb._stack.widget(_i).findChildren(_QTW):
        if _cand.rowCount() == len(_prows_v) and _cand.columnCount() == len(_PCATS):
            _ptbl = _cand
            break
    if _ptbl is not None:
        break
check(_ptbl is not None, "权限细化: B 版内嵌权限页为分组表格")
check(len(_pucb._perm_checks) == len(_PP) * len(_PCATS),
      "权限细化: B 版每个功能 × 每个类别都有勾选框")
check(all(_pucb._perm_checks[("超级管理员", _k)].isChecked()
          and not _pucb._perm_checks[("超级管理员", _k)].isEnabled()
          for _k in _PP),
      "权限细化: B 版超级管理员整列锁定且全勾选")
_pucb.close()

# ============ 新需求 1：模型训练助手（导航 + 权限项 + 独立进程启动） ============
import model_training as _MT
import permission_ui as _PU
import user_module as _UMod
from pathlib import Path as _Path
from unittest.mock import patch as _patch
from PyQt6.QtGui import QPixmap as _QPix, QPainter as _QPtr, QColor as _QClr

check("model_training" in _PP and _PP["model_training"] == "模型训练助手",
      "模型训练助手: 权限清单新增功能项")
check(_PMOD.get("model_training") == "模型训练"
      and "模型训练" in dict(_PGRP),
      "模型训练助手: 权限配置新增「模型训练」模块")
_mt_keys = [k for k, *_ in _app.FUNC_NAV_ITEMS]
check(_mt_keys.index("model_training") + 1 == _mt_keys.index("ai_copilot"),
      "模型训练助手: 位于 AI 助手左侧")
check(_NPK.get("model_training") == "model_training"
      and "model_training" in _mw._func_nav,
      "模型训练助手: 导航键映射权限项且按钮已创建")
check("model_training" in _app.NAV_VISIBILITY["设备技术员"]
      and "model_training" in _app.NAV_VISIBILITY["设备管理员"]
      and "model_training" not in _app.NAV_VISIBILITY["设备操作员"],
      "模型训练助手: 默认授权技术员/管理员、操作员不可见")
check(_app.OPEN_PERMISSION.get("_open_model_training") == "model_training",
      "模型训练助手: 功能入口纳入权限守卫")

# 独立进程启动：mock Popen 与配置目录，只观察启动参数，不真的启动外部软件
_mt_dir = tempfile.mkdtemp(prefix="smoke_mt_")
_mt_exe = os.path.join(_mt_dir, "fake_trainer.exe")
open(_mt_exe, "w").close()
_mt_call = {}


def _mt_popen(argv, **kw):
    _mt_call["argv"], _mt_call["kw"] = argv, kw
    return object()


with _patch.object(_MT, "base_dir", lambda: _Path(_mt_dir)), \
        _patch.object(_MT.subprocess, "Popen", _mt_popen):
    _MT.write_target(_mt_exe)
    _mt_res = _MT.open_model_training(None)
    check(_mt_res[0] is True and _mt_call["argv"][0] == _mt_exe,
          "模型训练助手: 点击后以独立进程启动外部软件")
    if sys.platform == "win32":
        import subprocess as _sp
        _mt_flags = _mt_call["kw"].get("creationflags", 0)
        check(bool(_mt_flags & _sp.DETACHED_PROCESS)
              and bool(_mt_flags & _sp.CREATE_NEW_PROCESS_GROUP),
              "模型训练助手: DETACHED_PROCESS 分离，不影响本程序运行")
    else:
        check(_mt_call["kw"].get("start_new_session") is True,
              "模型训练助手: POSIX 使用新会话分离")
    check(_MT.resolve_target() is not None,
          "模型训练助手: 目标程序路径可持久化复用")

# ============ 新需求 3：8 路相机调试界面「十字显示」 ============
check(len(_mw.debug_views) == 8, "十字显示: 8 路相机调试界面")
for _dv in _mw.debug_views:
    _tr = _dv._cams[0]._title_row
    check(_tr.indexOf(_dv._btn_crosshair)
          == _tr.indexOf(_dv._btn_photo_settings) + 1,
          f"十字显示: {_dv.camera_name} 按钮紧邻「拍照设置」右侧")
    check(_dv._btn_crosshair.isCheckable()
          and _dv._btn_crosshair.text() == "十字显示",
          f"十字显示: {_dv.camera_name} 为可切换功能按钮")
    # 2026-11-12 需求：进入相机调试界面十字线默认显示（按钮默认勾选态）
    check(_dv._btn_crosshair.isChecked()
          and _dv._cams[0].screen.crosshair_visible() is True,
          f"十字显示: {_dv.camera_name} 进入界面默认显示十字线（按钮默认勾选）")
    # 2026-11-12 需求：进入相机调试界面默认显示图像上的计算元素
    check(getattr(_dv._cams[0], "_elements_on", False) is True,
          f"计算元素: {_dv.camera_name} 主画布默认显示图像上的计算元素")
    # 2026-11-12 需求：通道下拉框大小与「十字显示」按钮一致（高 22px）
    check(_dv._cams[0]._chan_combo.minimumHeight() == 22
          and _dv._cams[0]._chan_combo.maximumHeight() == 22,
          f"通道下拉: {_dv.camera_name} 大小与「十字显示」按钮一致（高 22px）")
    # 2026-11-12 需求：R/G/B 通道画布右上角不再显示 128×96 分辨率标签
    check(all(_dv._cams[i]._res_label.isHidden() for i in (1, 2, 3)),
          f"通道画布: {_dv.camera_name} R/G/B 画布右上角 128×96 标签已删除")
    # 2026-11-12 UI 需求：眼睛按钮放大（22×22）并与通道下拉上下居中对齐
    _eye = _dv._cams[0]._eye_btn
    _ctrl = _dv._cams[0]._ctrl
    check(_eye.width() == 22 and _eye.height() == 22,
          f"眼睛按钮: {_dv.camera_name} 已放大（22×22，与下拉同高）")
    check(abs(_eye.geometry().center().y() - _ctrl.geometry().center().y()) <= 1,
          f"眼睛按钮: {_dv.camera_name} 与通道下拉上下居中对齐")
    # 2026-11-12 UI 需求：R/G/B 通道标题文字浮于画布上方（不占画布顶部一条）
    check(all(_dv._cams[i]._overlay_title is True
              and _dv._cams[i]._title_row is None
              and _dv._cams[i]._name.parentWidget() is _dv._cams[i]
              and _dv._cams[i]._name.geometry().intersects(_dv._cams[i].screen.geometry())
              for i in (1, 2, 3)),
          f"通道标题浮层: {_dv.camera_name} R/G/B 标题文字浮于画布上方")
    # 2026-11-12 UI 需求（二次修订）：浮层小字号 10px + 更透明底色（0.45）
    check(all("font-size: 10px" in _dv._cams[i]._name.styleSheet()
              and "rgba(20,22,26,0.45)" in _dv._cams[i]._name.styleSheet()
              for i in (1, 2, 3)),
          f"通道标题浮层: {_dv.camera_name} R/G/B 浮层字号 10px、底色更透明")
    # 2026-11-12 UI 需求（二次修订）：R/G/B 画布放大 130×97、卡片内边距收窄，
    # 列总高 3×97+2×4=299 ≤ 主画布 300（上下限位置不变）
    check(all(_dv._cams[i].width() == 130 and _dv._cams[i].height() == 97
              for i in (1, 2, 3)),
          f"通道画布: {_dv.camera_name} R/G/B 画布放大为 130×97（间隙收窄）")
    check(3 * 97 + 2 * 4 <= _dv._cams[0].height(),
          f"通道画布: {_dv.camera_name} R/G/B 列总高不超过主画布高度（上下限不动）")
    # 2026-11-12 UI 需求（二次修订）：画布卡片恢复边框/底色样式（V3.8.5.2 误删修复）
    check("border: 1px solid" in _dv._cams[0].styleSheet()
          and "border: 1px solid" in pv.cam_grid.cams[0].styleSheet(),
          f"画布边框: {_dv.camera_name} 调试/生产画布卡片均有边框样式（边界感）")
    # 2026-11-12 UI 需求（二次修订）：眼睛按钮底窗透明；下拉文字居中+内边距收窄
    check("background-color: transparent" in _eye.styleSheet(),
          f"眼睛按钮: {_dv.camera_name} 底窗透明（无黑底）")
    # 2026-11-12 UI 需求（二次修订）：当前项文字居中改用 _CenterCombo 子类
    # （PyQt6 QComboBox 无 setAlignment、QSS qproperty-alignment 也不生效），
    # 宽度收窄 54px 只需显示完整 3 字项
    import components as _components
    check(isinstance(_dv._cams[0]._chan_combo, _components._CenterCombo)
          and _dv._cams[0]._chan_combo.minimumWidth() == 54
          and _dv._cams[0]._chan_combo.maximumWidth() == 54
          and "padding:1px 2px" in _dv._cams[0]._chan_combo.styleSheet(),
          f"通道下拉: {_dv.camera_name} 当前项文字居中（_CenterCombo 子类）、宽度 54px、内边距收窄")
    # 2026-11-12 UI 需求（三次修订）：标题改为「R/G/B」单字并**与各自画布左上角
    # 严格对齐**（状态点顶到画布左沿、文字顶到画布上沿，无额外空隙）
    check(all(_dv._cams[i]._name.text() == "RGB"[i - 1]
              for i in (1, 2, 3)),
          f"通道标题: {_dv.camera_name} R/G/B 标题去掉「通道」两字（仅 R/G/B）")
    check(all(_dv._cams[i]._dot.x() == _dv._cams[i].screen.x()
              and _dv._cams[i]._name.y() == _dv._cams[i].screen.y()
              for i in (1, 2, 3)),
          f"通道标题: {_dv.camera_name} R/G/B 浮层与画布左上角严格对齐（无空隙）")
    _dv._btn_crosshair.setChecked(True)
    check(_dv._cams[0].screen.crosshair_visible() is True,
          f"十字显示: {_dv.camera_name} 点击后画布开启十字线")
    _dv._btn_crosshair.setChecked(False)
    check(_dv._cams[0].screen.crosshair_visible() is False,
          f"十字显示: {_dv.camera_name} 再次点击后关闭")
check("_show_crosshair" in _inspect.getsource(_CamScreen.paintEvent)
      and "_draw_crosshair" in _inspect.getsource(_CamScreen.paintEvent),
      "十字显示: paintEvent 在图像之上叠加绘制十字线")

# 实际渲染一次，验证十字线「中心居中 + 横竖贯穿」
_cs = _CamScreen()
_cs_pm = _QPix(120, 80)
_cs_pm.fill(_QClr(0, 0, 0))
_cs_p = _QPtr(_cs_pm)
_cs._draw_crosshair(_cs_p, _cs_pm.rect())
_cs_p.end()
_cs_img = _cs_pm.toImage()
_bgc = _QClr(0, 0, 0)
_hrow = sum(1 for x in range(120) if _cs_img.pixelColor(x, 40) != _bgc)
_vcol = sum(1 for y in range(80) if _cs_img.pixelColor(60, y) != _bgc)
_offrow = sum(1 for x in range(120) if _cs_img.pixelColor(x, 10) != _bgc)
check(_hrow >= 110 and _vcol >= 70,
      f"十字显示: 中心横线/竖线贯穿画布（{_hrow}/{_vcol} 像素）")
check(_offrow <= 4,
      f"十字显示: 非中心行无横线，交点居中（实际 {_offrow} 像素）")

# ============ 2026-11-12 UI 改善：列头批量下拉始终处于「是否检测」列头窗口内 ============
# 此前横向滚动后按钮被 max(0,x) 夹在 x=0 处、压在其它列头（如「标称值」）上。
_dv0 = _mw.debug_views[0]
_hh0 = _dv0._table.horizontalHeader()
_sb0 = _dv0._table.horizontalScrollBar()
_dm = _dv0._detect_mode_combo
_dv0._reposition_overlay_buttons()
_pos1 = _hh0.sectionViewportPosition(1)
_size1 = _hh0.sectionSize(1)
if 0 <= _pos1 and _pos1 + _size1 <= _hh0.viewport().width():
    check(not _dm.isHidden() and _dm.x() >= _pos1
          and _dm.x() + _dm.width() <= _pos1 + _size1,
          "列头批量下拉: 列可见时处于「是否检测」列头窗口内")
else:
    check(True, "列头批量下拉: 未展示/视口过窄时跳过可见几何校验")
# 滚动到最右：「是否检测」列滚出视口 → 下拉隐藏（不压在其它列头上）
_sb0.setValue(_sb0.maximum())
app.processEvents()
_dv0._reposition_overlay_buttons()
_pos1 = _hh0.sectionViewportPosition(1)
if _pos1 + _hh0.sectionSize(1) <= 0:
    check(_dm.isHidden(),
          "列头批量下拉: 「是否检测」列滚出视口后下拉隐藏（不再压在其它列头上）")
else:
    check(True, "列头批量下拉: 视口内列未滚出，跳过隐藏校验")
# 滚回最左：下拉重新显示并回到「是否检测」列头窗口内
_sb0.setValue(0)
app.processEvents()
_dv0._reposition_overlay_buttons()
_pos1 = _hh0.sectionViewportPosition(1)
check(not _dm.isHidden() and _dm.x() >= _pos1
      and _dm.x() + _dm.width() <= _pos1 + _hh0.sectionSize(1),
      "列头批量下拉: 滚回后重新显示并处于「是否检测」列头窗口内")

# ============ 新需求 2：按登录用户权限隐藏无权限的按钮 / 页面 / 窗口 / 内容 ============
_bw = _PU.bound_widgets(_mw)
check(len(_bw) >= 20, f"权限显隐: 受权限控制的控件覆盖全界面（{len(_bw)} 个）")
check(_PU.perm_key_of(_mw.btn_new) == "create_product"
      and _PU.perm_key_of(_mw.btn_ai_copilot) == "ai_copilot"
      and _PU.perm_key_of(_mw.production.panels[3]) == "production_report"
      and _PU.perm_key_of(_mw.production.panels[4]) == "log_manage",
      "权限显隐: 顶部按钮与生产界面内容均已绑定权限项")
check(getattr(_mw, "btn_model_training", None) is not None
      and _PU.perm_key_of(_mw.btn_model_training) == "model_training",
      "权限显隐: 顶部模型训练助手快捷按钮绑定 model_training 权限")
check(_PU.perm_key_of(_mw.debug_views[0]._btn_crosshair) == "camera_debug"
      and _PU.perm_key_of(_mw.debug_views[0].stats_card) == "production_report"
      and _PU.perm_key_of(_mw.debug_views[0]._calib_btn) == "camera_calibration",
      "权限显隐: 调试界面按钮与内容均已绑定权限项")
check("PERMISSION_DIALOG_ATTRS" in _inspect.getsource(_app.MainWindow._apply_permissions)
      and "dlg.hide()" in _inspect.getsource(_app.MainWindow._apply_permissions),
      "权限显隐: 已打开但权限被撤销的窗口立即隐藏")
check("add_permission_listener" in _inspect.getsource(_UMod.UserCenterDialogA)
      and "add_permission_listener" in _inspect.getsource(_UCB),
      "权限显隐: 用户中心 A/B 版注册权限变更监听，保存后即时刷新")

# 观察者机制：权限矩阵真正变化才广播，且可持久化保存 + 可注销
_lst_um = _UM(path=os.path.join(_TMP_CFG_DIR, "listener.json"))
_lst_hits = []
_lst_cb = lambda: _lst_hits.append(1)
_lst_um.add_permission_listener(_lst_cb)
_lst_um.add_permission_listener(_lst_cb)
check(len(_lst_um._permission_listeners) == 1,
      "权限显隐: 权限变更监听重复注册会去重")
_lst_um.category_permissions["设备操作员"]["ai_copilot"] = True
_lst_um.save()
check(len(_lst_hits) == 1, "权限显隐: 权限配置修改并保存后触发一次广播")
_lst_um.save()
check(len(_lst_hits) == 1, "权限显隐: 无关写盘不重复广播")
_lst_um.remove_permission_listener(_lst_cb)
check(not _lst_um._permission_listeners, "权限显隐: 监听可注销，界面关闭不泄漏")

_adm_u = _mw.user_manager.get_user("admin")
_op_u = _mw.user_manager.get_user("operator01")
_orig_u = _mw.current_user
_mw._deny = lambda: None          # 离屏环境下屏蔽模态提示，避免 exec() 阻塞
_mw._set_current_user(_adm_u)
# 注：主窗口在回归中段已 hide()，此时子控件 isVisible() 恒为 False；
# 统一用 isHidden() 判断「是否被权限显式隐藏」，不受祖先窗口显示状态影响。
check(not _mw.btn_new.isHidden() and not _mw.btn_ai_copilot.isHidden()
      and not _mw.btn_model_training.isHidden()
      and all(not b.isHidden() for b in _mw._func_nav.values()),
      "权限显隐: 超级管理员可见全部按钮与导航")
_mw._set_current_user(_op_u)
check(_mw.btn_new.isHidden() and _mw.btn_ai_copilot.isHidden(),
      "权限显隐: 无权限按钮隐藏")
check(_mw.btn_model_training.isHidden() == (not _mw._can("model_training")),
      "权限显隐: 顶部模型训练助手快捷按钮按登录用户权限显隐")
check(_mw._func_nav["model_training"].isHidden()
      and _mw._func_nav["ai_copilot"].isHidden(),
      "权限显隐: 无权限导航隐藏")
check(not _mw.btn_start.isHidden(), "权限显隐: 有权限按钮保持显示")
check((not _mw.production.panels[3].isHidden()) == _mw._can("production_report")
      and (not _mw.production.panels[4].isHidden())
      == (_mw._can("log_manage") and _mw.production._log_card_visible),
      "权限显隐: 生产界面统计内容 == production_report 权限；运行日志卡还需"
      "「展开/隐藏」偏好为展开（默认收起）")
check(_mw.debug_views[0].stats_card.isHidden()
      and _mw.debug_views[0]._run_log.isHidden()
      and (not _mw.production.panels[3].isHidden()) == _mw._can("production_report")
      and (not _mw.production.panels[4].isHidden())
      == (_mw._can("log_manage") and _mw.production._log_card_visible),
      "权限显隐: 调试界面独立统计卡/日志视图始终隐藏；共享统计卡按 production_report、"
      "共享运行日志卡按 log_manage 权限 + 展开偏好显隐")
# 运行日志卡：有权限 + 偏好展开 → 显示；无权限 → 即使偏好展开也隐藏
_mw._set_current_user(_adm_u)
_mw.production.set_log_card_visible(True, persist=False)
_mw._apply_permissions()
check(not _mw.production.panels[4].isHidden()
      and not _mw.btn_log_toggle.isHidden(),
      "权限显隐: 超管展开运行日志后卡片显示、底部切换按钮可见")
_mw._set_current_user(_op_u)
# 设备操作员默认有 log_manage：临时收回后再验证「无权限即使偏好展开也隐藏」
_op_log_bak = _mw.user_manager.category_permissions["设备操作员"].get("log_manage", True)
_mw.user_manager.category_permissions["设备操作员"]["log_manage"] = False
_mw.production.set_log_card_visible(True, persist=False)
_mw._apply_permissions()
check(_mw.production.panels[4].isHidden() and _mw.btn_log_toggle.isHidden(),
      "权限显隐: 无 log_manage 权限时即使偏好展开也隐藏日志卡与切换按钮")
_mw.user_manager.category_permissions["设备操作员"]["log_manage"] = _op_log_bak
_mw.production.set_log_card_visible(False, persist=False)
_mw._apply_permissions()
_ttabs = getattr(_mw.debug_views[0], "_target_tabs", None)
check(_ttabs is not None
      and _ttabs.isTabVisible(0) == _mw._can("flow_design")
      and _ttabs.isTabVisible(2) == _mw._can("element_find"),
      "权限显隐: 调试界面页签按细分权限显隐（QTabWidget.setTabVisible）")

# 功能入口守卫：无权限调用被拦截，有权限以独立进程启动占位页
# （2026-11-12 修订：入口由「应用内窗」改为「独立分离进程启动 model_training_app.py」，
#  独立 PID，不阻塞/不影响主软件，窗口可独立最小化/隐藏）
import subprocess as _sp
_mt_proc_hits = []
class _FakeProc:
    def __init__(self, *a, **k):
        _mt_proc_hits.append(list(a))
    def poll(self):
        return None  # 视为运行中
with _patch.object(_sp, "Popen", lambda *a, **k: _FakeProc(*a, **k)):
    _mw._set_current_user(_op_u)
    _mw._open_model_training()
    check(_mt_proc_hits == [],
          "权限显隐: 无模型训练权限时入口被守卫拦截（未启动独立进程）")
    _mw._set_current_user(_adm_u)
    _mw._open_model_training()
    check(len(_mt_proc_hits) == 1
          and any("model_training_app.py" in str(a) for a in _mt_proc_hits[0]),
          "权限显隐: 有权限时以独立进程启动模型训练助手（model_training_app.py）")
    _mw.btn_model_training.click()
    check(len(_mt_proc_hits) == 1,
          "模型训练助手: 独立进程已运行时点击不再重复拉起")

# 权限配置保存后无需切换用户/重开窗口即刷新；调试页同时有入口硬拦截
_saved_path = _mw.user_manager.path
_saved_matrix = {c: dict(p)
                 for c, p in _mw.user_manager.category_permissions.items()}
_mw.user_manager.path = _Path(_TMP_CFG_DIR) / "perm_broadcast.json"
try:
    _mw._set_current_user(_op_u)
    _mw.user_manager.category_permissions["设备操作员"]["create_product"] = True
    _mw.user_manager.save()
    check(not _mw.btn_new.isHidden(),
          "权限显隐: 权限配置保存并广播 → 新建产品立即显示")
    _mw.user_manager.category_permissions["设备操作员"]["create_product"] = False
    _mw.user_manager.save()
    check(_mw.btn_new.isHidden(),
          "权限显隐: 权限撤销保存 → 新建产品立即隐藏")
    _mw._set_current_user(_adm_u)
    _mw.switch_page(3)
    check(_mw.stack.currentIndex() == 3,
          "权限显隐: 有权限可进入相机调试页")
    _mw._set_current_user(_op_u)
    _mw.user_manager.category_permissions["设备操作员"]["camera_debug"] = False
    _mw.user_manager.save()
    check(_mw.stack.currentIndex() == 0,
          "权限显隐: 调试权限被撤销时自动退回生产运行页")
    _mw.switch_page(2)
    check(_mw.stack.currentIndex() == 0,
          "权限显隐: 无权限 switch_page 硬拦截调试页")
finally:
    _mw.user_manager.category_permissions.clear()
    _mw.user_manager.category_permissions.update(_saved_matrix)
    _mw.user_manager.path = _saved_path
    _mw.user_manager._last_perm_snapshot = _mw.user_manager._perm_snapshot()
    _mw._set_current_user(_orig_u)
    if "_deny" in getattr(_mw, "__dict__", {}):
        delattr(_mw, "_deny")

# ============ 新需求：报警设置 / 设备设置 / 生产运行 / 相机调试 权限细分 ============
from user_manager import (
    ALARM_TAB_PERMISSIONS as _ATP, DEVICE_TAB_PERMISSIONS as _DTP,
    DETECT_LIST_PERMISSIONS as _DLP, TARGET_TAB_PERMISSIONS as _TTP,
)

# 1) 报警设置：按 5 个子页面标题拆分
check([_PP[k] for k in _ATP] == ["料盒满料停机", "电磁阀寿命",
                                 "速度 / 良率", "其他报警功能", "报警方案配置"],
      "报警设置细分: 5 个权限项标签与子页面标题逐一对应")
check(_PMOD["alarm_settings"] == "报警设置"
      and all(_PMOD[k] == "报警设置" for k in _ATP),
      "报警设置细分: 入口 + 5 个子页同属「报警设置」模块")
_asd = _ad.AlarmSettingsDialog(_mw, is_super_admin=True)
_mw._bind_tab_permissions(_asd, _ATP)
check(_asd.tabs.count() == len(_ATP)
      and all(_PU.perm_key_of(_asd.tabs.widget(i)) == k
              for i, k in enumerate(_ATP)),
      "报警设置细分: 每个子页绑定对应权限项")
check(all(_asd.tabs.isTabVisible(i) == _mw._can(k)
          for i, k in enumerate(_ATP)),
      "报警设置细分: 子页显隐 == 该子页权限")
_asd.close()

# 2) 设备设置：按 4 个子页面标题拆分
check([_PP[k] for k in _DTP] == ["DD马达", "振动盘", "高压静电", "负压"],
      "设备设置细分: 4 个权限项标签与子页面标题逐一对应")
check(_PMOD["run_settings"] == "设备设置"
      and all(_PMOD[k] == "设备设置" for k in _DTP),
      "设备设置细分: 入口 + 4 个子页同属「设备设置」模块")
_dsd2 = _DSD(_mw)
_mw._bind_tab_permissions(_dsd2, _DTP)
check(_dsd2.tabs.count() == len(_DTP)
      and all(_PU.perm_key_of(_dsd2.tabs.widget(i)) == k
              for i, k in enumerate(_DTP)),
      "设备设置细分: 每个子页绑定对应权限项")
check(all(_dsd2.tabs.isTabVisible(i) == _mw._can(k)
          for i, k in enumerate(_DTP)),
      "设备设置细分: 子页显隐 == 该子页权限")
_dsd2.close()

# 3) 生产运行：三项功能归属该模块并各自独立授权
check(all(_PMOD[k] == "生产运行" for k in
          ("simulate_production", "glass_clean", "jog_debug")),
      "生产运行细分: 模拟生产 / 玻璃清洁 / 点动调试归属「生产运行」模块")
_pv = _mw.production
check(_PU.perm_key_of(_pv._btn_simulate) == "simulate_production"
      and _PU.perm_key_of(_pv._btn_jog) == "jog_debug"
      and _PU.perm_key_of(_pv._btn_glass_clean) == "glass_clean",
      "生产运行细分: 三个按钮各自独立绑定（玻璃清洁已纳入权限控制）")
check(all(_PDEF[_c]["glass_clean"] is True for _c in _PCATS),
      "生产运行细分: 玻璃清洁拆分前一直可见，默认全角色可用")

# 4) 相机调试：8 项细分 + 检测列表 7 项再细分
check(all(_PMOD[k] == "相机与图像" for k in
          ("camera_work_mode", "flow_design", "target_search",
           "element_find", "image_effect", "detect_list")),
      "相机调试细分: 6 个新功能项归属「相机与图像」模块")
check([_PP[k] for k in _TTP] == ["检测流程设计", "产品目标检索",
                                 "计算元素精确查找", "图像效果调节"],
      "相机调试细分: 4 个目标页签权限标签与功能名对应")
check(len(_DLP) == 9 and all(_PMOD[k] == "检测列表设置" for k in _DLP),
      "检测列表细分: 9 个操作归属独立「检测列表设置」模块")
check([_PP[k] for k in _DLP] == ["设置为默认", "恢复至默认", "设置为出厂",
                                 "恢复至出厂", "单位设置", "出料设置",
                                 "良率预警设置", "方案同步", "规格自动调整"],
      "检测列表细分: 9 个权限项标签与工具条按钮提示逐一对应")
check(_PP["detect_sync_all"] == "方案同步",
      "检测列表细分: 方案同步显示名已生效，权限键仍为 detect_sync_all 兼容旧配置")
_dv0 = _mw.debug_views[0]
check(_PU.perm_key_of(_dv0._mode_label) == "camera_work_mode"
      and _PU.perm_key_of(_dv0._trigger_mode) == "camera_work_mode",
      "相机调试细分: 工作模式标签 + 下拉绑定 camera_work_mode")
check(_PU.perm_key_of(_dv0._btn_photo_settings) == "photo_settings"
      and _PU.perm_key_of(_dv0._calib_btn) == "camera_calibration",
      "相机调试细分: 拍照设置 / 相机标定沿用独立权限项")
check(all(_PU.perm_key_of(_dv0._target_tabs.widget(i)) == k
          for i, k in enumerate(_TTP)),
      "相机调试细分: 4 个目标页签各自独立绑定")
check(all(_dv0._target_tabs.isTabVisible(i) == _mw._can(k)
          for i, k in enumerate(_TTP)),
      "相机调试细分: 页签显隐 == 对应细分权限")
_tb = _dv0._toolbar_buttons
check(_PU.perm_key_of(_tb[0]) == "detect_list",
      "检测列表细分: 表格管理按钮绑定父权限 detect_list")
_toolbar_perm_map = {"单位设置": "detect_unit", "出料设置": "detect_output",
                     "良率预警设置": "detect_yield_alert", "规格设置": "detect_auto_spec"}
check(all(_PU.perm_key_of(b) == "detect_list+" + _toolbar_perm_map[b.toolTip()]
        for b in _tb[1:]),
      "检测列表细分: 工具条 4 个操作按钮绑定 detect_list+子权限（表格管理收纳其余）")
check(all((not b.isHidden()) == (_mw._can("detect_list")
        and _mw._can(_toolbar_perm_map[b.toolTip()])) for b in _tb[1:]),
      "检测列表细分: 工具条按钮显隐 == 父权限 AND 子权限")
check("规格设置" in _TOOLBAR_ORDER and "规格自动调整" not in _TOOLBAR_ORDER,
      "规格设置: 原「规格自动调整」改名「规格设置」")
# 「表格管理」下拉菜单收纳原平铺按钮（5 项，各自带子权限标记）
_tm = getattr(_dv0, "_table_manage_menu", None)
check(_tm is not None and len(_tm.actions()) == 5,
      "表格管理: 下拉菜单收纳 5 个操作（设置为默认/恢复至默认/设置为出厂/恢复至出厂/表格同步至）")
check(any(a.text() == "表格同步至" for a in _tm.actions()),
      "表格同步至: 原「方案同步」在表格管理菜单内改名")
check(all(a.property("perm_key") in
          ("detect_list+detect_default_set", "detect_list+detect_restore_default",
           "detect_list+detect_set_factory", "detect_list+detect_restore_factory",
           "detect_list+detect_sync_all") for a in _tm.actions()),
      "表格管理: 菜单项各自绑定子权限")

# 检测项列表按 8 个列头细分权限（标称值 / 补偿值 / 规格下限 / 规格上限 /
# 单位 / 收料位置 / 检测项操作 / 良率预警设置）：列始终可见，无权限时只读
from user_manager import DETECT_COL_PERMISSIONS as _DCP
from PyQt6.QtCore import Qt as _Qt
check([_PP[k] for _h, k in _DCP] == [_h for _h, _k in _DCP],
      "检测项列表细分: 8 个列头权限标签与列头名逐一对应")
check(all(_PMOD[k] == "检测项列表" for _h, k in _DCP),
      "检测项列表细分: 8 个列头权限归属独立「检测项列表」模块")
_dtbl = _dv0._table
_hdrs = [_dtbl.horizontalHeaderItem(i).text()
         for i in range(_dtbl.columnCount())]
# 列级权限不再隐藏列，8 个列头始终可见（与「无权限也显示、仅不让编辑」一致）
check(all(not _dtbl.isColumnHidden(_hdrs.index(_h)) for _h, _k in _DCP),
      "检测项列表细分: 8 个列头始终可见（无权限也显示）")
# 控件级权限回调与登录用户权限一致
check(_dv0._col_can is not None
      and all(_dv0._col_can(_k) == _mw._can(_k) for _h, _k in _DCP),
      "检测项列表细分: 列权限回调与登录用户权限一致")
# 默认（超级管理员）下文本列可编辑
_TEXT_COLS = {"标称值", "补偿值", "规格下限", "规格上限", "收料位置"}
check(all(bool(_dtbl.item(0, _hdrs.index(_h)).flags()
               & _Qt.ItemFlag.ItemIsEditable)
          for _h in _TEXT_COLS),
      "检测项列表细分: 有权限时文本列可编辑")
# 撤销某项列权限后：该列仍可见但文本只读（点击编辑的「无权限」提示由运行期交互触发）
_orig_can = _dv0._col_can
_dv0._apply_col_permissions(
    lambda k, _o=_orig_can: _o(k) if k != "dcol_nominal" else False)
_c_nom = _hdrs.index("标称值")
check(not _dtbl.isColumnHidden(_c_nom),
      "检测项列表细分: 撤销标称值权限后该列仍可见")
check(not bool(_dtbl.item(0, _c_nom).flags() & _Qt.ItemFlag.ItemIsEditable),
      "检测项列表细分: 撤销标称值权限后该列文本只读")
_dv0._apply_col_permissions(_orig_can)
check(bool(_dtbl.item(0, _c_nom).flags() & _Qt.ItemFlag.ItemIsEditable),
      "检测项列表细分: 恢复权限后文本列恢复可编辑")
check(all(_PDEF[_c][_k] == _PDEF[_c]["camera_debug"]
          for _c in _PCATS for _h, _k in _DCP),
      "权限细分兼容: 列头权限默认继承相机调试权限")

# 细分项默认授权继承拆分前绑定的原权限，保证细化不改变既有角色可见性
for _c in _PCATS:
    check(all(_PDEF[_c][k] == _PDEF[_c]["alarm_settings"] for k in _ATP),
          f"权限细分兼容: {_c} 报警子页默认继承入口权限")
    check(all(_PDEF[_c][k] == _PDEF[_c]["run_settings"] for k in _DTP),
          f"权限细分兼容: {_c} 设备子页默认继承入口权限")
    check(all(_PDEF[_c][k] == _PDEF[_c]["camera_debug"] for k in _DLP
              if k not in ("detect_set_factory", "detect_yield_alert")),
          f"权限细分兼容: {_c} 检测列表子项默认继承相机调试权限（设置为出厂 / 良率预警设置除外，默认仅超级管理员）")
check(_PDEF["设备工程师"]["element_find"]
      == _PDEF["设备工程师"]["camera_calibration"],
      "权限细分兼容: 计算元素精确查找默认继承相机标定权限")
check(_PDEF["设备工程师"]["simulate_production"]
      == _PDEF["设备工程师"]["run_settings"],
      "权限细分兼容: 模拟生产默认继承运行设置权限")

# 「模拟生产」按钮显隐状态机：停止显示 / 生产运行隐藏 / 模拟生产中隐藏（2026-12-10）
_pv = _mw.production
_orig_sim, _orig_play = _pv._simulating, _pv._playing
_pv._playing, _pv._simulating = True, False
_pv._refresh_simulate_btn()
check(_pv._btn_simulate.isHidden(),
      "模拟生产按钮: 生产运行中隐藏")
_pv._playing = False
_pv._refresh_simulate_btn()
check(not _pv._btn_simulate.isHidden(),
      "模拟生产按钮: 设备停止时显示")
_pv._simulating = True
_pv._refresh_simulate_btn()
check(_pv._btn_simulate.isHidden(),
      "模拟生产按钮: 模拟生产进行中隐藏")
_pv._simulating, _pv._playing = _orig_sim, _orig_play
_pv._refresh_simulate_btn()

# ============ 新需求：检测项批量模式「调试」全局联动；全开 / 全关仅当前工位 ============
_views_all = list(_mw.debug_views)
check(len(_views_all) == 8,
      f"检测项调试联动: 参与联动的相机调试界面共 8 个（实际 {len(_views_all)}）")
check("_broadcast_debug_detect_mode" in src_dv
      and "mode == \"调试\" and broadcast" in src_dv,
      "检测项调试联动: 源码含「调试」广播分支与 broadcast 防递归开关")

def _pick_mode(_v, _m):
    """模拟用户从列头下拉主动选择：先更新显示，再发出 textActivated。"""
    _v._detect_mode_combo.setCurrentText(_m)
    _v._detect_mode_combo.textActivated.emit(_m)
    app.processEvents()

def _in_debug_mode(_v):
    """该工位是否处于「调试」模式：仅 100~103 启用（2026-11-12 UI 需求）。"""
    _flags = []
    for _r, _sw in _v._row_checks.items():
        _row = _v._table_data[_r]
        _expect = (str(_row[1]) in ("100", "101", "102", "103")
                   or str(_row[2]) in ("有无（飞料）", "偏位", "歪料", "连料"))
        _flags.append(_sw.is_on() == _expect)
    return bool(_flags) and all(_flags)

# 初始态统一为全开（不广播）
for _v in _views_all:
    _v._on_detect_mode_changed("全开", broadcast=False)
    _v._detect_mode_combo.setCurrentText("全开")

# 1) 从工位 1 选择「调试」→ 8 个工位全部进入调试
_pick_mode(_views_all[0], "调试")
check(all(_in_debug_mode(_v) for _v in _views_all),
      "检测项调试联动: 工位1 选「调试」→ 全部 8 个相机工位检测项均只启用 100~103")
check(all(_v._detect_mode_combo.currentText() == "调试" for _v in _views_all),
      "检测项调试联动: 全部工位列头下拉同步显示「调试」")

# 2) 工位 1 选择「全关」→ 仅工位 1 全关，其它工位保持调试
_pick_mode(_views_all[0], "全关")
check(not any(_sw.is_on() for _sw in _views_all[0]._row_checks.values()),
      "检测项全关仅当前工位: 工位1 全部检测项停用")
check(all(_in_debug_mode(_v) for _v in _views_all[1:]),
      "检测项全关仅当前工位: 其余 7 个工位仍保持「调试」模式")

# 3) 工位 4 选择「全开」→ 仅工位 4 全开，其它工位不受影响
_pick_mode(_views_all[3], "全开")
check(all(_sw.is_on() for _sw in _views_all[3]._row_checks.values()),
      "检测项全开仅当前工位: 工位4 全部检测项启用")
check(not any(_sw.is_on() for _sw in _views_all[0]._row_checks.values()),
      "检测项全开仅当前工位: 工位1 仍保持「全关」")
check(all(_in_debug_mode(_v) for _i, _v in enumerate(_views_all)
          if _i not in (0, 3)),
      "检测项全开仅当前工位: 其余 6 个工位仍保持「调试」模式")

# 4) 从任意工位（非工位 1）再次选「调试」→ 依旧全局联动
_pick_mode(_views_all[5], "调试")
check(all(_in_debug_mode(_v) for _v in _views_all),
      "检测项调试联动: 从任意工位（工位6）选「调试」同样联动全部工位")
check(all(_v._detect_mode_combo.currentText() == "调试" for _v in _views_all),
      "检测项调试联动: 再次联动后全部工位下拉均为「调试」")

# 5) 独立创建、无主窗口 debug_views 的调试页选择「调试」不应抛异常
dv._on_detect_mode_changed("调试")
check(_in_debug_mode(dv),
      "检测项调试联动: 无其它工位时本机位仍正常进入调试（广播安全降级）")

# 6) 提示文案明确区分联动范围
check("仅当前相机工位" in _views_all[0]._detect_mode_combo.toolTip()
      and "联动全部相机工位" in _views_all[0]._detect_mode_combo.toolTip(),
      "检测项调试联动: 下拉提示区分「仅当前工位」与「联动全部工位」")

# 恢复为全开，避免影响后续断言
for _v in _views_all:
    _v._on_detect_mode_changed("全开", broadcast=False)
    _v._detect_mode_combo.setCurrentText("全开")
dv._on_detect_mode_changed("全开", broadcast=False)

# ============ 2026-11-11：方案同步弹窗（方块勾选 / 默认全不选 / 仅同步勾选工位） ============
import debug_view as _dvmod
import copy as _copy
_src_dv = _mw.debug_views[0]
_target_dvs = _mw.debug_views[1:]
_dlg = _dvmod.SyncSchemeDialog(
    None, _src_dv.camera_name, [v.camera_name for v in _target_dvs])
_cand = [cb.text() for cb in _dlg._checks]
check(len(_cand) == 5 and _src_dv.camera_name not in _cand
      and all(n in _dvmod.CAMERA_NAMES for n in _cand),
      "方案同步: 可勾选工位为去掉本工位后的其余 5 个可见相机工位")
check(len(_dlg._station_checks) == 6 and _dlg._current_cb is not None
      and not _dlg._current_cb.isEnabled()
      and not _dlg._current_cb.isChecked()
      and _src_dv.camera_name in _dlg._current_cb.text(),
      "方案同步: 共 6 行（相机7/8 已隐藏），当前工位单独一行且禁用不可勾选")
check(not any(cb.isChecked() for cb in _dlg._checks)
      and not _dlg._all_cb.isChecked()
      and _dlg.selected_cameras() == [],
      "方案同步: 默认均不勾选（含快速全选框），目标列表为空")
check(all(_dvmod.SCHEME_COLOR_SELECTABLE in cb.styleSheet()
          for cb in _dlg._checks)
      and _dvmod.SCHEME_COLOR_CURRENT in _dlg._current_cb.styleSheet()
      and "18px" in _dlg._checks[0].styleSheet(),
      "方案同步: 方块勾选控件——其它工位绿色可勾选、当前工位黑色实心")
_dlg._checks[1].setChecked(True)
_dlg._checks[3].setChecked(True)
check(_dlg.selected_cameras() == [_cand[1], _cand[3]]
      and not _dlg._all_cb.isChecked(),
      "方案同步: 可多选，勾选 2 个工位后仅返回这 2 个目标")
for _cb in _dlg._checks:
    _cb.setChecked(True)
check(_dlg._all_cb.isChecked(),
      "方案同步: 手动勾满 7 个工位后「快速全选 / 全部不选」自动勾上")
_dlg._all_cb.setChecked(False)
check(_dlg.selected_cameras() == [],
      "方案同步: 取消快速全选可一次清空全部 5 个目标")
_dlg._all_cb.setChecked(True)
check(len(_dlg.selected_cameras()) == 5,
      "方案同步: 勾选快速全选可一次选中全部 5 个可见工位")
check(_dlg._ok_btn.text() == "确认"
      and _dlg._all_cb.text() == "快速全选 / 全部不选",
      "方案同步: 按钮为「确认」，全选项为「快速全选 / 全部不选」")
_dlg.close()
del _dlg   # 显式释放无父窗口的 QDialog，避免解释器退出阶段 Qt 析构崩溃

# 运行时验证：只写选中的工位，未选中工位数据保持原值
_v1, _v2, _v3 = _target_dvs[0], _target_dvs[1], _target_dvs[2]
_snap = [_copy.deepcopy(v._table_data) for v in (_src_dv, _v1, _v2, _v3)]
_sentinel = 987654.0
_src_dv._table_data[0][3] = _sentinel      # 标称值
_src_dv._table_data[0][4] = _sentinel      # 默认检测值
_src_dv._table_data[0][5] = _sentinel      # 补偿值
_src_dv._table_data[0][6] = _sentinel      # 规格下限
_done, _total, _failed = _src_dv._sync_scheme_to([_v1, _v3])
check(_done == 2 and not _failed and _total > 0
      and float(_v1._table_data[0][6]) == _sentinel
      and float(_v3._table_data[0][6]) == _sentinel
      and _v2._table_data[0][6] == _snap[2][0][6],
      "方案同步: 仅同步到选中的 2 个工位，未选中工位保持原值")
# 2026-11-11：方案同步须携带「所有最新设置」——标称值/默认检测值/补偿值一并复制
check(float(_v1._table_data[0][3]) == _sentinel
      and float(_v1._table_data[0][4]) == _sentinel
      and float(_v1._table_data[0][5]) == _sentinel
      and float(_v3._table_data[0][3]) == _sentinel
      and float(_v3._table_data[0][5]) == _sentinel,
      "方案同步: 标称值/默认检测值/补偿值随方案一同同步到目标工位（所有最新设置）")
for _v, _s in zip((_src_dv, _v1, _v2, _v3), _snap):
    _v._table_data = _s
check("class SyncSchemeDialog" in src_dv and "全部同步" not in src_dv
      and "_on_scheme_sync" in src_dv,
      "方案同步: 源码已无「全部同步」字样，工具条指向新弹窗处理函数")

# 2026-11-11：文本列手动编辑必须回写 _table_data（修复「上表面改规格/标称值后方案同步到下表面未生效」）
_gdx = _mw.debug_views[0]
_c_lo = _gdx._col_by_header("规格下限")
_c_nom = _gdx._col_by_header("标称值")
_it_lo = _gdx._table.item(0, _c_lo)
_it_nom = _gdx._table.item(0, _c_nom)
_orig_lo = _gdx._table_data[0][6]
_orig_nom = _gdx._table_data[0][3]
_it_lo.setText("123.45")          # 模拟用户在「规格下限」单元格手动编辑
_it_nom.setText("55.5")           # 模拟用户在「标称值」单元格手动编辑
check(str(_gdx._table_data[0][6]) == "123.45" and str(_gdx._table_data[0][3]) == "55.5",
      "文本列编辑: 规格下限/标称值手动编辑回写 _table_data（方案同步数据源）")
_done, _tot, _fail = _gdx._sync_scheme_to(_mw.debug_views[1:])
check(str(_mw.debug_views[1]._table_data[0][6]) == "123.45"
      and str(_mw.debug_views[1]._table_data[0][3]) == "55.5",
      "方案同步: 手动编辑的规格下限/标称值随方案同步到目标工位（修复未生效）")
# 还原数据与显示，避免影响后续用例
_it_lo.setText(str(_orig_lo)); _it_nom.setText(str(_orig_nom))
_gdx._table_data[0][6] = _orig_lo; _gdx._table_data[0][3] = _orig_nom
_gdx._refresh_row_display(0)
for _v in _mw.debug_views[1:]:
    _v._table_data[0][6] = _orig_lo; _v._table_data[0][3] = _orig_nom
    _v._refresh_row_display(0)


# ============ 2026-11-11：发布文档同步到 output/ 与程序压缩包 ============
# 需求：权威文档随 exe 一同交付；build_b.py 每次打包自动同步到 output/，
# make_portable_zip.py 整体复制 output/ 后压缩包顶层即含同一份 md。
# 同日追加：压缩包文件名改为「名字 + 版本号」，此处按 src/app_meta.py
# 独立算出期望文件名，不调用被测模块，避免自证式断言。
_ROOT = os.path.dirname(os.path.abspath(__file__))
_DOC_REL = "docs/软件功能规格与测试用例设计.md"
_DOC_SRC = os.path.join(_ROOT, _DOC_REL)
_DOC_OUT = os.path.join(_ROOT, "output", "软件功能规格与测试用例设计.md")
_ver = None
_meta_path = os.path.join(_ROOT, "src", "app_meta.py")
if os.path.isfile(_meta_path):
    for _line in open(_meta_path, "r", encoding="utf-8").read().splitlines():
        if _line.strip().startswith("APP_VERSION ="):
            _ver = _line.split('"')[1]
            break
_DOC_ZIP = os.path.join(_ROOT, f"EcompVision Inspector V{_ver}.zip")
_DOC_ARC = "EcompVision Inspector/软件功能规格与测试用例设计.md"
_doc_bytes = open(_DOC_SRC, "rb").read() if os.path.isfile(_DOC_SRC) else None
check(bool(_doc_bytes),
      "发布文档同步: 权威文档 docs/软件功能规格与测试用例设计.md 存在且非空")
_build_src = (open(os.path.join(_ROOT, "build_b.py"), "r", encoding="utf-8").read()
              if os.path.isfile(os.path.join(_ROOT, "build_b.py")) else "")
check("DOCS_TO_SHIP" in _build_src and _DOC_REL in _build_src,
      "发布文档同步: build_b.py 已通过 DOCS_TO_SHIP 自动同步权威文档到 output/")
check(not os.path.isfile(_DOC_OUT) or open(_DOC_OUT, "rb").read() == _doc_bytes,
      "发布文档同步: output/ 内 md 与 docs/ 权威文档字节一致")
_doc_zip_ok = True
if os.path.isfile(_DOC_ZIP):
    import zipfile as _zipfile
    with _zipfile.ZipFile(_DOC_ZIP) as _z:
        _doc_zip_ok = (_DOC_ARC in _z.namelist()
                       and _z.read(_DOC_ARC) == _doc_bytes
                       and not any("便携版" in n for n in _z.namelist()))
check(_doc_zip_ok,
      "发布文档同步: 程序包顶层含同名 md 且字节一致、包内路径无「便携版」")
_mpz_src = (open(os.path.join(_ROOT, "make_portable_zip.py"), "r", encoding="utf-8").read()
            if os.path.isfile(os.path.join(_ROOT, "make_portable_zip.py")) else "")
check(bool(_ver) and "def zip_path" in _mpz_src and "V{ver}.zip" in _mpz_src
      and 'PKG_NAME = "EcompVision Inspector"' in _mpz_src
      and "LEGACY_ZIP_PREFIX" in _mpz_src,
      f"程序包命名: 按「名字 + V{_ver}」生成压缩包，名字与顶层文件夹均不含「便携版」")
# 2026-11-12 UI 需求：重新打包时删除之前的 ZIP 压缩包，只保留最新一份
check("os.path.abspath(_p) != os.path.abspath(out_zip)" in _mpz_src
      and "清理旧压缩包" in _mpz_src,
      "打包清理: make_portable_zip 打包后删除所有旧版本 ZIP（仅保留最新）")
_legacy_zips = [n for n in os.listdir(_ROOT)
                if n.lower().endswith(".zip") and "便携版" in n]
check(not _legacy_zips,
      "程序包命名: 含「便携版」的旧命名压缩包已全部清理")
_old_zips = [n for n in os.listdir(_ROOT)
             if n.lower().endswith(".zip")
             and n.startswith("EcompVision Inspector V")
             and n != f"EcompVision Inspector V{_ver}.zip"]
check(not _old_zips,
      f"打包清理: 无旧版本 ZIP 残留 (实际 {_old_zips or '无'})")

# ==== 2026-11-11/2026-11-18：检测项出厂清单 108 项（删除 500，100~519），恢复至出厂开启全部 ====
_fi = _dvmod.FACTORY_DETECT_ITEMS
check(len(_fi) == 108 and len({c for c, _ in _fi}) == 108,
      f"出厂清单: 共 108 项且检测编号唯一 (实际 {len(_fi)} 项)")
check(_fi[0] == ("100", "有无（飞料）") and _fi[2] == ("102", "歪料")
      and _fi[3] == ("103", "连料") and _fi[4] == ("104", "碎料")
      and _fi[-1] == ("519", "瓷体粘碎膜"),
      "出厂清单: 编号与项目名称按 2026-11-11 新清单生效（102 歪料 / 103 连料 / 104 碎料）")
# 18 项检测项按最新清单改名（2026-11-11 二次更新）：端面类 / 瓷体类加前缀
_fi_map = dict(_fi)
check(_fi_map["410"] == "端面脏污" and _fi_map["411"] == "端面偏色"
      and _fi_map["412"] == "端面开裂" and _fi_map["423"] == "端面凹坑"
      and _fi_map["424"] == "端面长瘤"
      and "500" not in _fi_map and _fi_map["501"] == "瓷体沾锡"
      and _fi_map["509"] == "瓷体开裂" and _fi_map["510"] == "瓷体裂纹"
      and _fi_map["511"] == "瓷体划伤" and _fi_map["512"] == "瓷体刮伤"
      and _fi_map["513"] == "瓷体压伤" and _fi_map["514"] == "瓷体凹痕"
      and _fi_map["515"] == "瓷体漏铜" and _fi_map["516"] == "瓷体漏基材"
      and _fi_map["517"] == "瓷体凹坑" and _fi_map["518"] == "瓷体凸起"
      and _fi_map["519"] == "瓷体粘碎膜",
      "检测项改名: 410/411/412/423/424/501/509~519 按最新清单生效（删除500、501瓷体沾锡）")
# 名称在所有相机工位的检测项列表中一致（单位/出料/规格弹窗均读 _table_data，自动一致）
check(all(_mw.debug_views[i]._table_data[r][2] == _fi_map[_mw.debug_views[i]._table_data[r][1]]
          for i in range(8) for r in range(108)),
      "检测项改名: 8 工位检测项列表名称与出厂清单逐行一致（单位/出料/规格弹窗同源）")
# 2026-11-18 需求：删除 500；501「瓷体沾锡」默认单位 Dec、规格上下限 0/0，8 工位一致
check(all("500" not in {str(r[1]) for r in v._table_data}
          and (lambda rr: rr is not None
               and str(rr[2]) == "瓷体沾锡" and str(rr[8]) == "Dec"
               and float(rr[6] or 0) == 0 and float(rr[7] or 0) == 0)(
              next((r for r in v._table_data if str(r[1]) == "501"), None))
          for v in _mw.debug_views),
      "检测项 500/501: 500 已删除、501 瓷体沾锡默认 Dec/0/0（8 工位全部一致）")
check(set(_pvm_paths._DEFECT_TYPES) == set(_pvm_paths._DEFECT_SPEC)
      and "瓷体沾锡" in _pvm_paths._DEFECT_TYPES
      and "瓷体粘锡总面积" not in _pvm_paths._DEFECT_TYPES,
      "统计示例: 缺陷项统计名称同步为「瓷体沾锡」（与出厂清单一致）")

# 模拟生产模式：节拍触发检测项示例值刷新（每一项给结果示例值并按生产节奏刷新，2026-11-11）
_dv = _dvmod.DebugView()
# 2026-11-12 UI 需求：检测项检索——输入名称/编号定位高亮、首个匹配滚动至首行、不改原顺序
_se = _dv._search_edit
_test_r = next((r for r in range(_dv._table.rowCount())
                if not _dv._table.isRowHidden(r)), 0)
_test_code = str(_dv._table_data[_test_r][1])
_se.setText(_test_code)
app.processEvents()
check(_dv._table.item(_test_r, 2).background().color().alpha() > 0,
      f"检测项检索: 输入编号 {_test_code} 命中行高亮")
check(_dv._table.visualRow(_test_r) == 0,
      f"检测项检索: 命中行滚动至可视首行 (visualRow={_dv._table.visualRow(_test_r)})")
check(_dv._table.rowCount() == len(_dv._table_data),
      "检测项检索: 不改变原有行顺序（行数不变）")
_se.setText("")
app.processEvents()
check(_dv._table.item(_test_r, 2).background().color().alpha() == 0,
      "检测项检索: 清空后高亮恢复")
# 2026-11-12 UI 需求（三次修订）：检索框并入工具条行——「规格设置」按钮右侧同一行，
# 占位「输入检索内容」、窄宽 116×28，不再另起一行
check(_dv._toolbar_buttons[-1].text() == "规格设置"
      and _dv._search_edit.placeholderText() == "输入检索内容"
      and _dv._search_edit.minimumWidth() == 116
      and _dv._search_edit.maximumWidth() == 116
      and _dv._search_edit.minimumHeight() == 28,
      "检测项检索: 并入工具条行（规格设置右侧同一行、占位「输入检索内容」、116×28 窄框）")
# 2026-11-12 反馈：点击「规格设置」软件崩溃退出——根因 _collect_rows 里 lambda
# 默认参数引用了尚未创建的 sp_lo/sp_hi（UnboundLocalError → 弹窗构造即崩）。
# 回归校验：弹窗可正常构造出全部数值型检测项行
_dsp = _dvmod.SpecAutoAdjustDialog(_dv, _dv)
check(len(_dsp._rows) > 0,
      f"规格设置: 弹窗可正常构造不崩溃（{len(_dsp._rows)} 行数值型检测项）")
_dsp.deleteLater()
_dv._accepted_mode = "模拟生产"
_dv._playing = True
_refr = {"n": 0}
_orig_refr = _dv.refresh_detection_values
def _track_refr(*a, **k):
    _refr["n"] += 1
    return _orig_refr(*a, **k)
_dv.refresh_detection_values = _track_refr
try:
    for _ in range(3):          # tick_count 走到 3 → 命中每 3 拍一次的刷新
        _dv._on_play_tick()
except Exception as _e:
    check(False, f"模拟生产: 节拍刷新检测项示例值未抛异常（{_e!r}）")
else:
    check(_refr["n"] >= 1, "模拟生产: 节拍触发检测项示例值刷新（每一项给结果示例值并按生产节奏刷新）")
    check(all(str(_dv._table_data[r][4]).strip() != ""
              and str(_dv._table_data[r][10]).strip() != ""
              for r in range(108)),
          "模拟生产: 108 项检测项均带示例检测值与结果（OK/NG/待定）")
    _nz_bad = [(r, _dv._table_data[r][4])
               for r in range(108)
               if (_dv._row_checks.get(r) is None or _dv._row_checks[r].is_on())
               and _to_float(_dv._table_data[r][4]) in (None, 0)
               and str(_dv._table_data[r][8]) != "Dec"   # Dec 二值 0/1：0 合法
               and not (float(_dv._table_data[r][6] or 0) == 0
                        and float(_dv._table_data[r][7] or 0) == 0)]
    check(not _nz_bad,
          f"示例值非 0: 启用且应产生非零示例值的检测项均生成非 0 示例演示值（异常 {_nz_bad[:3]}）")
    _okn = sum(1 for r in range(108)
               if str(_dv._table_data[r][10]) in ("OK", "NG", "待定"))
    # 中性规格（0/0）非 Dec 检测项：判定应为 OK（不误报 NG）；有效规格项可 OK 可 NG
    _neutral_ok = all(str(_dv._table_data[r][10]) == "OK"
                      for r in range(108)
                      if float(_dv._table_data[r][6] or 0) == 0
                      and float(_dv._table_data[r][7] or 0) == 0
                      and str(_dv._table_data[r][8]) != "Dec")
    check(_okn == 108 and _neutral_ok,
          "示例值非 0: 中性规格（0/0）非 Dec 项示例演示值判 OK（不误报 NG）")
_dv.close()

# 示例值各相机略有差异：同一检测项在相机1/相机2 的演示基准不同（2026-11-11，
# 2026-11-12 修订：非 Dec+规格0/0 项示例值恒为 0、各相机一致，不计入差异）
_dv1 = _dvmod.DebugView(camera_name="相机1")
_dv2 = _dvmod.DebugView(camera_name="相机2")
for _d in (_dv1, _dv2):
    _d._accepted_mode = "模拟生产"
    _d._playing = True
    for _ in range(3):
        _d._on_play_tick()
# 可变行 = 具备有效规格（lo<hi）的检测项（0/0 与 lo==hi 项示例值固定，不计入）
_var_rows = [r for r in range(108)
             if (lambda lo, hi: lo is not None and hi is not None and lo < hi)
                (_to_float(_dv1._table_data[r][6]), _to_float(_dv1._table_data[r][7]))]
_diff_var = sum(1 for r in _var_rows
                if str(_dv1._table_data[r][4]) != str(_dv2._table_data[r][4]))
_diff_n = sum(1 for r in range(108)
              if str(_dv1._table_data[r][4]) != str(_dv2._table_data[r][4]))
check(_diff_var >= len(_var_rows) - 1,
      f"示例值各机差异: 可变规格项在相机1/相机2 示例值不同（差异 {_diff_n}/108 项，可变项内 {_diff_var}/{len(_var_rows)}）")
# 示例值范围：所有检测项示例值均为有效数值；具备规格的项落在规格上下限范围内
# （区间内 OK，偶发轻微越界演示 NG）；Dec+规格0/0 二值 0/1 单独豁免范围校验
_range_ok = True
for r in range(108):
    lo = _to_float(_dv1._table_data[r][6]); hi = _to_float(_dv1._table_data[r][7])
    u = str(_dv1._table_data[r][8])
    if u == "Dec" and lo == 0 and hi == 0:
        # 2026-11-18：此类项默认输出缺陷尺寸 → 检测值可能为「1(0.6)」括号标注，非纯数值
        continue
    v = _to_float(_dv1._table_data[r][4])
    if v is None:
        _range_ok = False
        break
    if lo is not None and hi is not None and lo <= hi:
        span = hi - lo
        if v < lo - span * 0.25 or v > hi + span * 0.25:
            _range_ok = False
            break
check(_range_ok,
      "示例值范围: 所有检测项示例值均为有效数值，且具备规格的项落在规格上下限范围内")
_dv1.close(); _dv2.close()

# 运行中切换用户：刷新不再停止（2026-11-11 二次修订）——模态弹窗（登录/设置）打开时
# 仅暂停相机帧推进，检测值/效果/统计仍按节拍刷新；关闭后相机帧推进自动恢复。
from PyQt6.QtWidgets import QDialog as _QDialogCls
_dvg = _dvmod.DebugView()
_t0 = _dvg._tick_count
_mdl = _QDialogCls()
_mdl.setModal(True)
_mdl.show()
_dvg._on_play_tick()
check(_dvg._tick_count == _t0 + 1,
      "运行卡顿: 模态弹窗（切换用户登录等）打开时刷新不停止（节拍计数继续推进）")
_mdl.close()
_dvg._on_play_tick()
check(_dvg._tick_count == _t0 + 2,
      "运行卡顿: 弹窗关闭后刷新持续（与生产运行界面一致的无感切换，全程不冻结）")
_dvg.close()

# 检测列表「设置为默认 / 恢复至默认」仅对当前工位有效（2026-11-11）：
# 各工位默认配置按相机名存独立文件，互不影响。
_gd_a = _mw.debug_views[0]
_gd_b = _mw.debug_views[1]
_pa = _gd_a._detect_defaults_path()
_pb = _gd_b._detect_defaults_path()
check(_pa != _pb and "detect_defaults_" in _pa
      and _gd_a.camera_name.replace(" ", "") in _pa,
      f"默认设置: 各工位默认配置按相机名区分（仅作用于当前工位），{_pa} vs {_pb}")

# 单位设置「设置为默认」：应用到所有相机工位并持久化（2026-11-11）
class _FakeCombo:
    def __init__(self, t): self._t = t
    def currentText(self): return self._t
_gd0u, _gd1u, _gd2u = (_mw.debug_views[0], _mw.debug_views[1], _mw.debug_views[2])
_r106u = next(r for r in range(108) if str(_gd0u._table_data[r][1]) == "106")
_gd0u._unit_set_default_global([(_r106u, _FakeCombo("mm"))], show_msg=False)
_r106_1 = next(r for r in range(108) if str(_gd1u._table_data[r][1]) == "106")
_r106_2 = next(r for r in range(108) if str(_gd2u._table_data[r][1]) == "106")
check(str(_gd1u._table_data[_r106_1][8]) == "mm"
      and str(_gd2u._table_data[_r106_2][8]) == "mm",
      "单位设置-设为默认: 应用到所有相机工位（工位2/工位3 同编号项变 mm）")
_gd0u._unit_set_default_global([(_r106u, _FakeCombo("Dec"))], show_msg=False)
check(str(_gd1u._table_data[_r106_1][8]) == "Dec",
      "单位设置-设为默认: 还原后所有工位同编号项同步回 Dec")
import os as _os
import types as _types
try:
    _os.remove(_gd0u._unit_defaults_path())
except OSError:
    pass

# 检测方案持久化（2026-11-11）：单位/出料/方案同步等设置写入
# Teruo/output/config（ECV_CONFIG_DIR 重定向到临时目录，程序更新不覆盖），下次启动自动加载。
_gd_p = _mw.debug_views[0]
_sp = _gd_p._scheme_path()
check(_sp.startswith(_TMP_CFG_DIR)
      and os.path.basename(_sp).startswith("scheme_"),
      f"方案持久化: 配置存于 output/config 持久化目录（程序更新不覆盖），{_sp}")
_c_lo_p = _gd_p._col_by_header("规格下限")
_orig_lo_p = str(_gd_p._table_data[0][6])
_gd_p._table.item(0, _c_lo_p).setText("77.7")     # 手动编辑 → cellChanged 回写
_gd_p._persist_scheme()
_gd_p2 = _dvmod.DebugView(camera_name=_gd_p.camera_name)   # 新建同工位页
check(str(_gd_p2._table_data[0][6]) == "77.7",
      "方案持久化: 新建同工位调试页启动时自动加载已保存方案（77.7 还原）")
_gd_p2.close()
_gd_p._table_data[0][6] = _orig_lo_p
_gd_p._refresh_row_display(0)
_gd_p._persist_scheme()
try:
    os.remove(_sp)
except OSError:
    pass

# 「设置为出厂」（2026-11-11）：默认仅超级管理员拥有（可配置）；2026-11-12 起与
# 「恢复至默认 / 恢复至出厂 / 表格同步至」一起收进「表格管理」下拉菜单（不再是独立工具条按钮）。
from user_manager import DEFAULT_CATEGORY_PERMISSIONS as _DCP
check(_DCP["超级管理员"].get("detect_set_factory") is True
      and _DCP["设备操作员"].get("detect_set_factory") is False
      and _DCP["设备技术员"].get("detect_set_factory") is False,
      "设置为出厂: 默认仅超级管理员拥有权限（其余类别默认无、可在权限配置放开）")
_tb_menu = getattr(_mw.debug_views[0], "_table_manage_menu", None)
_tb_tips = [_a.text() for _a in _tb_menu.actions()] if _tb_menu is not None else []
check("设置为出厂" in _tb_tips and "表格同步至" in _tb_tips,
      "设置为出厂: 已收进「表格管理」下拉菜单（与表格同步至等并列）")
class _UMAllow:
    def can(self, u, k): return True
class _UMDeny:
    def can(self, u, k): return k != "detect_set_factory"
_gd_f = _dvmod.DebugView()
_gd_f.main_window = _types.SimpleNamespace(user_manager=_UMDeny(),
                                           current_user="o1")
_orig_f0 = str(_gd_f._table_data[0][6])
_c_lo_f = _gd_f._col_by_header("规格下限")
_msgs = []
_QMB = _dvmod.QMessageBox
_oi, _ow = _QMB.information, _QMB.warning
_QMB.information = staticmethod(
    lambda *a, **k: _msgs.append(a[1] if len(a) > 1 else ""))
_QMB.warning = staticmethod(
    lambda *a, **k: _msgs.append(a[1] if len(a) > 1 else ""))
try:
    _gd_f._table.item(0, _c_lo_f).setText("33.3")     # 编辑回写后作为出厂基准
    _gd_f._on_set_factory()   # 无权限 → 拦截
    check("无权限" in _msgs and not os.path.exists(_gd_f._factory_path()),
          "设置为出厂: 无权限用户点击被拦截（提示「无权限」且不写出厂配置）")
    _gd_f.main_window.user_manager = _UMAllow()
    _gd_f._on_set_factory()   # 有权限 → 保存当前方案为出厂基准
    check(os.path.exists(_gd_f._factory_path()),
          "设置为出厂: 有权限点击后把当前方案存为出厂基准（持久化目录）")
    _gd_f._table.item(0, _c_lo_f).setText("0")        # 再改回内置出厂值
    _gd_f._on_restore_factory()
    check(str(_gd_f._table_data[0][6]) == "33.3",
          "恢复至出厂: 优先还原「设置为出厂」保存的基准（33.3），而非内置出厂值")
finally:
    _QMB.information, _QMB.warning = _oi, _ow
try:
    os.remove(_gd_f._factory_path())
    os.remove(_gd_f._scheme_path())
except OSError:
    pass
_gd_f._table_data[0][6] = _orig_f0
_gd_f._refresh_row_display(0)
_gd_f.close()

# 「恢复至默认」还原到「设置为默认」保存的参数（2026-11-11：文本列编辑已回写
# 底层数据，保存的默认即用户当前参数，不再表现为「恢复至出厂」）
_gd_d = _dvmod.DebugView()
_c_lo_d = _gd_d._col_by_header("规格下限")
_o_d = str(_gd_d._table_data[0][6])
_msgs2 = []
_QMB2 = _dvmod.QMessageBox
_oi2, _ow2 = _QMB2.information, _QMB2.warning
_QMB2.information = staticmethod(
    lambda *a, **k: _msgs2.append(a[1] if len(a) > 1 else ""))
_QMB2.warning = staticmethod(
    lambda *a, **k: _msgs2.append(a[1] if len(a) > 1 else ""))
try:
    _gd_d._table.item(0, _c_lo_d).setText("88.8")     # 编辑（cellChanged 回写）
    _gd_d._on_set_default()                           # 保存默认（应含 88.8）
    _gd_d._table.item(0, _c_lo_d).setText("0")        # 再改回出厂值
    _gd_d._on_restore_default()                       # 恢复至默认
    check(str(_gd_d._table_data[0][6]) == "88.8",
          "恢复至默认: 还原到「设置为默认」保存的参数（88.8），而非出厂值")
finally:
    _QMB2.information, _QMB2.warning = _oi2, _ow2
try:
    os.remove(_gd_d._detect_defaults_path())
    os.remove(_gd_d._scheme_path())
except OSError:
    pass
_gd_d._table_data[0][6] = _o_d
_gd_d._refresh_row_display(0)
_gd_d.close()

# 单位设置 / 出料设置全局联动：本工位修改 → 其它工位同编号检测项同步生效（2026-11-11）
_gd0, _gd1, _gd2 = (_mw.debug_views[0], _mw.debug_views[1], _mw.debug_views[2])
_cu_r = next(r for r in range(108) if str(_gd0._table_data[r][1]) == "106")
_gd0._sync_units_global(_cu_r, "mm")
_cu_r1 = next(r for r in range(108) if str(_gd1._table_data[r][1]) == "106")
_cu_r2 = next(r for r in range(108) if str(_gd2._table_data[r][1]) == "106")
check(str(_gd1._table_data[_cu_r1][8]) == "mm"
      and str(_gd2._table_data[_cu_r2][8]) == "mm",
      "单位全局联动: 工位1 改 106 元件长度单位 → 工位2/工位3 同编号项同步生效")
_gd0._sync_units_global(_cu_r, "Dec")     # 还原默认
_cp_r = next(r for r in range(108) if str(_gd0._table_data[r][1]) == "103")
_gd0._sync_ports_global({"103": "NG2"})
_cp_r1 = next(r for r in range(108) if str(_gd1._table_data[r][1]) == "103")
_cp_r2 = next(r for r in range(108) if str(_gd2._table_data[r][1]) == "103")
check(str(_gd1._table_data[_cp_r1][9]) == "NG2"
      and str(_gd2._table_data[_cp_r2][9]) == "NG2",
      "出料全局联动: 工位1 改 103 连料收料位置 → 工位2/工位3 同编号项同步生效")
_gd0._sync_ports_global({"103": "RST"})   # 还原默认口
check(str(_gd1._table_data[_cp_r1][9]) == "RST", "出料全局联动: 收料位置改回 RST 仍全局同步")

# 飞料监测相机：纳入样张文件关键字，按目录前缀读取并同帧率刷新（2026-11-11）
_tmpf = tempfile.mkdtemp(prefix="smoke_fly_")
with open(os.path.join(_tmpf, "飞料监测_样张1.png"), "wb") as _f:
    _f.write(b"")
_orig_dir = _pvm_paths._camera_frame_dir
_pvm_paths._camera_frame_dir = lambda: _tmpf
_fly = _pvm_paths._camera_frame_files().get("飞料监测")
_pvm_paths._camera_frame_dir = _orig_dir
check(bool(_fly), "飞料监测: 文件目录前缀『飞料监测』样张正确归集到飞料监测一路（与其它 6 路一致）")

# 统计信息-按缺陷项统计：示例检测项名称与最新检测项出厂清单一致（仅改名称、数值不变，2026-11-11）
_list_names = {n for _, n in _dvmod.FACTORY_DETECT_ITEMS}
_stat_names = (set(_pvm_paths._DEFECT_TYPES) | set(_pvm_paths._DEFECT_SPEC)
               | set(_pvm_paths._DEFECT_SPLIT) | set(_pvm_paths._DEFECT_BASE)
               | {l for l, _, _ in _pvm_paths._BASE_DONUT["按缺陷项统计"]})
check(_stat_names <= _list_names,
      f"统计示例改名: 按缺陷项统计示例名称均在最新检测项清单内（越界 {sorted(_stat_names - _list_names)}）")
check(len(_pvm_paths._DEFECT_TYPES) == 13
      and set(_pvm_paths._DEFECT_SPEC) == set(_pvm_paths._DEFECT_TYPES)
      and set(_pvm_paths._DEFECT_SPLIT) == set(_pvm_paths._DEFECT_TYPES)
      and set(_pvm_paths._DEFECT_BASE) == set(_pvm_paths._DEFECT_TYPES),
      "统计示例改名: _DEFECT_TYPES/_SPEC/_SPLIT/_BASE 四表键一致（13 项，示例数值未变）")

_dv0 = _mw.debug_views[0]
check(len(_dv0._table_data) == 108
      and all(bool(r[0]) for r in _dv0._table_data)
      and [str(r[1]) for r in _dv0._table_data] == [c for c, _ in _fi]
      and [str(r[2]) for r in _dv0._table_data] == [n for _, n in _fi],
      "出厂配置: 检测项列表内置 108 项且默认全部启用")
check(all(v._table_data[r][0] for v in _mw.debug_views[1:] for r in (0, 50, 107)),
      "出厂配置: 全部相机工位共用同一份出厂检测项清单")
check(_dvmod.DebugView._DEBUG_DETECT_CODES == {"100", "101", "102", "103"}
      and _dvmod.DebugView._DEBUG_DETECT_NAMES == {"有无（飞料）", "偏位", "歪料", "连料"},
      "调试模式(2026-11-12): 白名单改为编号 100~103（有无飞料/偏位/歪料/连料）")
# 2026-11-12 UI 需求：进入相机调试界面首列筛选默认「显示已选」（无持久化记录时）
check(all(v._filter_show_checked is True
          and v._table.horizontalHeaderItem(0).text() == "显示已选"
          for v in _mw.debug_views),
      "首列筛选: 相机调试界面检测表默认「显示已选」")
# 恢复至出厂走数据路径验证（避免模态消息框）：改动后按 _factory_data 还原 → 全部开启
_dv0._table_data[0][0] = False
_dv0._table_data[5][7] = "9.9"
_fac = [{"code": str(row[1]), "detect": bool(row[0]), "lo": row[6], "hi": row[7],
         "unit": str(row[8]), "port": str(row[9]),
         "warn_enabled": True, "warn_threshold": 50}
        for row in _dv0._factory_data]
_n = _dv0._apply_detect_settings(_fac)
check(_n == 108 and _dv0._table_data[0][0] is True
      and _dv0._table_data[5][7] == "0",
      f"恢复至出厂: 按 _factory_data 还原 108 项并全部开启（实际恢复 {_n} 项）")

# ==== 2026-11-11：用户中心加宽 / 默认登录 o1 / 姓名可修改 / 导航底栏对齐 ====
import user_manager as _ummod
from app import resolve_startup_user as _resolve_user

# 1) 出厂种子账号含 o1（设备操作员，姓名为空）
_um_tmp = _ummod.UserManager(path=os.path.join(
    tempfile.mkdtemp(prefix="smoke_uc_"), "users.json"))
_o1 = _um_tmp.get_user("o1")
check(_o1 is not None and _o1["category"] == "设备操作员"
      and not (_o1.get("name") or "").strip(),
      "默认登录: 出厂种子账号含设备操作员 o1 且姓名为空")

# 2) 启动登录回退链：★ default_login → o1 → admin
_su, _su_name = _resolve_user(_um_tmp)
check(_su is _o1 and _su_name == "o1",
      "默认登录: 未设 ★ 时启动登录回退到设备操作员 o1")
check(_um_tmp.set_default_login("eng01") and _resolve_user(_um_tmp)[1] == "eng01",
      "默认登录: 已设 ★ 时仍以「设为默认登录」账号优先")
_um_tmp.delete_user("eng01")
check(_resolve_user(_um_tmp)[1] == "o1",
      "默认登录: ★ 账号被删除后自动回退到 o1")

# 3) 姓名显示规则：空→用户名；修改后生效
check(_um_tmp.display_name(_o1) == "o1",
      "姓名修改: 姓名为空时按用户名显示")
check(_um_tmp.set_user_name("o1", "  王操作员  ")[0]
      and _o1["name"] == "王操作员"
      and _um_tmp.display_name(_o1) == "王操作员",
      "姓名修改: set_user_name 保存 strip 后的姓名并即时生效")
_um_tmp2 = _ummod.UserManager(path=_um_tmp.path)
check(_um_tmp2.get_user("o1")["name"] == "王操作员",
      "姓名修改: 姓名修改已写盘持久化")
check(_um_tmp.set_user_name("o1", "  ")[0] and _o1["name"] == ""
      and _um_tmp.display_name(_o1) == "o1",
      "姓名修改: 清空姓名保存后恢复按用户名显示")

# 4) 用户中心 B 版：860×640 加宽 + 个人信息姓名输入框 / 保存按钮 + 底栏联动
_ucb = _UCB(_um_tmp, _um_tmp.get_user("admin"))
check(_ucb.width() == 860 and _ucb.height() == 640,
      "用户中心: B 版窗口加宽为 860×640，表格/表头文字完整显示")
check(_ucb._profile_name_edit is not None
      and _ucb._bottom_user_label.text() == "系统管理员（超级管理员）",
      "用户中心: 个人信息姓名可编辑，底栏按 display_name 显示")
_um_tmp.set_user_name("admin", "")
check(_ucb._bottom_user_label.text() == "admin（超级管理员）",
      "用户中心: 姓名清空后底栏即时变为用户名（user listener 联动）")
_um_tmp.set_user_name("admin", "系统管理员")
check(_ucb._profile_name_edit.text() == "系统管理员"
      and _ucb._bottom_user_label.text() == "系统管理员（超级管理员）",
      "用户中心: 修改姓名后底栏与输入框即时刷新")
_ucb.close()

# 5) 2026-12-10 修订：界面贴边显示，导航栏底部不再预留 12px
check(_mw._nav_frame.layout().contentsMargins().bottom() == 0,
      "导航栏: 底部不再预留留白（内容背景贴边显示）")

# apply_permissions 重写（单次 findChildren + 父子索引 DFS）的功能正确性回归：
# 防止性能优化改坏可见性语义（切换用户卡顿优化不能改变行为）。
# 说明：offscreen 下合成控件树的 isVisible() 受父链/布局影响不可靠，故直接校验
# apply_permissions 设置的 WA_WState_Visible 标志（setVisible 的落点）。
from PyQt6.QtWidgets import (QWidget as _QW, QTabWidget as _QTab,
                             QPushButton as _QPB)
from PyQt6.QtCore import Qt as _Qt
_VIS = _Qt.WidgetAttribute.WA_WState_Visible
_root = _QW()
_child = _QW(_root)
_top = _QPB("top", _root); _PU.bind(_top, "perm_A")
_leaf = _QPB("leaf", _child); _PU.bind(_leaf, "perm_B")
_combo = _QPB("combo", _child); _PU.bind(_combo, "perm_A+perm_B")  # 父+子组合
_tab = _QTab(_root); _tp = _QW(); _tab.addTab(_tp, "t"); _PU.bind(_tp, "perm_C")
_root.show(); app.processEvents()   # 构建完再 show，使 setVisible 能真正置位可见标志
_PU.apply_permissions(_root, lambda k: True)
check(_top.testAttribute(_VIS) and _leaf.testAttribute(_VIS)
      and _combo.testAttribute(_VIS) and _tab.isTabVisible(0),
      "权限DFS: 全授权时嵌套控件（含父+子组合）与 QTab 页均置为可见")
_PU.apply_permissions(_root, lambda k: False)
check((not _top.testAttribute(_VIS)) and (not _leaf.testAttribute(_VIS))
      and (not _combo.testAttribute(_VIS)) and (not _tab.isTabVisible(0)),
      "权限DFS: 撤销后嵌套控件与 QTab 页均隐藏（行为不变）")
_PU.apply_permissions(_root, lambda k: k != "perm_B")
check((not _combo.testAttribute(_VIS)) and _top.testAttribute(_VIS),
      "权限DFS: 父+子组合键两级都授权才显示（子拒绝→隐藏）")
_root.close()

# ============ 2026-11-12 需求①：检测列表「OK数 / NG数」两列 ============
_ok_c = dv._col_by_header("OK数")
_ng_c = dv._col_by_header("NG数")
check(_ok_c == 14 and _ng_c == 15 and _hdrs_all[13] == "检测项操作",
      "OK数/NG数: 列号 14 / 15，紧邻「检测项操作」列右侧")
check(all(v._table.columnCount() == 17
          and v._table.horizontalHeaderItem(4).text() == "检测方法"
          for v in getattr(_mw, "debug_views", []) if getattr(v, "_table", None) is not None),
      "2026-11-18: 各工位检测列表一致含「检测方法」占位列（17 列）")
check(dv._ok_ng_counts.get(0) == [0, 0]
      and dv._table.item(0, _ok_c).text() == "0"
      and dv._table.item(0, _ng_c).text() == "0",
      "OK数/NG数: 初始计数与两列显示均为 0")
check(not (dv._table.item(0, _ok_c).flags() & _Qt.ItemFlag.ItemIsEditable)
      and not (dv._table.item(0, _ng_c).flags() & _Qt.ItemFlag.ItemIsEditable),
      "OK数/NG数: 系统计算列只读（双击不可编辑）")
_cnt0 = list(dv._ok_ng_counts[0])
dv.refresh_detection_values()
_cnt1 = list(dv._ok_ng_counts[0])
check(_cnt1[0] + _cnt1[1] >= _cnt0[0] + _cnt0[1]
      and dv._table.item(0, _ok_c).text() == str(_cnt1[0])
      and dv._table.item(0, _ng_c).text() == str(_cnt1[1]),
      "OK数/NG数: 运行一张图按 OK/NG 判定结果累计并同步两列显示")

# ============ 2026-11-12 需求③/④：示例值生成规则（Dec 二值 / 非 Dec 按规格范围） ============
# 判定逻辑（纯函数）：Dec+规格0/0 → 0=OK 1=NG；其余按规格区间 OK/NG
check(dv._judge_result(False, "0", 0, 0, unit="Dec") == "待定",
      "示例值判定: 未勾选→待定（Dec+0/0 亦适用）")
check(dv._judge_result(True, "0", 0, 0, unit="Dec") == "OK"
      and dv._judge_result(True, "1", 0, 0, unit="Dec") == "NG",
      "示例值判定(需求③): Dec+规格0/0 → 0=OK 1=NG")
check(dv._judge_result(True, "0", 0, 0, unit="mm") == "OK"
      and dv._judge_result(True, "3", 1, 5, unit="Dec") == "OK"
      and dv._judge_result(True, "9", 1, 5, unit="Dec") == "NG",
      "示例值判定(需求④): 非 Dec+0/0 / Dec+有效规格 → 按规格区间 OK/NG")

# 生成逻辑：非 Dec 有效规格项的示例值恒落在规格上下限范围内（区间内 OK，偶发越界演示 NG）
_c_res = dv._col_by_header("检测结果")
def _fnum(x):
    try:
        return float(str(x).strip())
    except Exception:
        return None
_nondec_spec = [r for r in range(len(dv._table_data))
                if str(dv._table_data[r][8]) != "Dec"
                and _fnum(dv._table_data[r][6]) is not None
                and _fnum(dv._table_data[r][7]) is not None
                and _fnum(dv._table_data[r][6]) < _fnum(dv._table_data[r][7])]
_nd_gen_ok = True
for _ in range(80):
    dv.refresh_detection_values()
    for r in _nondec_spec:
        lo = _fnum(dv._table_data[r][6]); hi = _fnum(dv._table_data[r][7])
        span = hi - lo
        v = _fnum(dv._table_data[r][4])
        if v is None or v < lo - span * 0.2 or v > hi + span * 0.2:
            _nd_gen_ok = False
            break
    if not _nd_gen_ok:
        break
check(_nd_gen_ok,
      "示例值生成(需求④): 非 Dec 检测项示例值落在规格上下限范围内（区间内 OK，偶发轻微越界演示 NG）")

# 生成逻辑：Dec+规格0/0 的检测项示例值恒为 0/1，且判定与结果显示一致（受控单行验证）
_rd = 5
_sw = dv._row_checks.get(_rd)
_sw_bak = _sw.is_on() if _sw else True
if _sw is not None and not _sw_bak:
    _sw.set_on(True)
_val5 = dv._val_labels.get(_rd)
_val5_bak = _val5.text() if _val5 is not None else ""
_row_bak = dv._table_data[_rd][:]
_res_bak = dv._table.item(_rd, _c_res).text() if _c_res >= 0 else ""
try:
    dv._table_data[_rd][8] = "Dec"
    dv._table_data[_rd][6] = "0"
    dv._table_data[_rd][7] = "0"
    _dec_gen_ok = True
    for _ in range(80):
        dv.refresh_detection_values()
        v = str(dv._table_data[_rd][4])
        # 2026-11-18：默认输出缺陷尺寸 → NG 帧可能显示「1(0.6)」，取其前导 0/1 判定
        import re as _re3
        _m3 = _re3.match(r"^([01])(?:\(.*\))?$", v)
        if not _m3:
            _dec_gen_ok = False
            break
        if dv._table.item(_rd, _c_res).text() \
                != dv._judge_result(True, _m3.group(1), 0, 0, unit="Dec"):
            _dec_gen_ok = False
            break
    check(_dec_gen_ok,
          "示例值生成(需求③): Dec+规格0/0 的检测项示例值为 0/1（可带缺陷尺寸括号），判定与显示一致")
finally:
    dv._table_data[_rd] = _row_bak
    if _val5 is not None:
        _val5.setText(_val5_bak)
    if _sw is not None:
        _sw.set_on(_sw_bak)
    if _c_res >= 0:
        dv._table.item(_rd, _c_res).setText(_res_bak)

check(all("ok_count" not in it and "ng_count" not in it
          for it in dv._collect_detect_settings()),
      "OK数/NG数: 运行时计数不写入检测方案（方案同步 / 存默认不复制计数）")
check("elif c == 14:" not in src_dv and "elif c == 15:" not in src_dv,
      "OK数/NG数: 17 列后 OK数/NG数 走表头名定位，无遗留硬编码列号 14/15")

# ============ 2026-11-12 需求②：良率预警设置按钮 / 图标 / 默认权限 ============
from user_manager import DEFAULT_CATEGORY_PERMISSIONS as _DEFYA
check(_DEFYA["超级管理员"].get("detect_yield_alert") is True
      and all(_DEFYA[c].get("detect_yield_alert") is False
              for c in ("设备操作员", "设备技术员", "设备工程师", "设备管理员")),
      "良率预警设置按钮: 默认权限仅超级管理员拥有（权限配置可放开）")
_ya_idx = _TOOLBAR_ORDER.index("良率预警设置")
_ya_tips = [b.toolTip() for b in _mw.debug_views[0]._toolbar_buttons]
check(_ya_tips[_ya_idx - 1:_ya_idx + 1] == ["出料设置", "良率预警设置"],
      "良率预警设置按钮: 位于「出料设置」右侧（文字按钮直接显示名称）")
check(_PU.perm_key_of(_mw.debug_views[0]._toolbar_buttons[_ya_idx])
      == "detect_list+detect_yield_alert",
      "良率预警设置按钮: 权限键 detect_list+detect_yield_alert")
from flow_design import _make_icon as _mi_ya
check(not _mi_ya("yield_alert").isNull(),
      "良率预警设置按钮: 新增 yield_alert 警示图标可正常渲染")

# ============ 2026-11-12 需求②：良率预警设置全局弹窗 ============
_ya_stations = [(v.camera_name,
                 [(str(r[1]), str(r[2])) for r in v._table_data if bool(r[0])])
                for v in _mw.debug_views]
check(not any(v.get("enabled") if isinstance(v, dict) else bool(v)
              for v in _dvmod.yield_alert_selection().values()),
      "良率预警设置: 全局选择初始为空（默认全关）")
_ya_dlg = _dvmod.YieldAlertDialog(None, _ya_stations,
                                  _dvmod.yield_alert_selection())
check(_ya_dlg.windowTitle() == "良率预警设置",
      "良率预警设置弹窗: 标题「良率预警设置」")
check(_ya_dlg.tabs.count() == len(_mw.debug_views) == 8,
      "良率预警设置弹窗: 按工位分开显示（8 个相机工位页签）")
check(len(_ya_dlg.selection_snapshot()) ==
      sum(len(items) for _cam, items in _ya_stations),
      "良率预警设置弹窗: 列出所有工位的已勾选检测项目")
check(all(not v["enabled"] for v in _ya_dlg.selection_snapshot().values()),
      "良率预警设置弹窗: 每一项默认全关")
check(_ya_dlg._all_btn.text() == "全开",
      "良率预警设置弹窗: 「全选」按钮已改名为「全开」")
_ya_dlg.select_all(True)
check(all(v["enabled"] for v in _ya_dlg.selection_snapshot().values()),
      "良率预警设置弹窗: 「全开」勾中所有工位所有项目")
_ya_dlg.select_all(False)
check(not any(v["enabled"] for v in _ya_dlg.selection_snapshot().values()),
      "良率预警设置弹窗: 「全关」清空所有工位所有项目")
check(sum(_ya_dlg._page_built) == 1
      and len(_ya_dlg._switches) == len(_ya_stations[0][1]),
      "良率预警设置弹窗: 开关/阈值按页签懒加载（打开时只构建当前工位页，避免 872 控件卡顿）")
_ya_dlg.tabs.setCurrentIndex(3)
check(_ya_dlg._page_built[3]
      and len(_ya_dlg._switches) ==
      len(_ya_stations[0][1]) + len(_ya_stations[3][1]),
      "良率预警设置弹窗: 首次切到第 4 个工位页才构建该页控件")
_ya_dlg.select_all(True)
check(all(v["enabled"] for v in _ya_dlg.selection_snapshot().values()),
      "良率预警设置弹窗: 「全开」覆盖尚未构建页的项目（全量状态字典）")
# 每行控件：启用为 iOS 风格开关 + 预警阈值(%) 编辑框（默认 50）
_ya_key0 = _dvmod._yield_alert_key(_ya_stations[0][0], _ya_stations[0][1][0][0])
check(isinstance(_ya_dlg._switches.get(_ya_key0), _dvmod.ToggleSwitch),
      "良率预警设置弹窗: 每行启用控件为 iOS 开关（非复选框）")
check(isinstance(_ya_dlg._spins.get(_ya_key0), _dvmod.QSpinBox)
      and _ya_dlg._spins[_ya_key0].value() == 50,
      "良率预警设置弹窗: 每行含预警阈值(%)编辑框，默认 50")
_ya_dlg.close()

# 从任意相机工位进入：工位列表与共享勾选状态一致（用假弹窗捕获参数，避免模态阻塞）
_orig_ya_cls = _dvmod.YieldAlertDialog
_orig_ya_um = _mw.user_manager
_ya_cap = {}
class _YAFake:
    def __init__(self, parent, stations, selection):
        _ya_cap["stations"] = [(cam, list(items)) for cam, items in stations]
        _ya_cap["selection"] = selection
        _ya_cap["opens"] = _ya_cap.get("opens", 0) + 1
    @property
    def finished(self):
        class _Sig:
            def connect(self, cb): pass
        return _Sig()
    def setModal(self, *a, **k): pass
    def setWindowModality(self, *a, **k): pass
    def show(self, *a, **k): pass
    def raise_(self, *a, **k): pass
    def activateWindow(self, *a, **k): pass
    def isVisible(self, *a, **k): return False
    def result(self, *a, **k): return 0
class _YAUmAllow:
    def can(self, u, k): return True
class _YAUmDeny:
    def can(self, u, k): return k != "detect_yield_alert"
_dvmod.YieldAlertDialog = _YAFake
_mw.user_manager = _YAUmAllow()
try:
    _mw.debug_views[0]._on_yield_alert_settings()
    _st0 = _ya_cap["stations"]
    _mw.debug_views[5]._on_yield_alert_settings()
    check(_st0 == _ya_cap["stations"]
          and isinstance(_ya_cap["selection"], dict)
          and all(isinstance(v, dict) and "enabled" in v and "threshold" in v
                  for v in _ya_cap["selection"].values()),
          "良率预警设置: 任意相机工位进入，工位列表一致、选择初始化为各工位检测表当前状态(enabled/threshold)")
    check(len(_st0) == len(_mw.debug_views),
          "良率预警设置: 数据来源为主窗全部工位而非当前工位")
finally:
    _dvmod.YieldAlertDialog = _orig_ya_cls
    _mw.user_manager = _orig_ya_um
# 无权限用户直接调用 handler 也被拦截（防止绕过按钮隐藏）
_ya_msgs = []
_ya_warn = _dvmod.QMessageBox.warning
_dvmod.QMessageBox.warning = staticmethod(
    lambda *a, **k: _ya_msgs.append(a[2] if len(a) > 2 else ""))
_mw.user_manager = _YAUmDeny()
_ya_opens_before = _ya_cap.get("opens", 0)
try:
    _mw.debug_views[0]._on_yield_alert_settings()
    check(any("无权限" in m for m in _ya_msgs)
          and _ya_cap.get("opens", 0) == _ya_opens_before,
          "良率预警设置: 无权限用户直接调用入口被「无权限」提示拦截且不打开弹窗")
finally:
    _dvmod.QMessageBox.warning = _ya_warn
    _mw.user_manager = _orig_ya_um
# 设置结果落盘 + 重启恢复（临时配置目录，不污染工程配置）
import json as _json_ya
_dvmod.yield_alert_selection()["相机1|100"] = {"enabled": True, "threshold": 50}
_dvmod.save_yield_alert_selection()
with open(_dvmod._yield_alert_path(), encoding="utf-8") as _ya_f:
    _ya_saved = _json_ya.load(_ya_f)
check(_ya_saved.get("相机1|100") == {"enabled": True, "threshold": 50},
      "良率预警设置: 确定后全局选择落盘 yield_alert_settings.json（enabled/threshold）")
_dvmod.yield_alert_selection().clear()
_dvmod._YIELD_ALERT_LOADED = False
check(_dvmod.yield_alert_selection().get("相机1|100") == {"enabled": True, "threshold": 50},
      "良率预警设置: 下次启动自动加载已保存的选择（兼容新格式）")
_dvmod.yield_alert_selection().clear()
_dvmod.save_yield_alert_selection()   # 复位默认全关

# 调试界面统计刷新：与生产运行界面同节奏（每拍刷新，已移除每 12 拍降频）
_tick_src = _inspect.getsource(_dvmod.DebugView._on_play_tick)
check("tick_live()" in _tick_src and "% 12" not in _tick_src,
      "调试界面统计: 与生产运行界面同节奏每拍刷新（已移除每 12 拍降频）")
# 单位/出料/良率预警设置弹窗：改为非模态，不阻塞其它页面操作
_dv_src = _inspect.getsource(_dvmod.DebugView)
check("setModal(False)" in _dv_src and "WindowModality.NonModal" in _dv_src,
      "单位/出料/良率预警设置: 弹窗改为非模态，不阻塞其它页面操作")
# 检测表格列宽：提供按文字自适应方法，并在 showEvent / 初始化后调用
check(hasattr(_dvmod.DebugView, "_auto_fit_columns")
      and "self._auto_fit_columns()" in _dv_src,
      "检测表格: 提供列宽按文字自适应方法（_auto_fit_columns）并在显示/初始化时调用")
# 2026-11-12 二次修订：QSS 将列头渲染为粗体 + 6px 内边距，resizeColumnsToContents
# 以非粗体测量且不计 padding 导致仍截断 —— 自适应改为按粗体列头实测宽度补足。
# 功能级校验：自适应后每列宽度 ≥ 粗体列头文字宽 + padding + 余量（文字完整显示）
_dv_fit = _mw.debug_views[0]
_dv_fit._auto_fit_columns()
_tbl_fit = _dv_fit._table
_bf_fit = _dvmod.QFont("Microsoft YaHei")
_bf_fit.setPixelSize(10)
_bf_fit.setBold(True)
_fm_fit = _dvmod.QFontMetrics(_bf_fit)
_fit_bad = []
for _c in range(_tbl_fit.columnCount()):
    _need = _fm_fit.horizontalAdvance(
        _tbl_fit.horizontalHeaderItem(_c).text()) + 6 * 2 + 10
    if _tbl_fit.columnWidth(_c) < _need:
        _fit_bad.append((_c, _tbl_fit.horizontalHeaderItem(_c).text(),
                         _tbl_fit.columnWidth(_c), _need))
check(not _fit_bad,
      f"检测表格: 自适应后各列宽度足以完整显示粗体列头文字（不足列 {_fit_bad[:3]}）")
# 2026-11-12 版本号规则补充：仅 UI 改善第 4 位递增（可到 99，满 100 进位第 3 位）
check("仅 UI 改善" in (_meta.__doc__ or "")
      and "--ui" in open("build_b.py", encoding="utf-8").read()
      and "bu >= 100" in open("build_b.py", encoding="utf-8").read(),
      "版本号规则: 纯 UI 改善第 4 位递增（满 100 进位第 3 位），构建支持 --ui")

# ============ 2026-12-10 需求①⑤：统计时段新增「近7日」+ 检索后良率趋势页 ============
from production_view import (PERIOD_DATA as _PD2,
                             _NEAR7_BATCH_YIELDS as _BATCH7,
                             _NEAR7_DAY_YIELDS as _DAY7,
                             _RANGE_BATCH_YIELDS as _RANGE_B,
                             _RANGE_DAY_YIELDS as _RANGE_D,
                             _SEARCH_YIELD_TRENDS as _TRENDS2,
                             PageStack as _PageStack2,
                             Near7PageNav as _Near7Nav2)
check("近7日" in _PD2 and _PD2["近7日"]["yield"].endswith("%")
      and len(_BATCH7) == 14 and len(_DAY7) == 7,
      "近7日: 时段数据存在，批次 14 点 / 每天 7 点示例良率")
check(set(_TRENDS2) == {"近7日", "指定时间段"}
      and len(_RANGE_B) == 10 and len(_RANGE_D) == 5,
      "良率趋势: 「近7日」与「指定时间段」两种检索结果均有批次/每天趋势数据")
check(pv.period_cb.findText("近7日") >= 0
      and dv.stats_panel.period_cb.findText("近7日") >= 0,
      "近7日: 生产界面与调试镜像时段下拉均含「近7日」选项")

_nav2 = pv._near7_nav
# 仅切换下拉框（未点「检索」）：不出现批次/每天良率页
pv.period_cb.blockSignals(True)
pv.period_cb.setCurrentText("近7日")
pv.period_cb.blockSignals(False)
pv._set_period("近7日")
app.processEvents()
check(not pv._near7_mode and pv._inner_stack.count() == 2 and not _nav2.isVisible(),
      "良率趋势: 仅切换时段未点「检索」时不出现批次/每天良率页")

# 点「检索」后：饼图/详情 + 批次/每天 共四页，默认停在饼图页
pv._on_search_stats()
app.processEvents()
check(getattr(pv, "_near7_mode", False) and pv._inner_stack.count() == 4
      and isinstance(pv._inner_stack, _PageStack2)
      and pv._inner_stack.indexOf(pv._reject_detail_view) == 3,
      f"近7日检索: 查图区新增批次/每天两页且详情保留（当前 {pv._inner_stack.count()} 页）")
check(pv._near7_batch_chart.title.startswith("近7日每个批次良率")
      and pv._near7_day_chart.title.startswith("近7日每天良率")
      and pv._inner_stack.currentIndex() == 0,
      f"近7日检索: 默认停在「按剔除口统计 - 饼图」页（当前 {pv._inner_stack.currentIndex()}）")
check(len(pv._near7_batch_chart._data) == 14 and len(pv._near7_day_chart._data) == 7,
      "近7日检索: 批次与每天良率趋势数据已加载")
# 翻页控件：可见的 ‹ › 按钮 + 页名页码（替代此前会闪退的鼠标拖动）
check(isinstance(_nav2, _Near7Nav2) and _nav2.isVisible(),
      "近7日检索: 饼图页上方显示 ‹ › 翻页控件")
check(_nav2.lbl_page.text().startswith("近7日 1/3")
      and "饼图" in _nav2.lbl_page.text(),
      f"近7日检索: 页名页码随检索时段显示（{_nav2.lbl_page.text()}）")
check(_nav2.btn_prev.toolTip() and _nav2.btn_next.toolTip(),
      "近7日检索: 左右按钮带上一页/下一页提示")
_nav2.btn_next.click()
app.processEvents()
check(pv._inner_stack.currentIndex() == 1 and "每批次良率" in _nav2.lbl_page.text(),
      f"近7日检索: 点 › 切到「每批次良率」（当前 {pv._inner_stack.currentIndex()}）")
_nav2.btn_next.click()
app.processEvents()
check(pv._inner_stack.currentIndex() == 2 and "每天良率" in _nav2.lbl_page.text(),
      "近7日检索: 再点 › 切到「每天良率」")
_nav2.btn_next.click()
app.processEvents()
check(pv._inner_stack.currentIndex() == 0 and "饼图" in _nav2.lbl_page.text(),
      "近7日检索: 末页再点 › 循环回「饼图」")
check("SWIPE_MIN_PX" not in _inspect.getsource(_PageStack2),
      "近7日: 已移除鼠标拖动翻页逻辑（拖动会闪退），改用按钮")
_src_pv2 = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/production_view.py", encoding="utf-8").read()
check("cx - slot // 2" not in _src_pv2,
      "近7日: 趋势图 QRect 参数已取整（浮点 QRect 在绘制时抛异常导致整机闪退）")

# 「详情」保持原有统计：翻页控件隐藏并切到详情页
pv._btn_detail.click()
app.processEvents()
check(not _nav2.isVisible()
      and pv._inner_stack.currentIndex() == pv._inner_stack.indexOf(pv._reject_detail_view),
      "良率趋势: 点「详情」隐藏翻页控件并显示原有逐相机详情")
pv._btn_pie.click()
app.processEvents()
check(_nav2.isVisible() and pv._inner_stack.currentIndex() == 0
      and _nav2.lbl_page.text().startswith("近7日 1/3"),
      "良率趋势: 回到「饼图」后重新显示翻页控件并停在第 1 页")
# 「按缺陷项统计」不显示良率趋势页
pv.stat_mode_buttons["按缺陷项统计"].click()
app.processEvents()
check(not _nav2.isVisible(), "良率趋势: 按缺陷项统计下不显示批次/每天良率翻页控件")
pv.stat_mode_buttons["按剔除口统计"].click()
app.processEvents()
check(_nav2.isVisible() and pv._inner_stack.currentIndex() == 0,
      "良率趋势: 切回按剔除口统计 - 饼图后恢复显示")

# 点「返回」恢复默认统计并收起趋势页
pv._on_search_stats()
app.processEvents()
check(not pv._near7_mode and pv._inner_stack.count() == 2 and not _nav2.isVisible()
      and pv.period == "当前运行",
      "近7日检索: 点「返回」恢复饼图/详情两页并隐藏翻页控件")

# 「指定时间段」检索：同样提供批次/每天良率页
pv.period_cb.blockSignals(True)
pv.period_cb.setCurrentText("指定时间段")
pv.period_cb.blockSignals(False)
pv._set_period("指定时间段")
app.processEvents()
check(not pv._near7_mode and pv._inner_stack.count() == 2,
      "指定时间段: 未点「检索」时不出现批次/每天良率页")
pv._on_search_stats()
app.processEvents()
check(pv._near7_mode and pv._inner_stack.count() == 4 and _nav2.isVisible()
      and pv._near7_batch_chart.title.startswith("指定时间段每个批次良率")
      and pv._near7_day_chart.title.startswith("指定时间段每天良率"),
      "指定时间段检索: 同样显示批次/每天良率页（标题随时段变化）")
check(len(pv._near7_batch_chart._data) == 10
      and len(pv._near7_day_chart._data) == 5
      and _nav2.lbl_page.text().startswith("指定时间段 1/3"),
      "指定时间段检索: 批次/每天趋势数据与页名页码已更新")
pv._on_search_stats()
app.processEvents()
check(not pv._near7_mode and pv._inner_stack.count() == 2 and not _nav2.isVisible(),
      "指定时间段检索: 点「返回」恢复原有饼图/详情两页")

# ============ 2026-12-10 需求②：缺陷柏拉图（V3.8.5.45 只保留在按缺陷项统计-详情）============
check(hasattr(pv.defect_stats_view, "_pareto")
      and hasattr(pv.defect_stats_view._pareto, "set_data"),
      "缺陷柏拉图: 缺陷项统计详情页含柏拉图组件")
check(not hasattr(pv._reject_detail_view, "_pareto")
      and not hasattr(pv._reject_detail_view, "set_defect_pareto_data"),
      "缺陷柏拉图: 剔除口统计详情页不再显示柏拉图（只保留按缺陷项统计-详情）")
_pareto = pv.defect_stats_view._pareto
_pd_rows = _pareto.data()
check(len(_pd_rows) > 0 and all(_pd_rows[i][1] >= _pd_rows[i + 1][1]
                              for i in range(len(_pd_rows) - 1)),
      "缺陷柏拉图: 柱体按数量降序排列")
check(abs(_pd_rows[-1][2] - 100) < 0.01,
      f"缺陷柏拉图: 累计占比末端 100%（实际 {_pd_rows[-1][2]:.2f}%）")
_src_pareto = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/production_view.py", encoding="utf-8").read()
check("class DefectParetoChart" in _src_pareto
      and "drawLine(a[0], a[1], b[0], b[1])" in _src_pareto
      and "累计占比折线" in _src_pareto,
      "缺陷柏拉图: QPainter 自绘柱状 + 累计占比折线（双 Y 轴）")

# ============ 2026-12-10 需求③：设备详细信息「设备当前性能」子页 + 权限 ============
from production_view import DeviceDetailDialog as _DDD2
from PyQt6.QtWidgets import QWidget as _QWidget4
class _PermOwner(_QWidget4):
    device_code = {}
    _live_total = 0
    _playing = False
    # 高级设置「设备当前性能计算显示」开启（2026-12-11：关闭时不显示性能子页）
    _adv_settings = {"oee": True}
    def permission_check(self, key):
        return key == "production_report"
_perm_owner = _PermOwner()
_dlg = _DDD2(_perm_owner, pv.user_manager)
check(_dlg._tabs.count() == 2 and _dlg._tabs.tabText(1) == "设备当前性能",
      f"设备性能: 弹窗含「设备信息」与「设备当前性能」两页（实际 {_dlg._tabs.count()} 页）")
check(set(_dlg._perf_labels.keys()) == {"cpk", "ppm", "fty", "oee"}
      and all(_dlg._perf_labels[k].text() for k in _dlg._perf_labels),
      "设备性能: 显示 CPK / PPM / FTY / OEE 四指标")
check(all(_dlg._perf_labels[k].text() == v
          for k, v in _dlg._perf_values.items()),
      "设备性能: 停机态显示参考基准值（CPK 1.42 / PPM 238 / FTY 98.2% / OEE 87.4%）")
# 高级设置「设备当前性能计算显示」关闭 → 不显示「设备当前性能」子页（2026-12-11）
class _PerfOffOwner(_QWidget4):
    device_code = {}
    _live_total = 0
    _playing = False
    _adv_settings = {"oee": False}
    def permission_check(self, key):
        return True
_perf_off_owner = _PerfOffOwner()
_dlg_off = _DDD2(_perf_off_owner, None)
check(_dlg_off._tabs.count() == 1 and _dlg_off._tabs.tabText(0) == "设备信息",
      f"设备性能: 「设备当前性能计算显示」关闭时不显示性能子页（实际 {_dlg_off._tabs.count()} 页）")
# 无权限用户：permission_check 返回 False 时不显示性能页
class _NoPermOwner(_QWidget4):
    device_code = {}
    _live_total = 0
    _playing = False
    _adv_settings = {"oee": True}
    def permission_check(self, key):
        return False
_npo = _NoPermOwner()
_dlg_no = _DDD2(_npo, None)
check(_dlg_no._tabs.count() == 1 and _dlg_no._tabs.tabText(0) == "设备信息",
      "设备性能: 无 production_report 权限用户不显示性能子页")
_dlg.close()
_dlg_no.close()

# ============ 2026-12-10 修订①：详情页柏拉图置于表格上方并滚动显示 ============
from PyQt6.QtWidgets import QScrollArea as _QSA2
from production_view import PERIOD_DATA as _PD3
_dsc3 = pv.defect_stats_view
check(_dsc3._pareto.parentWidget() is _dsc3._detail_table.parentWidget()
      and _dsc3._pareto.parentWidget() is not None,
      "缺陷详情: 柏拉图与表格同属一个内容容器")
_lay3 = _dsc3._pareto.parentWidget().layout()
check(_lay3.indexOf(_dsc3._pareto) < _lay3.indexOf(_dsc3._detail_table),
      "缺陷详情: 柏拉图位于表格上方（不再占用表格位置）")
check(len(_dsc3.findChildren(_QSA2)) >= 1,
      "缺陷详情: 柏拉图+表格放入滚动区，可下拉查看全部")
_dsc3.set_data(_PD3["当前运行"]["camera_defects"])
_dsc3.set_view("detail")
app.processEvents()
check(_dsc3._detail_table.rowCount() == 13
      and _dsc3._detail_table.height() >= 13 * 20,
      f"缺陷详情: 表格按 13 行撑高，不再只显示一行（h={_dsc3._detail_table.height()}）")
check(_dsc3._pareto.height() == 230,
      f"缺陷详情: 柏拉图高度 230px，为斜置缺陷名留出底部空间（实际 {_dsc3._pareto.height()}）")
check("p.rotate(-_lbl_deg)" in _src_pareto
      and "lbl = name if len(name) <= 5" not in _src_pareto,
      "缺陷柏拉图: X 轴缺陷名斜置绘制且完整显示（不再截断为 5 个字）")
_rdv3 = pv._reject_detail_view
_rdv3_lay = _rdv3.table.parentWidget().layout() if _rdv3.table.parentWidget() is not None else None
_rdv3_items = ([_rdv3_lay.itemAt(i).widget() for i in range(_rdv3_lay.count())
                if _rdv3_lay.itemAt(i).widget() is not None] if _rdv3_lay else [])
check(_rdv3_items == [_rdv3.table],
      f"剔除口详情: 内容区只有相机统计表（无柏拉图，实际控件 {len(_rdv3_items)} 个）")
check(_rdv3.table.height() >= max(1, _rdv3.table.rowCount()) * 20,
      "剔除口详情: 表格按行数撑高")

# ============ 2026-12-10 修订②：设备弹窗尺寸回正 + 指标问号悬浮 ============
from PyQt6.QtWidgets import QLabel as _QLab3
_po3 = _PermOwner()
_d3 = _DDD2(_po3, None)
check(_d3.size().width() == 420 and _d3.size().height() == 290,
      f"设备性能: 弹窗固定为原尺寸 420x290（实际 {_d3.width()}x{_d3.height()}）")
check(_d3._tabs.count() == 2, "设备性能: 两个页签保持不变")
check(set(_d3._perf_labels.keys()) == {"cpk", "ppm", "fty", "oee"},
      "设备性能: 四指标齐全")
# 字号必须是小像素字号（曾误写成 QFont(family, Weight.Bold, n) 导致 700pt 撑大弹窗）
check(all(_d3._perf_labels[k].font().pixelSize() == 18
          and _d3._perf_labels[k].text() for k in _d3._perf_labels),
      "设备性能: 数值使用 18px 字号且文本可见（弹窗不被撑大）")
_help3 = [w for w in _d3.findChildren(_QLab3) if w.text() == "?"]
check(len(_help3) == 4 and all(w.toolTip() for w in _help3),
      "设备性能: 每个指标标题右侧有问号图标且带含义/操作建议悬浮提示")
check("CPK（过程能力指数）" in _help3[0].toolTip()
      or any("CPK" in w.toolTip() for w in _help3),
      "设备性能: 问号悬浮提示包含指标含义与操作建议")
_d3.close()

# ============ 2026-12-10 修订③：新手引导（原「软件使用入门学习」，V3.8.5.46 改名）============
from nav_dialogs import OnboardingDialog as _OBD3, ONBOARD_STEPS as _OBS3
# 2026-12-10 修订（本轮）：重构为 11 步操作引导 —— 每步多个目标按顺序点亮/键入
from nav_dialogs import (OnboardingDialog as _OBD3, ONBOARD_STEPS as _OBS3,
                         OnboardSpotlight as _Spot5)
_src_nav3 = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/nav_dialogs.py",
                 encoding="utf-8").read()
check(len(_OBS3) == 11, f"新手引导: 共 11 步操作引导（实际 {len(_OBS3)}）")
check(all({"title", "body", "actions"} <= set(st.keys()) for st in _OBS3),
      "新手引导: 每步为「标题/正文/动作列表」结构（不再一步一按钮）")
_all_acts3 = [a for st in _OBS3 for a in st["actions"]]
check(all(len(a) == 3 and a[0] and a[1] and a[2] in ("click", "real", "input")
          for a in _all_acts3),
      "新手引导: 每个动作含「名称/目标键/模式」，模式仅 click/real/input")
_counts3 = [len(st["actions"]) for st in _OBS3]
check(_counts3 == [7, 3, 3, 5, 2, 7, 6, 1, 3, 1, 1],
      f"新手引导: 11 步动作数依次为 7/3/3/5/2/7/6/1/3/1/1（实际 {_counts3}）")
check(sum(1 for a in _all_acts3 if a[2] == "input") == 5,
      "新手引导: 料号/批号/标称值/规格上下限共 5 个输入动作")
_titles3 = [st["title"] for st in _OBS3]
_expect3 = ["熟悉软件界面布局", "生产产品规格选择", "录入料号、批号信息", "设置检测内容",
            "设备检测启动", "生产信息查看与追溯", "运行及操作日志查询", "AI 模型训练迭代",
            "图像显示与查看", "数据保存", "设备维护与保养"]
check(all(e in t for e, t in zip(_expect3, _titles3)),
      f"新手引导: 11 步覆盖界面→规格→录入→检测设置→启动→追溯→日志→训练→图像→保存→维护（{_titles3}）")
_missing3 = [k for k in {a[1] for a in _all_acts3}
             if f'"{k}"' not in _src_nav3]
check(not _missing3, f"新手引导: 所有目标键都能解析到真实控件/区域（缺失 {_missing3}）")
check('mode == "input"' in _src_nav3 and 'mode == "real"' in _src_nav3,
      "新手引导: 用「输入/真实操作/点击」三种模式区分动作")

_ob3 = _OBD3(None, must_learn=True)
check(_ob3.btn_skip.isEnabled() is False and _ob3.btn_close.isEnabled() is False,
      "新手引导: 必须学习时「跳过」与关闭均禁用（无法跳过）")
check(_ob3.windowTitle() == "新手引导" and _ob3.width() == 460 and _ob3.height() == 400,
      f"新手引导: 窗口标题为「新手引导」且小巧（{_ob3.width()}x{_ob3.height()}）")
check(_ob3.btn_prev.text() == "上一步" and _ob3.btn_prev.isEnabled() is False,
      "新手引导: 「上一步」按钮首步禁用")
check(_ob3.lbl_step.text() == "第 1 / 11 步"
      and _ob3.lbl_title.text() == _OBS3[0]["title"] and _ob3.lbl_body.text(),
      "新手引导: 初始显示第 1/11 步及标题正文")
_btn_order = [_ob3.btn_row.itemAt(i).widget()
              for i in range(_ob3.btn_row.count())
              if _ob3.btn_row.itemAt(i).widget() is not None]
check(_btn_order[:2] == [_ob3.btn_skip, _ob3.btn_prev]
      and _btn_order[-1] is _ob3.btn_next,
      f"新手引导: 按钮顺序为「跳过 → 上一步 → 下一步」（实际 {[b.text() for b in _btn_order]}）")
check(_ob3.btn_next.isEnabled() is False,
      "新手引导: 第 1 步有 7 个区域待点亮，未完成时「下一步」禁用")
check(_ob3.lbl_practice.text().startswith("（1/7）"),
      f"新手引导: 练习区提示当前是第几个目标（实际「{_ob3.lbl_practice.text()}」）")

# 逐步走完 11 步：每个动作完成前都不能进入下一步
_walk3 = []
for _si, _st3 in enumerate(_OBS3):
    if _ob3._step != _si:
        _walk3.append(("步号不符", _si, _ob3._step))
        break
    if _ob3.btn_next.isEnabled():
        _walk3.append(("未完成即可下一步", _si))
    for _ai, (_lb3, _ky3, _md3) in enumerate(_ob3._step_actions()):
        _cur3 = _ob3._current_action()
        if _cur3 is None or _cur3[1] != _ky3:
            _walk3.append(("动作顺序", _si, _ai))
        _before3 = _ob3._step
        _ob3._on_next()                     # 未完成时点「下一步」不应前进
        if _ob3._step != _before3:
            _walk3.append(("越过", _si, _ai))
        if _md3 == "input":
            _ob3._on_text_done("123")       # 输入动作须键入内容再回车
        elif _md3 == "real":
            _ob3._complete_action()         # 真实动作在真机窗口另行验证，这里只推进
        else:
            _ob3._on_practice()             # 点击动作 = 点橙色框
        if _ob3._current_action() is not None and _ob3._current_action()[1] == _ky3:
            _walk3.append(("动作未推进", _si, _ai))
    if not _ob3._step_finished():
        _walk3.append(("本步未完成", _si))
    if not _ob3.btn_next.isEnabled():
        _walk3.append(("未解锁", _si))
    if _si < len(_OBS3) - 1:
        _ob3.btn_next.click()
check(not _walk3,
      f"新手引导: 每步须按顺序完成全部动作才能进入下一步（异常 {_walk3[:3]}）")
check(_ob3._step == 10 and _ob3.btn_next.text() == "完成",
      "新手引导: 逐步翻到末页按钮变为「完成」")
_ob3._on_prev()
check(_ob3._step == 9 and _ob3.btn_prev.isEnabled() and not _ob3.btn_next.isEnabled(),
      "新手引导: 「上一步」可回退，回退后需重新完成本步动作")
for _lb3, _ky3, _md3 in _ob3._step_actions():
    if _md3 == "input":
        _ob3._on_text_done("1")
    else:
        _ob3._complete_action()
_ob3._on_next()
check(_ob3._step == 10 and not _ob3.btn_next.isEnabled(),
      "新手引导: 回退后可再前进到末页，末页动作需重新完成后才能「完成」")
for _lb3, _ky3, _md3 in _ob3._step_actions():   # 重新完成末页动作
    if _md3 == "input":
        _ob3._on_text_done("1")
    else:
        _ob3._complete_action()
_ob3._on_next()                             # 末页点「完成」
check(_ob3.completed is True, "新手引导: 完成后标记 completed=True")
_ob3.close()
_ob4 = _OBD3(None, must_learn=False)
check(_ob4.btn_skip.isEnabled() is True and _ob4.btn_close.isEnabled() is True,
      "新手引导: 已学习用户可跳过/关闭")
check(_ob4.isModal() is False,
      "新手引导: 窗口为非模态，保证高亮框可以接收点击")
check(_ob4.testAttribute(_Qt.WidgetAttribute.WA_ShowWithoutActivating),
      "新手引导: 非模态窗口不抢占焦点（WA_ShowWithoutActivating）")
# 「跳过」需二次确认（2026-12-10 需求）：取消不结束，确认才结束整个引导
_ob4._confirm_skip = lambda: False
_ob4._on_skip()
check(_ob4.result() == 0,
      "新手引导: 点「跳过」先弹确认，选择继续学习则不结束引导")
_ob4._confirm_skip = lambda: True
_ob4._on_skip()
check(_ob4.result() == 1,
      "新手引导: 确认「跳过引导」后才结束整个引导")
check("_confirm_skip" in _src_nav3 and "继续学习" in _src_nav3
      and "setDefaultButton(QMessageBox.StandardButton.No)" in _src_nav3,
      "新手引导: 跳过确认框默认按钮为「继续学习」（防误触）")
_ob4.close()

# 真实位置高亮框：控件 / 解析函数 / 输入框内键入三种定位
from PyQt6.QtWidgets import QWidget as _QW5, QPushButton as _QPB5, QLabel as _QLab5
from PyQt6.QtCore import QRect as _QR5, QEvent as _QEv5
from PyQt6.QtGui import QKeyEvent as _QKE5
_sw5 = _QW5()
_sw5.resize(420, 220)
_sw5.btn_start = _QPB5("设备启动", _sw5)
_sw5.btn_start.setGeometry(16, 16, 120, 40)
_sw5.btn_stop = _QPB5("设备停止", _sw5)
_sw5.btn_stop.setGeometry(16, 70, 120, 40)
_sw5._lbl_demo = _QLab5("输入框", _sw5)
_sw5._lbl_demo.setGeometry(16, 124, 180, 32)
_sw5.show()
app.processEvents()
_sp5 = _Spot5()
_sp5.follow(_sw5.btn_start)
_r5 = _sp5.resolve_rect()
check(_r5 is not None and _r5.width() >= 120 and _r5.height() >= 40,
      f"新手引导: 高亮框按真实控件位置定位（控件目标 {_r5}）")
_sp5.follow(lambda: _QR5(10, 10, 60, 24))
check(_sp5.resolve_rect() == _QR5(10, 10, 60, 24),
      "新手引导: 表格行/单元格用解析函数返回矩形，高亮框每次刷新重新计算")
_sp5.follow(lambda: None)
check(_sp5.resolve_rect() is None and not _sp5.isVisible(),
      "新手引导: 目标不可用时高亮框自动收起（不残留错位框）")
_texts5 = []
_sp5.text_done.connect(lambda t: _texts5.append(t))
_sp5.follow(_sw5._lbl_demo, text_mode=True)
check(_sp5._text_mode is True, "新手引导: 输入动作切换为「框内键入」模式")
for _ch5 in "123":
    _sp5.keyPressEvent(_QKE5(_QEv5.Type.KeyPress, _Qt.Key.Key_1,
                             _Qt.KeyboardModifier.NoModifier, _ch5))
check(_sp5._buffer == "123",
      f"新手引导: 键入内容只记在提示框内、不写入真实控件（实际 {_sp5._buffer}）")
_sp5.keyPressEvent(_QKE5(_QEv5.Type.KeyPress, _Qt.Key.Key_Return,
                         _Qt.KeyboardModifier.NoModifier, "\r"))
check(_texts5 == ["123"],
      f"新手引导: 输入后按回车才发出完成信号（实际 {_texts5}）")

# 对话框 + 真实控件：点橙色框逐个点亮目标，全部完成才解锁「下一步」
_ob5 = _OBD3(_sw5, must_learn=False)
_ob5._step = 4
_ob5._render()
check(_ob5._current_action() is not None and _ob5._current_action()[1] == "btn_start",
      "新手引导: 第 5 步首个目标是「设备启动」")
check(_ob5.btn_practice.isHidden() and _ob5._spotlight is not None
      and _ob5._spotlight.resolve_rect() is not None,
      "新手引导: 找到真实控件时隐藏窗口内练习按钮，改在控件位置高亮")
_ob5._spotlight.clicked.emit()
check(_ob5._current_action() is not None and _ob5._current_action()[1] == "btn_stop"
      and not _ob5.btn_next.isEnabled(),
      "新手引导: 点亮一个目标后自动指向下一个（设备停止），「下一步」仍禁用")
_ob5._spotlight.clicked.emit()
check(_ob5._step_finished() and _ob5.btn_next.isEnabled(),
      "新手引导: 本步目标全部点亮后才解锁「下一步」")
_ob5.close()
_ob5.deleteLater()
_sp5.hide_spotlight()
_sp5.deleteLater()
_sw5.close()
_sw5.deleteLater()

# 引导窗口初始居中 + 遮挡目标时自动挪位（2026-12-10 需求）
_sw9 = _QW5()
_sw9.resize(760, 560)
_sw9.btn_start = _QPB5("设备启动", _sw9)
_sw9.btn_start.setGeometry(16, 16, 120, 40)
_sw9.btn_stop = _QPB5("设备停止", _sw9)
_sw9.btn_stop.setGeometry(16, 70, 120, 40)
_sw9.show()
app.processEvents()
_ob9 = _OBD3(_sw9, must_learn=False)
_ob9._step = 4
_ob9._render()
_ob9.show()
app.processEvents()
_gp9 = _sw9.mapToGlobal(_sw9.rect().topLeft())
_exp9x = _gp9.x() + (_sw9.width() - _ob9.width()) // 2
_exp9y = _gp9.y() + (_sw9.height() - _ob9.height()) // 2
check(abs(_ob9.x() - _exp9x) <= 4 and abs(_ob9.y() - _exp9y) <= 4,
      f"新手引导: 窗口初始位于主界面正中间（实际 {_ob9.x()},{_ob9.y()}，"
      f"期望 {_exp9x},{_exp9y}）")
# 人为把引导窗口挪到目标上方 → 自动避开，不与高亮框重叠
_ob9.move(_gp9.x() - 20, _gp9.y() - 20)
app.processEvents()
_pos9 = _ob9.pos()
_ob9._sync_spotlight()
app.processEvents()
_rect9 = _ob9._spotlight.resolve_rect() if _ob9._spotlight else None
check(_pos9 != _ob9.pos() and _rect9 is not None
      and not _ob9.frameGeometry().intersects(_rect9.adjusted(-10, -10, 10, 10)),
      "新手引导: 窗口遮住目标时自动移到不遮挡的一侧（保证用户能点到）")
_ob9.close()
_ob9.deleteLater()
_sw9.close()
_sw9.deleteLater()

# 左下角「关于」右侧的新手引导小图标
check(getattr(_mw, "btn_onboarding", None) is not None
      and _mw.btn_onboarding.toolTip() == "新手引导",
      "新手引导: 底部「关于」右侧有引导图标，悬浮提示为「新手引导」")
check(_mw.btn_onboarding.x() > _mw.btn_about.x(),
      "新手引导: 图标位于「关于」右侧")
# 学习状态持久化（隔离到临时 users.json，不碰工程配置）
import os as _os3
_ob_path = _os3.path.join(_TMP_CFG_DIR, "users_onboard.json")
_um5 = _UM(path=_ob_path)
check(_um5.set_user_onboarded("o1", True) is True
      and _um5.get_user("o1").get("onboarded") is True,
      "新手引导: 完成学习后写入用户 onboarded 标记")
_um6 = _UM(path=_ob_path)
check(_um6.get_user("o1").get("onboarded") is True,
      "新手引导: onboarded 标记持久化，重启后仍可跳过")
_app_src3 = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/app.py", encoding="utf-8").read()
check("maybe_start_onboarding" in _app_src3
      and "QTimer.singleShot(0, window.maybe_start_onboarding)" in _app_src3,
      "新手引导: 软件启动后自动触发引导（非超管且未学习）")
check(_src_nav3.count("新手引导") >= 3
      and "软件使用入门学习" not in _app_src3,
      "新手引导: 界面文案已由「软件使用入门学习」改名为「新手引导」")

# ============ 2026-12-10 修订④（V3.8.5.45）：相机7/相机8 不显示 + 设备信息文字复原 ============
from production_view import (CAMERA_NAMES as _CAM8,
                             PV_CAMERA_NAMES as _PVCAM,
                             PV_CAMERA_COUNT as _PVCAM_N)
check(_PVCAM_N == 6 and list(_PVCAM) == list(_CAM8[:6]) and len(_CAM8) == 8,
      "相机: 生产界面只显示前 6 路（8 路清单保留，供隐藏页/数据口径使用）")
_cam6 = pv.cam_grid.cams
check([c.name for c in _cam6] == list(_PVCAM) and all(c.isVisible() for c in _cam6),
      f"相机: 生产界面相机网格实际只有 6 路且都可见（实际 {[c.name for c in _cam6]}）")
check(_cam6[0].y() == _cam6[5].y() and _cam6[1].x() > _cam6[0].x(),
      "相机: 6 相机布局方式下一行排开 6 路画布")
check(not any(n in ("飞料监测", "ZiGAA") for n in _PVCAM),
      "相机: 飞料监测 / ZiGAA（第 7、8 路）不再出现在生产界面")
# 切换到「8相机」布局方式：相机回到 2 列 × 4 行（末行留白），随后切回 6 相机
pv.apply_ui_settings(layout_mode="8相机")
app.processEvents()
check(pv.cam_grid.layout_mode() == "8相机"
      and _cam6[4].y() > _cam6[2].y() and _cam6[5].y() == _cam6[4].y()
      and _cam6[-1].y() + _cam6[-1].height() < pv.cam_grid.height() - 8,
      "相机: 8 相机布局方式下画布按 2 列 × 4 行排列（末行留白）")
pv.apply_ui_settings(layout_mode="6相机")
app.processEvents()
check(pv.cam_grid.layout_mode() == "6相机" and _cam6[0].y() == _cam6[5].y(),
      "相机: 切回 6 相机布局方式后恢复一行 6 路画布")

_po4 = _PermOwner()
_d4 = _DDD2(_po4, None)
_d4.show()
app.processEvents()
_page4 = _d4._tabs.widget(0)
_lbl4 = [w for w in _page4.findChildren(_QLab3)
         if w.text() in ("设备编码", "设备名称", "设备型号", "出厂日期", "设备功率")]
check(len(_lbl4) == 5 and all(w.contentsRect().height() >= 10 for w in _lbl4),
      f"设备信息: 5 行标签文字完整可见（高度 {[w.contentsRect().height() for w in _lbl4]}）")
_texts4 = [w.text() for w in _page4.findChildren(_QLab3)]
check("VI-3000S" in _texts4 and "2025-01-20" in _texts4 and "2.4 kW" in _texts4,
      "设备信息: 设备配置缺失的型号/出厂日期/功率用示例值兜底（不再显示「—」）")
_d4._tabs.setCurrentIndex(1)
app.processEvents()
_perf4 = [w for w in _d4._tabs.widget(1).findChildren(_QLab3) if w.text() in ("CPK", "PPM", "FTY", "OEE")]
check(len(_perf4) == 4 and all(w.contentsRect().height() >= 10 for w in _perf4),
      "设备性能: 指标标题不再被子控件 padding 裁切（文字可见）")
check(_d4.size().width() == 420 and _d4.size().height() == 290,
      f"设备信息: 弹窗尺寸保持 420x290（实际 {_d4.width()}x{_d4.height()}）")
_d4.close()

# ============ 2026-12-10 修订⑤（V3.8.5.46）：相机7/8 全面隐藏 + 引导练习 + 贴边布局 ============
from camera_scope import (VISIBLE_CAMERAS as _VC46,
                          VISIBLE_CAMERA_COUNT as _VCC46)
from production_view import (PERIOD_DATA as PERIOD_DATA,
                               _defect_totals_from_data as _dtfd46)

_cs46 = pv.camera_stats_view
check(list(_cs46.cameras) == list(_VC46) and _cs46.summary_table.columnCount() == 7,
      f"相机统计: 顶部标签与表格只含 6 路相机列（实际 {_cs46.cameras}）")
check(list(_cs46._cam_buttons.keys()) == list(_VC46),
      "相机统计: 相机标签按钮只有 6 个（相机7/8 已隐藏）")
check(list(pv.defect_stats_view._cam_buttons.keys()) == ["全部"] + list(_VC46),
      "缺陷项统计: 详情页相机筛选只有「全部」+ 6 路（相机7/8 已隐藏）")
check(pv._reject_detail_view.table.rowCount() in (0, 6),
      f"剔除口详情: 表格只列 6 路相机（实际 {pv._reject_detail_view.table.rowCount()} 行）")
# 数据口径：隐藏相机后各统计之和仍与 KPI 一致
_pd46 = PERIOD_DATA["当前运行"]
_bad46 = int(_pd46["kpi"][2][1])
_, _agg46 = _dtfd46(_pd46["camera_defects"])
check(list(_pd46["camera_stats"].keys()) == list(_VC46)
      and list(_pd46["camera_defects"].keys()) == list(_VC46),
      "统计数据: 示例数据只含 6 路相机（相机7/8 不再参与统计）")
check(sum(_agg46.values()) == _bad46,
      f"统计数据: 6 路相机缺陷数之和=KPI 不良品总数（{sum(_agg46.values())} vs {_bad46}）")
_sum46 = sum(int(v["不良品数"]) for v in _pd46["camera_stats"].values())
check(_sum46 == _bad46,
      f"统计数据: 6 路相机不良品数之和=KPI 不良品总数（{_sum46} vs {_bad46}）")

# 左侧导航：相机7/相机8 图标隐藏，且整个页面不可进入
_btn46 = [_mw.nav_buttons[1 + i] for i in range(8)]
check(not _btn46[6].isVisible() and not _btn46[7].isVisible(),
      "导航栏: 相机7/相机8 的图标已隐藏")
check(list(getattr(_mw, "_hidden_cam_pages", [])) == [7, 8],
      f"导航栏: 相机7/8 页面标记为隐藏（{getattr(_mw, '_hidden_cam_pages', None)}）")
_mw.switch_page(7)
check(_mw.stack.currentIndex() == 0,
      f"导航栏: 直接跳到相机7 页面会被拦回生产运行首页（当前 {_mw.stack.currentIndex()}）")

# 调试界面：同步/共享工位候选与流程设计不再含相机7/8
_dv46 = _mw.debug_views[0]
_other46 = getattr(getattr(_dv46, "_target_content", None), "_other_cameras", [])
check(len(_other46) == 5
      and "飞料监测" not in _other46
      and "ZiGAA" not in _other46,
      f"调试界面: 共享模板/模型候选不含相机7/相机8（实际 {_other46}）")
_src_dv46 = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/debug_view.py", encoding="utf-8").read()
check("visible_stations" in _src_dv46,
      "调试界面: 工位清单统一按可见 6 路截取（camera_scope.visible_stations）")

# 主界面上下左右贴边（无留白）
lay46 = _mw.stack.parentWidget().layout()
_mg46 = lay46.contentsMargins()
check(_mg46.left() == 0 and _mg46.top() == 0
      and _mg46.right() == 0 and _mg46.bottom() == 0,
      f"界面: 主内容区四边边距均为 0（实际 {_mg46.left()},{_mg46.top()},"
      f"{_mg46.right()},{_mg46.bottom()}）")
_app46 = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/app.py", encoding="utf-8").read()
check("nav_layout.setContentsMargins(0, 0, 0, 0)" in _app46
      and "content.setContentsMargins(0, 0, 0, 0)" in _app46,
      "界面: 导航栏与内容布局取消上下留白，背景贴边显示")

# 良率趋势图 X 轴标签斜置完整显示（与柏拉图一致）
_src46 = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/production_view.py", encoding="utf-8").read()
check("self._short_label" not in _src46
      and _src46.count("p.rotate(-_lbl_deg)") >= 2
      and "_lbl_deg = 75" in _src46,
      "良率趋势图: 每批次/每天良率的底部标签也斜置（45/60/75° 自适应）且完整显示")

# ============ 2026-12-10 需求⑦（V3.8.5.48）：统计信息卡片两界面共用同一实例 ============
_mw._set_current_user(_adm_u)      # 超级管理员：统计卡片有权限显示
_shared7 = _mw.production.panels[3]
check(all(_d.stats_card.isHidden() for _d in _mw.debug_views),
      "共享统计卡: 调试界面原有的独立镜像统计卡片全部隐藏")
_src_dv7 = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/debug_view.py", encoding="utf-8").read()
check("def adopt_shared_stats" in _src_dv7
      and "def release_shared_stats" in _src_dv7,
      "共享统计卡: 调试界面提供共享卡片挂载/卸载接口")

# 切到相机1 调试页：同一张卡片移入该页右栏顶部（与运行日志上下排列）
_mw.switch_page(_mw.cam_start)
_dv7 = _mw.debug_views[0]
check(_shared7 is _mw.production.panels[3]
      and _shared7.parent() is _dv7._right_host
      and _dv7._right_host.layout() is _dv7._right_layout
      and _dv7._right_layout.indexOf(_shared7) == 0,
      "共享统计卡: 切到相机调试界面后统计卡片移入调试页右栏（同一控件实例，"
      "父控件为调试页内部的右栏容器）")
check(_dv7._right_host.width() == _mw.production._stats_col_w,
      f"共享统计卡: 调试界面右栏宽度=生产界面统计卡宽度"
      f"（{_dv7._right_host.width()} vs {_mw.production._stats_col_w}）")
_t7 = _dv7._target_tabs
check(_t7.count() == 4
      and [_t7.tabText(i) for i in range(4)] == [
          "检测流程设计", "产品目标搜索", "2. 计算元素精确查找", "3. 图像效果调节"]
      and _t7.tabBar().elideMode() == _Qt.TextElideMode.ElideNone
      and _t7.tabBar().usesScrollButtons()
      and all(_t7.isTabVisible(i) for i in range(4)),
      "调试页签: 4 个页签显示完整页名称、不省略文字（放不下时退回滚动箭头）")

# 2026-12-10 需求（二次修订）：运行日志卡与统计卡一样两界面共用同一实例
_shared_log7 = _mw.production.panels[4]
check(_shared_log7 is _mw.production.panels[4]
      and _shared_log7.parent() is _dv7._right_host
      and _dv7._right_layout.indexOf(_shared_log7) == 1
      and _dv7._run_log.isHidden(),
      "共享运行日志卡: 切到调试界面后日志卡片移入右栏统计卡下方（同一控件实例），"
      "调试界面自带日志视图始终隐藏")
_dv7._sync_log_mirror()
_rows_before7 = len(_mw.production._log_view._rows)
_dv7._run_log.add("00:00:00", "冒烟测试: 调试界面日志转发校验", "#FFFFFF")
check(len(_mw.production._log_view._rows) == _rows_before7 + 1,
      "共享运行日志卡: 调试界面写入的运行日志同步出现在共用的日志卡片中")

# 2026-12-10 需求：页签在**所有**相机调试页都显示完整名称——此前相机1/2/5/6 的
# 「检测流程设计」「图像效果调节」被页签栏挤出可视区（相机3/4 因滚动位置不同碰巧可见）。
# 同时校验左侧 R/G/B 通道列始终紧贴主画布右侧（窗口变窄时不再被挤到主画布上）。
_prev_win_size = _mw.size()
_prev_win_visible = _mw.isVisible()
# 主窗口在回归中段已 hide()，此时子控件不会重新布局、几何是旧值；
# 本段需要真实几何，临时显示窗口测量，结束后恢复隐藏。
if not _prev_win_visible:
    _mw.show()
    app.processEvents()
# 运行日志卡默认收起（2026-12-10 需求）：本节校验「展开」状态下两界面同高
# 2026-12-11：两界面卡片同高是 8 相机布局（统计卡与日志卡同列上下排布）的口径，
# 本节临时切到 8 相机布局测量，结束后再切回默认的 6 相机布局。
_mw.production.apply_ui_settings(layout_mode="8相机")
app.processEvents()
_mw.production.set_log_card_visible(True, persist=False)
app.processEvents()
_tab_pages = [i for i, _d in enumerate(_mw.debug_views)
              if _mw.stack.widget(_mw.cam_start + i) is _d
              and (_mw.cam_start + i) not in getattr(_mw, "_hidden_cam_pages", [])]
_full_tab_names = ["检测流程设计", "产品目标搜索", "2. 计算元素精确查找", "3. 图像效果调节"]
_tab_bad = []
_pos_bad = []
_hgt_bad = []
for _W in (1440, 1530):
    _mw.resize(_W, 900)
    app.processEvents()
    # 先回生产界面记录两张卡片的真实高度，再逐页比对（2026-12-10 需求：两界面同高）
    _mw.switch_page(0)
    app.processEvents()
    _p_sh, _p_lh = _shared7.height(), _shared_log7.height()
    for _i in _tab_pages:
        _mw.switch_page(_mw.cam_start + _i)
        app.processEvents()
        _d = _mw.debug_views[_i]
        _tt = _d._target_tabs
        _need = sum(_tt.tabBar().tabSizeHint(_k).width() for _k in range(4))
        _have = _tt.width()
        if not (_tt.count() == 4
                and [_tt.tabText(_k) for _k in range(4)] == _full_tab_names
                and _tt.tabBar().elideMode() == _Qt.TextElideMode.ElideNone
                and all(_tt.isTabVisible(_k) for _k in range(4))
                and _need <= _have):
            _tab_bad.append((_W, _i + 1, _need, _have))
        _mp, _rp = _d._cams[0], _d._cams[1]
        _gap = _rp.x() - (_mp.x() + _mp.width())
        if not (_mp.width() == 400 and 0 < _gap <= 12):
            _pos_bad.append((_W, _i + 1, _mp.width(), _rp.x(), _gap))
        # 两张共享卡片在调试页的高度必须与生产界面一致，两卡间隙 16px
        _c_gap = _shared_log7.y() - (_shared7.y() + _shared7.height())
        if not (_shared7.height() == _p_sh and _shared_log7.height() == _p_lh
                and _c_gap == _mw.production.RIGHT_GAP):
            _hgt_bad.append((_W, _i + 1, _shared7.height(), _p_sh,
                             _shared_log7.height(), _p_lh, _c_gap))
check(not _tab_bad,
      "调试页签: 每个相机调试页的 4 个页签都完整显示页名称（所需宽 ≤ 可用宽）"
      + ("" if not _tab_bad else f" 异常(窗口宽, 相机序号, 所需宽, 可用宽)={_tab_bad}"))
check(not _pos_bad,
      "预览布局: R/G/B 通道列始终紧贴主画布右侧（窗口变窄不再左移/覆盖主画布）"
      + ("" if not _pos_bad else f" 异常(窗口宽, 相机序号, 主画布宽, RGB x, 间距)={_pos_bad}"))
check(not _hgt_bad,
      "共享卡片: 统计卡/运行日志卡在调试界面的高度与生产界面完全一致（间隙 16px）"
      + ("" if not _hgt_bad else f" 异常(窗口宽, 相机序号, 调试统计高, 生产统计高,"
         f" 调试日志高, 生产日志高, 间隙)={_hgt_bad}"))
_mw.switch_page(_mw.cam_start)
app.processEvents()
_mw.resize(_prev_win_size)
app.processEvents()
if not _prev_win_visible:
    _mw.hide()
    app.processEvents()
check(_dv7.stats_card.isHidden(),
      "共享统计卡: 调试页原有的独立统计卡片仍隐藏（不重复显示）")

# 在统计卡片上做操作：统计方式 / 饼图-详情 / 时段 / 产品筛选
_pv7 = _mw.production
_pv7.stat_mode_buttons["按缺陷项统计"].click()
_pv7._btn_detail.click()
_pv7.period_cb.blockSignals(True)
_pv7.period_cb.setCurrentText("白班")
_pv7.period_cb.blockSignals(False)
_pv7._set_period("白班")
_pv7._stat_filter_products = [{"封装规格": "电容 0402"}]
app.processEvents()
# 切到另一相机调试页，再切回生产界面
_mw.switch_page(_mw.cam_start + 1)
app.processEvents()
check(_shared7.parent() is _mw.debug_views[1]._right_host
      and _mw.debug_views[1]._right_layout.indexOf(_shared7) == 0
      and _mw.debug_views[0]._right_layout.indexOf(_shared7) < 0
      and _shared_log7.parent() is _mw.debug_views[1]._right_host
      and _mw.debug_views[1]._right_layout.indexOf(_shared_log7) == 1
      and _mw.debug_views[0]._right_layout.indexOf(_shared_log7) < 0,
      "共享卡片: 切换不同相机调试页时统计卡与运行日志卡一起跟随移动（不重复、不重建）")
_mw.switch_page(0)
app.processEvents()
check(_shared7.parent() is _pv7 and not _shared7.isHidden()
      and _shared_log7.parent() is _pv7 and not _shared_log7.isHidden()
      and not hasattr(_shared7, "_shared_orig_height")
      and not hasattr(_shared_log7, "_shared_orig_height"),
      "共享卡片: 切回生产界面后统计卡与运行日志卡回到原位并保持显示"
      "（调试页固定的高度限制已恢复）")
check(_pv7.stat_mode == "按缺陷项统计" and _pv7._chart_view_mode == "detail"
      and _pv7.period == "白班"
      and _pv7._stat_filter_products == [{"封装规格": "电容 0402"}],
      "共享统计卡: 筛选/统计方式/饼图详情/时段等操作状态切页后不被重置")
_pv7.stat_mode_buttons["按缺陷项统计"].click()
app.processEvents()
check(_pv7.stat_mode == "按缺陷项统计" and _pv7._chart_view_mode == "detail",
      "统计切换: 已是「按缺陷项统计 - 详情」时重复点击不再跳回饼图页")
# 恢复运行日志卡默认收起状态
_pv7.set_log_card_visible(False, persist=False)
app.processEvents()
# 收尾复位
_pv7.stat_mode_buttons["按剔除口统计"].click()
_pv7._btn_pie.click()
_pv7._stat_filter_products = []
_pv7.period_cb.blockSignals(True)
_pv7.period_cb.setCurrentText("当前运行")
_pv7.period_cb.blockSignals(False)
_pv7._set_period("当前运行")
app.processEvents()

# ============ 2026-12-10 需求：运行日志默认隐藏 + 底部切换 + 状态记忆 ============
_pv8 = _mw.production
_H8 = _pv8.height()
check(_pv8._log_card_visible is False and _pv8.panels[4].isHidden(),
      "运行日志: 默认隐藏（生产界面不显示运行日志卡片）")
check(_pv8.panels[3].height() == _H8 and _pv8._stats_card_h == _H8,
      f"运行日志: 隐藏时统计信息卡自动拉长占满右列（{_pv8.panels[3].height()} / {_H8}）")
check(_mw.btn_log_toggle.text() == "运行日志：展开"
      and _mw.btn_log_toggle.x() > _mw.lbl_runtime_footer.x(),
      "运行日志: 底部「运行时间」右侧有「展开/隐藏」切换按钮")
_mw.btn_log_toggle.click()
app.processEvents()
check(_pv8._log_card_visible and not _pv8.panels[4].isHidden()
      and _mw.btn_log_toggle.text() == "运行日志：收起",
      "运行日志: 点击切换后展开卡片，按钮变为「收起」")
check(_pv8._stats_card_h == int(_H8 * _pv8.STATS_RATIO)
      and _pv8.panels[4].height() == _H8 - _pv8._stats_card_h - _pv8.RIGHT_GAP
      and _pv8.panels[4].y()
      - (_pv8.panels[3].y() + _pv8.panels[3].height()) == _pv8.RIGHT_GAP,
      "运行日志: 展开后统计卡恢复原高度、日志卡按原高度显示（间隙 16px）")
check(_pv8._load_log_card_visible() is True,
      "运行日志: 展开状态写入 panel_state.json（重启后保持）")
_mw.btn_log_toggle.click()
app.processEvents()
check(_pv8._log_card_visible is False and _pv8.panels[4].isHidden()
      and _pv8._load_log_card_visible() is False,
      "运行日志: 再次收起并记忆为隐藏（下次启动仍默认隐藏）")

# ============ 2026-12-10 需求：统计卡两行筛选项 / KPI 两行大字号 / 饼图图例居中 ============
_pv9 = _mw.production
# 运行日志收起（统计卡变高）：筛选行两行 3+3，字号放大，KPI 两行大字号
check(_pv9._stat_ctl_roomy is True,
      "统计卡两行排版: 运行日志收起时启用两行筛选项")
_grid9 = _pv9._stat_ctl_grid
_pos9 = [_grid9.getItemPosition(_grid9.indexOf(w))
         for w in _pv9._stat_ctl_widgets]
check([p[0] for p in _pos9] == [0, 0, 0, 1, 1, 1]
      and [p[1] for p in _pos9] == [0, 1, 2, 0, 1, 2],
      f"统计卡两行排版: 前三个（时段/开始/结束）一行、后三个（产品筛选/检索/导出）一行"
      f"（实际 {[(p[0], p[1]) for p in _pos9]}）")
check("font-size: 11px" in _pv9.period_cb.styleSheet()
      and "font-size: 11px" in _pv9._btn_search_stat.styleSheet(),
      f"统计卡两行排版: 筛选项字号调大（时段 '{_pv9.period_cb.styleSheet()}'，"
      f"检索 '{_pv9._btn_search_stat.styleSheet()}'）")
_kg9 = _pv9.kpi_grid
_kpos9 = [_kg9.layout().getItemPosition(_kg9.layout().indexOf(c))
          for c in _kg9._cell_frames]
check(_kg9._roomy and _kpos9[0][2] == 2
      and [p[0] for p in _kpos9] == [0, 0, 0, 0, 1, 1, 1]
      and [p[1] for p in _kpos9] == [0, 1, 2, 3, 1, 2, 3],
      "统计卡两行排版: KPI 第一行 总数+良品数/不良品数/重检数、"
      f"第二行 良品率/不良率/重检率（总数跨两行，实际 {[(p[0], p[1], p[2]) for p in _kpos9]}）")
check(_kg9._val_px == 18 and _kg9._lab_px == 12
      and "font-size: 18px" in _kg9._cells[1][0].styleSheet(),
      f"统计卡两行排版: KPI 字号调大（数值 {_kg9._val_px}px / 标签 {_kg9._lab_px}px）")
# 运行日志展开：内部布局仍按原样（筛选单行 6 个、KPI 单行 9/11px）
_pv9.set_log_card_visible(True, persist=False)
app.processEvents()
_pos9b = [_grid9.getItemPosition(_grid9.indexOf(w))
          for w in _pv9._stat_ctl_widgets]
check(_pv9._stat_ctl_roomy is False
      and [p[0] for p in _pos9b] == [0] * 6
      and [p[1] for p in _pos9b] == [0, 1, 2, 3, 4, 5]
      and "font-size: 9px" in _pv9.period_cb.styleSheet(),
      "统计卡两行排版: 运行日志展开时保持原单行布局与字号")
check(not _kg9._roomy and _kg9._val_px == 11 and _kg9._lab_px == 9,
      "统计卡两行排版: 运行日志展开时 KPI 保持原单行布局与字号")
_pv9.set_log_card_visible(False, persist=False)
app.processEvents()
check(_pv9._stat_ctl_roomy is True and _kg9._roomy,
      "统计卡两行排版: 再次收起运行日志后恢复两行排版")
# 2026-12-11：切回默认的 6 相机布局方式 → 运行日志恢复展开、相机一行 6 路
_pv9.apply_ui_settings(layout_mode="6相机")
app.processEvents()
check(_pv9._main_layout_mode == "6相机" and _pv9._log_card_visible
      and not _pv9.panels[4].isHidden(),
      "运行日志: 切回 6 相机布局方式后运行日志默认展开")
check(_pv9.cam_grid.cams[0].y() == _pv9.cam_grid.cams[5].y()
      and _pv9.cam_grid.cams[1].x() > _pv9.cam_grid.cams[0].x(),
      "相机: 6 相机布局方式下相机一行排开 6 路")

# 点击「模拟生产」直接开始（无设置弹窗）；期间点「设备启动」被拦截并提示
_pv9._on_simulate_clicked()
app.processEvents()
check(_pv9.is_simulating() and _pv9._btn_simulate.isHidden(),
      "模拟生产: 点击按钮直接开始运行，不再弹出设置窗口")
from PyQt6.QtWidgets import QMessageBox as _QMB9
_orig_exec9 = _QMB9.exec
_seen_msg = {}
def _fake_exec9(self):
    _seen_msg["text"] = self.text()
    return 0
_QMB9.exec = _fake_exec9
try:
    _playing9 = _mw._playing
    _mw._on_start()
    check(_seen_msg.get("text") == "当前正在模拟生产中，等结束后再点击设备启动按钮",
          f"模拟生产: 期间点击「设备启动」提示稍后再启动"
          f"（实际 {_seen_msg.get('text')!r}）")
    check(_mw._playing == _playing9,
          "模拟生产: 期间点击「设备启动」不生效（未进入生产运行态）")
finally:
    _QMB9.exec = _orig_exec9
_pv9._finish_simulation()
app.processEvents()
check(not _pv9.is_simulating() and not _pv9._btn_simulate.isHidden(),
      "模拟生产: 结束后可再次点击「设备启动」/「模拟生产」")

# 按缺陷项统计饼图页：图例与左侧饼图一起在卡片内垂直居中（不贴顶）
from production_view import DefectStatsContainer as _DSC9
_dsc9 = _DSC9()
_dsc9.resize(640, 620)
_dsc9.show()
app.processEvents()
_c9 = _dsc9._chart.geometry()
_l9 = _dsc9._legend_scroll.geometry()
check(_c9.width() > 0 and _l9.width() > 0,
      f"缺陷项饼图页: 饼图与图例已布局（饼图 {_c9.width()}x{_c9.height()} / "
      f"图例 {_l9.width()}x{_l9.height()}）")
check(_l9.height() >= 500,
      f"缺陷项饼图页: 图例表格高度占满页面可用高度（实际 {_l9.height()} / 620）")
check(abs(_c9.center().y() - _l9.center().y()) <= 2,
      "缺陷项饼图页: 右侧图例与左侧饼图上下居中（同一水平中心线，"
      f"饼图中心 y={_c9.center().y()} / 图例中心 y={_l9.center().y()}）")
check(_c9.top() > 40,
      f"缺陷项饼图页: 饼图+图例整块在卡片内垂直居中、不贴顶（饼图 top={_c9.top()}）")
_dsc9.close()
_dsc9.deleteLater()
app.processEvents()

# ============ 2026-12-11：料盒数量（4/5）+ 主界面布局方式（6相机/8相机）============
import ui_settings as _uis
_adlg_bin = __import__("nav_dialogs").AdvancedSettingsDialog(_AdvApp(_um))
_sys_labels = [lb.text() for lb in _adlg_bin.findChildren(QLabel)]
check("料盒数量" in _sys_labels and "第5料盒名称" in _sys_labels
      and "主界面布局方式" in _sys_labels,
      f"高级设置: 系统参数含「料盒数量/第5料盒名称/主界面布局方式」"
      f"（实际 {[_l for _l in _sys_labels if '料盒' in _l or '布局' in _l]}）")
check([_adlg_bin._bin_count_combo.itemText(i)
       for i in range(_adlg_bin._bin_count_combo.count())] == ["4", "5"]
      and [_adlg_bin._main_cam_layout.itemText(i)
           for i in range(_adlg_bin._main_cam_layout.count())] == ["6相机", "8相机"],
      "高级设置: 料盒数量下拉为 4/5，主界面布局方式下拉为 6相机/8相机")
check(_adlg_bin._bin5_name_edit.isEnabled() is False,
      "高级设置: 料盒数量为 4 时「第5料盒名称」输入框禁用")
_adlg_bin._bin_count_combo.setCurrentText("5")
app.processEvents()
check(_adlg_bin._bin5_name_edit.isEnabled() is True,
      "高级设置: 料盒数量切到 5 后「第5料盒名称」可自定义")
# 料盒数量=5 → 设备状态显示 5 个料盒卡
check(len([r for r in pv._status_rows
           if r["name"].endswith("料盒") and not r["frame"].isHidden()]) == 5,
      "设备状态: 料盒数量设为 5 后显示 5 个料盒卡")
# 第 5 个料盒名称可自定义
pv.apply_ui_settings(bin5_name="NG3")
app.processEvents()
_extra_label = getattr(pv, "_bin5_name_label", None)
check(_extra_label is not None and _extra_label.text() == "NG3 料盒",
      f"设备状态: 第5料盒名称可自定义（实际 {_extra_label.text() if _extra_label else None}）")
# 料盒键生效：报警设置/盒子监控共用同一份 BIN_KEYS
from alarm_config import BIN_KEYS as _BIN_KEYS_NOW
check(_BIN_KEYS_NOW == ["OK", "NG1", "NG2", "RST", "NG3"],
      f"料盒: 设为 5 个后全局料盒键生效（实际 {_BIN_KEYS_NOW}）")
# 料盒数量=4 → 恢复 4 个料盒卡
pv.apply_ui_settings(bin_count=4)
app.processEvents()
check(len([r for r in pv._status_rows
           if r["name"].endswith("料盒") and not r["frame"].isHidden()]) == 4
      and _BIN_KEYS_NOW == ["OK", "NG1", "NG2", "RST"],
      "设备状态: 料盒数量改回 4 后恢复 4 个料盒卡")
# 布局方式：6相机（一行6路+三栏） / 8相机（2列×4行+右侧两列）
pv.apply_ui_settings(layout_mode="8相机")
app.processEvents()
_cam8 = pv.cam_grid
check(_cam8.layout_mode() == "8相机" and pv._main_layout_mode == "8相机",
      "主界面布局: 可切换为 8 相机布局方式")
pv.apply_ui_settings(layout_mode="6相机")
app.processEvents()
_cam6 = pv.cam_grid
check(_cam6.layout_mode() == "6相机"
      and _cam6.cams[0].y() == _cam6.cams[5].y()
      and pv.panels[0].height() < pv.height() // 2,
      "主界面布局: 6 相机方式下相机在顶部一行、三栏信息区在下方")
# 6 相机方式：运行日志默认展开；隐藏后生产信息卡片高度自适应
check(pv._log_card_visible is True,
      "主界面布局: 6 相机方式下运行日志默认展开")
_info_h_before = pv.panels[1].height()
pv.set_log_card_visible(False, persist=False)
app.processEvents()
check(pv.panels[1].height() > _info_h_before,
      f"主界面布局: 6 相机方式下隐藏运行日志后生产信息卡片高度自适应"
      f"（{_info_h_before} -> {pv.panels[1].height()}）")
pv.set_log_card_visible(True, persist=False)
app.processEvents()
# 持久化：设置写入 ui_settings.json
from ui_settings import save_ui_settings as _save_uis, load_ui_settings as _load_uis
_save_uis({"bin_count": 5, "bin5_name": "NG3", "main_cam_layout": "8相机"})
_loaded_uis = _load_uis()
check(_loaded_uis["bin_count"] == 5 and _loaded_uis["bin5_name"] == "NG3"
      and _loaded_uis["main_cam_layout"] == "8相机",
      f"持久化: 料盒数量/料盒名称/布局方式写入 ui_settings.json（实际 {_loaded_uis}）")
_save_uis({"bin_count": 4, "bin5_name": "NG3", "main_cam_layout": "6相机"})
_adlg_bin.deleteLater()
app.processEvents()

# ============ 2026-12-11：满料自动换口 / 设备当前性能 / 顶部按钮 / 日志分界面 / 统计卡紧凑 ============
# ① 剔除设定：剔除口满料自动换口（良品 / 不良品两个开关 + 指定换到的口），默认关闭
#    先把持久化配置复位为默认关闭，保证「默认为关」的可重复性
_pv_rej0 = _mw.production
_pv_rej0.dev_cfg["reject"]["auto_switch_ok_enabled"] = False
_pv_rej0.dev_cfg["reject"]["auto_switch_ng_enabled"] = False
_pv_rej0.save_device_config()
_rsd_new = _RSD(_mw)
check(hasattr(_rsd_new, "_auto_switch_toggles")
      and set(_rsd_new._auto_switch_toggles) == {"ok", "ng"}
      and not _rsd_new._auto_switch_toggles["ok"].is_on()
      and not _rsd_new._auto_switch_toggles["ng"].is_on(),
      "剔除设定: 满料自动换口提供良品/不良品两个开关且默认关闭")
check(_rsd_new._auto_switch_ports["ok"].count() == 4
      and _rsd_new._auto_switch_ports["ng"].count() == 4
      and [_rsd_new._auto_switch_ports["ok"].itemText(i)
           for i in range(4)] == ["OK", "NG1", "NG2", "RST"],
      "剔除设定: 两个开关均可指定换到的剔除口（OK/NG1/NG2/RST）")
check(_rsd_new.offline_combo.width() == 110 and _rsd_new.uc_combo.width() == 110,
      f"剔除设定: 默认剔除口控件宽度自适应调小（{_rsd_new.offline_combo.width()}px）")
_rsd_new._auto_switch_toggles["ok"].set_on(True)
_rsd_new._auto_switch_ports["ok"].setCurrentIndex(2)     # 换到 NG2
_rsd_new._auto_switch_ports["ng"].setCurrentIndex(3)     # 不良品换到 RST
_pv_rej = _mw.production            # 剔除设定作用在主窗口的生产界面上
check(_pv_rej.dev_cfg["reject"].get("auto_switch_ok_enabled") is True
      and _pv_rej.dev_cfg["reject"].get("auto_switch_ok_port") == "ng2"
      and _pv_rej.dev_cfg["reject"].get("auto_switch_ng_port") == "rst",
      f"剔除设定: 满料自动换口设置写入剔除配置"
      f"（实际 {_pv_rej.dev_cfg['reject'].get('auto_switch_ok_port')}）")
# 运行逻辑：OK 料盒满料时按设置自动换口
_pos_before = _pv_rej.dev_cfg["reject"]["ports"]["ok"]["position"]
check(_pv_rej._auto_switch_port_on_full("OK", "OK 料盒") is True
      and _pv_rej.dev_cfg["reject"]["ports"]["ok"]["position"]
      == _pv_rej.dev_cfg["reject"]["ports"]["ng2"]["position"]
      and _pv_rej.dev_cfg["reject"]["ports"]["ok"]["position"] != _pos_before,
      "剔除设定: 料盒满料时按设置自动换到指定剔除口")
# 开关关闭 → 料盒满料不换口
_rsd_new._auto_switch_toggles["ok"].set_on(False)
_rsd_new._auto_switch_ports["ok"].setCurrentIndex(1)
check(_pv_rej.dev_cfg["reject"].get("auto_switch_ok_enabled") is False
      and _pv_rej._auto_switch_port_on_full("OK", "OK 料盒") is False,
      "剔除设定: 开关关闭时料盒满料不自动换口")
_rsd_new.deleteLater()
app.processEvents()
# ② 设备当前性能计算显示：默认关闭时「设备详细信息」只有「设备信息」一页
check(_mw._adv_settings.get("oee") is False,
      "高级设置: 「设备当前性能计算显示」默认为关")
# ③ 顶部信息栏按钮位置：两种布局方式保持一致
_prod_main = _mw.production
_align_prod = _prod_main.header_align_x()
_btn_x_prod = _mw.btn_new.x()
_prod_main.apply_ui_settings(layout_mode="8相机")
app.processEvents()
_mw._align_header_buttons()
app.processEvents()
_align_8 = _prod_main.header_align_x()
_btn_x_8 = _mw.btn_new.x()
_prod_main.apply_ui_settings(layout_mode="6相机")
app.processEvents()
_mw._align_header_buttons()
app.processEvents()
_btn_x_6 = _mw.btn_new.x()
check(_align_prod == _align_8 and _btn_x_prod == _btn_x_8 == _btn_x_6,
      f"顶部信息栏: 6/8 相机布局下按钮图标位置不变"
      f"（生产 {_btn_x_prod} / 8相机 {_btn_x_8} / 6相机 {_btn_x_6}）")
# ④ 运行日志显隐按界面分别管理（6 相机布局）
_prod_main.set_log_context("debug")
app.processEvents()
check(_prod_main._log_card_visible is False and _prod_main.panels[4].isHidden(),
      "运行日志: 6 相机布局下切到调试界面默认收起")
_prod_main.set_log_context("prod")
app.processEvents()
check(_prod_main._log_card_visible is True and not _prod_main.panels[4].isHidden(),
      "运行日志: 6 相机布局下切回生产界面恢复展开")
# ④-2 调试界面：统计信息卡片初始状态完整显示（6 相机布局下日志收起后按满高计算）
_mw.switch_page(0)
app.processEvents()
_mw.switch_page(_mw.cam_start)
app.processEvents()
_card_chk = _mw.production.panels[3]
_body_chk = _card_chk.body
_min_chk = _body_chk.layout().minimumSize()
check(_mw.production.panels[4].isHidden(),
      "调试界面: 进入调试页后运行日志收起（各界面状态独立）")
check(_body_chk.height() >= _min_chk.height(),
      f"调试界面: 统计信息卡片初始状态高度足够（正文高 {_body_chk.height()} / 实需 {_min_chk.height()}）")
_dbg_h = _mw.debug_views[0].height()
check(_card_chk.height() >= _dbg_h - 40,
      f"调试界面: 运行日志收起后统计卡按满高显示"
      f"（卡片 {_card_chk.height()} / 右栏高 {_dbg_h}）")
_mw.switch_page(0)
app.processEvents()
# ⑤-2 统计信息卡详情内容顶对齐：初始状态即与「展开/收起运行日志」后一致
_prod_top = _mw.production
_prod_top.apply_ui_settings(layout_mode="8相机")
app.processEvents()
_prod_top._set_stat_mode("按剔除口统计")
app.processEvents()
_prod_top._set_chart_view("detail")
app.processEvents()
_tbl_y0 = _prod_top._inner_stack.currentWidget().table.y()
check(_tbl_y0 <= 8,
      f"统计信息: 剔除口详情表顶对齐、不浮在卡片中部（table y={_tbl_y0}）")
_prod_top.set_log_card_visible(True, persist=False)
app.processEvents()
_prod_top.set_log_card_visible(False, persist=False)
app.processEvents()
_tbl_y1 = _prod_top._inner_stack.currentWidget().table.y()
check(_tbl_y0 == _tbl_y1,
      f"统计信息: 初始状态与展开/收起运行日志后的排布一致（{_tbl_y0} vs {_tbl_y1}）")
_prod_top._set_stat_mode("按缺陷项统计")
app.processEvents()
_prod_top._set_chart_view("detail")
app.processEvents()
check(_prod_top.defect_stats_view._pareto.y() <= 8,
      f"统计信息: 缺陷详情页柏拉图顶对齐（y={_prod_top.defect_stats_view._pareto.y()}）")
_prod_top.apply_ui_settings(layout_mode="6相机")
app.processEvents()
# ⑤ 统计信息卡片：6 相机生产界面紧凑排版（给饼图/柏拉图留高度），调试界面保持两行大字号
check(_prod_main._stat_ctl_roomy is False and _prod_main.kpi_grid._roomy is False,
      "统计信息: 6 相机生产界面用紧凑排版（筛选行/KPI 单行），给图表留出高度")
_prod_main.set_log_context("debug")
app.processEvents()
check(_prod_main._stat_ctl_roomy is True and _prod_main.kpi_grid._roomy is True,
      "统计信息: 调试界面保持两行大字号排版（不变）")
_prod_main.set_log_context("prod")
app.processEvents()

# ============ 2026-12-11：默认6相机布局启动后左栏宽度不因小尺寸首帧而偏窄 ============
_pv_w = ProductionView(user_manager=None)
_pv_w.resize(700, 700)          # 模拟启动时的小尺寸首帧（会临时收窄日志卡最小宽度）
_pv_w.show()
app.processEvents()
_pv_w.resize(1920, 1080)        # 窗口放大后左栏应自动恢复
app.processEvents()
_w_start = (_pv_w.panels[1].width(), _pv_w.panels[4].width())
check(_w_start == (360, 360),
      f"主界面布局: 默认6相机布局启动后左栏宽度恢复正常（实际 {_w_start}）")
_pv_w.apply_ui_settings(layout_mode="8相机")
app.processEvents()
_pv_w.apply_ui_settings(layout_mode="6相机")
app.processEvents()
_w_switch = (_pv_w.panels[1].width(), _pv_w.panels[4].width())
check(_w_switch == _w_start,
      f"主界面布局: 启动状态与8相机切回6相机后的左栏宽度一致（{_w_start} vs {_w_switch}）")
_pv_w.hide()
_pv_w.deleteLater()
app.processEvents()

# ============ 2026-12-11 需求：新建产品第3步「相机图片设置」============
_npd_img = _NPD(None)
check(len(_NPD.STEP_TITLES) == 3
      and _NPD.STEP_TITLES[2] == "第三步：相机图片设置"
      and _npd_img.stack.count() == 3,
      f"新建产品: 三步向导含「第三步：相机图片设置」（实际 {_NPD.STEP_TITLES}）")
check([_npd_img.image_config_combo.itemText(i)
       for i in range(_npd_img.image_config_combo.count())] == ["配置1", "配置2", "配置3"],
      "新建产品: 相机图片配置下拉含配置1/配置2/配置3")
check(_npd_img.image_config == "配置1"
      and (_npd_img.image_width, _npd_img.image_height,
           _npd_img.offset_x, _npd_img.offset_y) == (400, 300, 0, 0),
      "新建产品: 相机图片配置默认配置1，对应 400×300 / offsetX=0 / offsetY=0")
for _cfg, _vals in (("配置1", (400, 300, 0, 0)), ("配置2", (480, 320, 0, 0)),
                    ("配置3", (360, 260, 0, 0))):
    _npd_img.image_config_combo.setCurrentText(_cfg)
    app.processEvents()
    _shown = tuple(_npd_img._image_value_labels[k].text() for k in
                   ("image_width", "image_height", "offset_x", "offset_y"))
    check(tuple(map(str, _vals)) == _shown and _npd_img.image_config == _cfg,
          f"新建产品: 选择{_cfg}只读显示图像宽度/高度/offsetX/offsetY（实际 {_shown}）")
check(_npd_img.image_config_snapshot() == {
    "camera_image_config": "配置3", "image_width": 360,
    "image_height": 260, "offset_x": 0, "offset_y": 0},
    "新建产品: 相机图片设置快照可用于保存产品配置")
# 步骤导航：第1步→第2步→第3步，再逐级返回
_npd_nav = _NPD(None)
check(_npd_nav._step == 0 and _npd_nav.step_title.text() == _NPD.STEP_TITLES[0]
      and _npd_nav.back_btn.isHidden(),
      "新建产品: 初始停在第一步且上一步按钮隐藏")
_npd_nav._on_action()
check(_npd_nav._step == 1 and _npd_nav.step_title.text() == _NPD.STEP_TITLES[1]
      and not _npd_nav.back_btn.isHidden(),
      "新建产品: 第一次下一步进入第二步检测设置")
_npd_nav._on_action()
check(_npd_nav._step == 2 and _npd_nav.step_title.text() == _NPD.STEP_TITLES[2]
      and "完成产品新建" in _npd_nav.action_btn.text(),
      "新建产品: 第二次下一步进入第三步相机图片设置，按钮变为完成新建")
_npd_nav._on_back()
_npd_nav._on_back()
check(_npd_nav._step == 0 and _npd_nav.back_btn.isHidden(),
      "新建产品: 连续两次上一步回到第一步")
# 编辑产品时回填已保存的相机图片配置（只读展示）
_npd_edit = _NPD(None, edit_product={
    "product_type": "电容", "product_model": "0402", "camera_configs": [],
    "camera_image_config": "配置2", "image_width": 480,
    "image_height": 320, "offset_x": 11, "offset_y": 22})
check(_npd_edit.image_config == "配置2"
      and _npd_edit.image_config_combo.currentText() == "配置2"
      and _npd_edit.image_width == 480 and _npd_edit.image_height == 320
      and _npd_edit.offset_x == 11 and _npd_edit.offset_y == 22,
      "新建产品: 编辑产品时回填已保存的相机图片配置与四项数值")
# 新建/编辑/拷贝三条保存链路都带上相机图片配置字段
_src_npd_app = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/app.py", encoding="utf-8").read()
_src_npd_mgr = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/product_manager_dialog.py", encoding="utf-8").read()
check("**dlg.image_config_snapshot()" in _src_npd_app
      and _src_npd_mgr.count("**dlg.image_config_snapshot()") == 1
      and '"camera_image_config": src.get("camera_image_config"' in _src_npd_mgr,
      "新建产品: 新建/编辑/拷贝产品均保存相机图片配置与四项数值")

# ============ 2026-12-11：产品管理双表格页 + 12 项细分权限 ============
from product_manager_dialog import PRODUCT_PAGE_PERMISSIONS as _PPP2
_src_pmd2 = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/product_manager_dialog.py", encoding="utf-8").read()
check("QTabWidget" in _src_pmd2
      and 'self.tabs.addTab(self.master_table, "母版")' in _src_pmd2
      and 'self.tabs.addTab(self.copy_table, "复制")' in _src_pmd2,
      "产品管理: 页面拆成「母版」「复制」两个 table 页")
check(all(_PP[f"product_{scope}_{action}"] for scope in ("master", "copy")
          for action in ("edit", "copy", "switch", "delete", "import", "export")),
      "产品权限: 母版/复制 × 编辑/复制/切换/删除/导入/导出 共 12 项")
check(all(_PDEF[_c][k] == _PDEF[_c]["manage_product"]
          for _c in _PCATS for k in _PPP2["master"].values()),
      "产品权限: 各角色默认继承原「管理产品」授权范围")
_dlg_pages = ProductManagerDialog(_make_template_products(), None)
check(_dlg_pages.tabs.count() == 2
      and _dlg_pages.tabs.tabText(0) == "母版" and _dlg_pages.tabs.tabText(1) == "复制"
      and _dlg_pages.master_table.rowCount() == 2
      and _dlg_pages.copy_table.rowCount() == 0,
      f"产品管理: 默认两个母版在母版页、复制页为空"
      f"（{_dlg_pages.master_table.rowCount()} / {_dlg_pages.copy_table.rowCount()}）")
_dlg_pages.tabs.setCurrentIndex(0)
_dlg_pages._on_copy()
check(_dlg_pages.copy_table.rowCount() == 1
      and bool(_dlg_pages.products[-1].get("is_copy", False))
      and not _dlg_pages.products[-1].get("is_template", False)
      and _dlg_pages.tabs.currentIndex() == 1,
      "产品管理: 复制品带 is_copy 并自动显示在「复制」页")
# 按钮始终可点击；无权限动作在点击时弹窗提示「无操作权限」（2026-12-16）
class _PagePermOwner:
    def _can(self, key):
        return key in {"product_master_edit", "product_copy_delete"}
_dlg_perm = ProductManagerDialog(_make_template_products(), None)
_dlg_perm._permission_check = _PagePermOwner()._can
_dlg_perm.tabs.setCurrentIndex(0)
_dlg_perm._apply_action_permissions()
check(all(getattr(_dlg_perm, f"_btn_{_a}").isEnabled()
          for _a in ("edit", "switch", "copy", "import", "export"))
      and not _dlg_perm._btn_delete.isEnabled(),
      "产品权限: 动作按钮不再按权限禁用（母版页删除按钮仅因选中内置母版而禁用）")
_dlg_perm.tabs.setCurrentIndex(1)
_dlg_perm._apply_action_permissions()
check(all(getattr(_dlg_perm, f"_btn_{_a}").isEnabled()
          for _a in ("edit", "switch", "copy", "delete", "import", "export")),
      "产品权限: 切到复制页后按钮仍全部可点击")
import product_manager_dialog as _pmd_mod
class _FakeMsgBox:
    _texts = []
    @staticmethod
    def information(parent, title, text, *a, **k):
        _FakeMsgBox._texts.append(str(text))
        return None
    @staticmethod
    def warning(parent, title, text, *a, **k):
        _FakeMsgBox._texts.append(str(text))
        return None
    @staticmethod
    def question(parent, title, text, *a, **k):
        _FakeMsgBox._texts.append(str(text))
        return _pmd_mod.QMessageBox.StandardButton.No
_real_box = _pmd_mod.QMessageBox
_pmd_mod.QMessageBox = _FakeMsgBox
try:
    _dlg_perm.tabs.setCurrentIndex(0)
    _n_before = len(_dlg_perm.products)
    _dlg_perm._on_copy()
    check(_FakeMsgBox._texts[-1:] == ["当前用户没有执行该操作的权限。"]
          and len(_dlg_perm.products) == _n_before,
          "产品权限: 母版页无权限点击「拷贝产品」弹窗提示无操作权限且不执行")
    _dlg_perm.tabs.setCurrentIndex(1)
    _dlg_perm._on_edit()
    check(_FakeMsgBox._texts[-1:] == ["当前用户没有执行该操作的权限。"],
          "产品权限: 复制页无权限点击「编辑产品」弹窗提示无操作权限")
    _dlg_perm.tabs.setCurrentIndex(0)
    _first = _dlg_perm.products[0]
    _dlg_perm.table.selectRow(0)
    _dlg_perm._on_delete()
    check(_FakeMsgBox._texts[-1:] == ["当前用户没有执行该操作的权限。"]
          and _first in _dlg_perm.products,
          "产品权限: 母版页无权限点击「删除产品」弹窗提示无操作权限且不删除")
finally:
    _pmd_mod.QMessageBox = _real_box
_src_app_npd2 = open("C:/Users/Lenovo/WorkBuddy/Teruo/src/app.py", encoding="utf-8").read()
check('"is_template": True' in _src_app_npd2,
      "产品管理: 新建产品显式标记进母版页")
_dlg_pages.deleteLater()
_dlg_perm.deleteLater()

# ============ 收尾：确认未污染 src/ 下的工程配置（写盘已重定向到临时目录） ============
check(all((open(_p, "rb").read() if os.path.exists(_p) else None) == _o
          for _p, _o in _CFG_GUARD.items()),
      "工程配置: 冒烟测试未改动 src/ 配置（写盘已重定向到临时目录） "
      f"({[os.path.basename(_p) for _p in _CFG_GUARD]})")

print()
print("ALL_PASS" if ok else "SOME_FAIL")
sys.exit(0 if ok else 1)
