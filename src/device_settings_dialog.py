"""设备设置 / 触发设定 / 剔除设定 三个非模态设置窗口。

均为非模态对话框（show 而非 exec），置顶浮于生产运行 / 调试界面之上；
控件改动实时驱动 ProductionView 的模拟数据（直接接入模拟数据）。

UI 风格与「报警设置」保持一致：橙色选中标签页、蓝色标题分区框、统一宽度的
数值输入框、底部统一风格的「关闭」按钮；运行时自动跟随暗 / 亮主题。
"""

from PyQt6.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel,
    QDoubleSpinBox, QSpinBox, QComboBox, QCheckBox, QPushButton, QTabWidget,
    QGroupBox, QFrame, QGridLayout, QLineEdit, QMessageBox, QScrollArea,
    QStackedWidget, QRadioButton, QButtonGroup,
)
from PyQt6.QtCore import Qt

from styles import COLORS
from components import ToggleSwitch
from camera_scope import VISIBLE_CAMERA_COUNT


# 数值输入框统一宽度，保证对齐美观（与报警设置一致）
_SPIN_W = 150


def _tab_style():
    """标签页（QTabWidget）样式：选中标签用强调橙、未选中用卡片灰，契合整体风格。"""
    return (
        f"QTabWidget::pane {{ border: 1px solid {COLORS['border']}; "
        f"border-radius: 6px; top: -1px; background: {COLORS['bg_panel']}; }}"
        f"QTabBar::tab {{ background: {COLORS['bg_card']}; color: {COLORS['text_secondary']}; "
        f"padding: 7px 16px; font-size: 12px; "
        f"border: 1px solid {COLORS['border']}; border-bottom: none; "
        f"border-top-left-radius: 5px; border-top-right-radius: 5px; }}"
        f"QTabBar::tab:hover {{ color: {COLORS['text_primary']}; }}"
        f"QTabBar::tab:selected {{ background: {COLORS['accent_orange']}; "
        f"color: white; font-weight: bold; }}"
        f"QTabBar::tab:!selected {{ margin-top: 2px; }}"
    )


def _section_box(title_text):
    """蓝色标题分区框（与报警设置一致的 QGroupBox 样式）。"""
    box = QGroupBox(title_text)
    box.setStyleSheet(
        f"QGroupBox {{ color: {COLORS['accent_blue']}; font-size: 13px; font-weight: bold; "
        f"border: 1px solid {COLORS['border']}; border-radius: 6px; "
        f"margin-top: 8px; padding: 6px 8px 8px 8px; }}"
        f"QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; }}")
    inner = QVBoxLayout(box)
    inner.setContentsMargins(10, 14, 10, 10)
    inner.setSpacing(8)
    return box, inner


def _hint():
    hint = QLabel("改动即时生效，并同步到运行模拟数据。")
    hint.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 11px;")
    return hint


def _action_btn(text):
    """操作类按钮（运行 / 停止 / 正转 / 反转 / 启动 / 停止）统一中性样式。"""
    btn = QPushButton(text)
    btn.setMinimumHeight(30)
    btn.setStyleSheet(f"""
        QPushButton {{
            background-color: {COLORS['bg_card']}; color: {COLORS['text_primary']};
            border: 1px solid {COLORS['border']}; border-radius: 4px;
            font-size: 12px; padding: 4px 14px;
        }}
        QPushButton:hover {{ border-color: {COLORS['accent_orange']}; color: {COLORS['accent_orange']}; }}
        QPushButton:disabled {{ color: {COLORS['text_secondary']}; }}
    """)
    return btn


def _active_style(btn, active):
    """高亮当前激活的操作按钮（运行 / 正转等）。"""
    if active:
        btn.setStyleSheet(
            f"QPushButton {{ background-color: {COLORS['accent_orange']}; color: white; "
            f"border: 1px solid {COLORS['accent_orange']}; border-radius: 4px; "
            f"font-size: 12px; padding: 4px 14px; }}")
    else:
        btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLORS['bg_card']}; color: {COLORS['text_primary']};
                border: 1px solid {COLORS['border']}; border-radius: 4px;
                font-size: 12px; padding: 4px 14px;
            }}
            QPushButton:hover {{ border-color: {COLORS['accent_orange']}; color: {COLORS['accent_orange']}; }}
        """)


class DeviceSettingsDialog(QDialog):
    """设备设置：DD马达 / 振动盘 / 高压静电 / 负压 四类参数，各占一个标签页。"""

    def __init__(self, mw):
        super().__init__(mw)
        self.mw = mw
        self.pv = mw.production
        self.setWindowTitle("设备设置")
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        self.setMinimumSize(480, 500)
        self.setStyleSheet(f"QDialog {{ background-color: {COLORS['bg_panel']}; }}")
        self._build()
        self._load()
        self._apply_spin_style()

    # ---- 构建 ----
    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)

        tabs = self.tabs = QTabWidget()
        tabs.setStyleSheet(_tab_style())
        tabs.addTab(self._tab_dd(), "DD马达")
        tabs.addTab(self._tab_vib(), "振动盘")
        tabs.addTab(self._tab_esd(), "高压静电")
        tabs.addTab(self._tab_np(), "负压")
        lay.addWidget(tabs, 1)

        lay.addWidget(_hint())

        apply_btn = QPushButton("应用")
        apply_btn.setFixedWidth(90)
        apply_btn.setStyleSheet(
            f"background-color: {COLORS['accent_blue']}; color: white; "
            f"border-radius: 4px; padding: 6px 20px; font-size: 13px;")
        apply_btn.clicked.connect(self._on_apply)
        save = QPushButton("保存")
        save.setFixedWidth(90)
        save.setStyleSheet(
            f"background-color: {COLORS['accent_orange']}; color: white; "
            f"border-radius: 4px; padding: 6px 20px; font-size: 13px;")
        save.clicked.connect(self._on_save)
        close = QPushButton("关闭")
        close.setFixedWidth(90)
        close.setStyleSheet(
            f"background-color: {COLORS['bg_card']}; color: {COLORS['text_primary']}; "
            f"border: 1px solid {COLORS['border']}; border-radius: 4px; "
            f"padding: 6px 20px; font-size: 13px;")
        close.clicked.connect(self.close)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(apply_btn)
        row.addWidget(save)
        row.addWidget(close)
        lay.addLayout(row)

    # —— DD 马达 ——
    def _tab_dd(self):
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(8)

        # 运行参数
        box, inner = _section_box("DD马达运行参数")

        # 运行模式：一行三按钮（生产运行 / 玻璃清洁 / 点动旋转），默认「生产运行」
        self._dd_mode = "生产运行"
        mode_row = QHBoxLayout()
        mode_row.setSpacing(8)
        mode_lbl = QLabel("运行模式：")
        mode_lbl.setStyleSheet(f"color: {COLORS['text_primary']}; font-size: 12px;")
        mode_row.addWidget(mode_lbl)
        self._mode_btns = []
        for name in ("生产运行", "玻璃清洁", "点动旋转"):
            b = _action_btn(name)
            b.clicked.connect(lambda _checked=False, n=name: self._set_dd_mode(n))
            mode_row.addWidget(b)
            self._mode_btns.append(b)
        mode_row.addStretch(1)
        inner.addLayout(mode_row)

        # 三种工作模式的参数页（堆叠），各含转速输入 + 运行/停止/正转/反转
        self._dd_run_btns = []
        self._dd_stop_btns = []
        self._dd_fwd_btns = []
        self._dd_rev_btns = []

        self.sb_prod = QDoubleSpinBox()
        self.sb_prod.setFixedWidth(_SPIN_W)
        self.sb_prod.setRange(0.0, 60.0)
        self.sb_prod.setSingleStep(0.5)
        self.sb_prod.setSuffix(" RPM")
        self.sb_prod.valueChanged.connect(self._apply)

        self.sb_clean = QDoubleSpinBox()
        self.sb_clean.setFixedWidth(_SPIN_W)
        self.sb_clean.setRange(0.0, 60.0)
        self.sb_clean.setSingleStep(0.5)
        self.sb_clean.setSuffix(" RPM")
        self.sb_clean.valueChanged.connect(self._apply)

        self.sb_jog = QDoubleSpinBox()
        self.sb_jog.setFixedWidth(_SPIN_W)
        self.sb_jog.setRange(0.0, 60.0)
        self.sb_jog.setSingleStep(0.5)
        self.sb_jog.setSuffix(" RPM")
        self.sb_jog.valueChanged.connect(self._apply)

        self.dd_stack = QStackedWidget()
        self.dd_stack.addWidget(
            self._dd_mode_page("生产运行", self.sb_prod, "目标转速"))
        self.dd_stack.addWidget(
            self._dd_mode_page("玻璃清洁", self.sb_clean, "目标转速"))
        self.dd_stack.addWidget(
            self._dd_mode_page("点动旋转", self.sb_jog, "点动转速"))
        inner.addWidget(self.dd_stack)

        outer.addWidget(box)

        # 高级参数：初始频率 / 间隔 / 累加量（需点击「保存」生效）
        adv_box, adv_inner = _section_box("高级参数")
        af = QFormLayout()
        af.setContentsMargins(0, 0, 0, 0)
        af.setSpacing(6)
        self.sb_dd_freq = QSpinBox()
        self.sb_dd_freq.setFixedWidth(180)
        self.sb_dd_freq.setRange(0, 999999)
        self.sb_dd_freq.setSuffix(" Pulse")
        af.addRow("初始频率", self.sb_dd_freq)
        self.sb_dd_interval = QSpinBox()
        self.sb_dd_interval.setFixedWidth(180)
        self.sb_dd_interval.setRange(0, 60000)
        self.sb_dd_interval.setSuffix(" ms")
        af.addRow("间隔", self.sb_dd_interval)
        self.sb_dd_accum = QSpinBox()
        self.sb_dd_accum.setFixedWidth(180)
        self.sb_dd_accum.setRange(0, 999999)
        self.sb_dd_accum.setSuffix(" Pulse")
        af.addRow("累加量", self.sb_dd_accum)
        adv_inner.addLayout(af)
        adv_note = QLabel("修改后请点击「保存」生效。")
        adv_note.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 11px;")
        adv_inner.addWidget(adv_note)
        outer.addWidget(adv_box)

        outer.addStretch(1)
        return w

    # —— 振动盘 ——
    def _tab_vib(self):
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(8)

        # 供料速度（驱动每节拍产能）
        box, inner = _section_box("供料设置")
        f = QFormLayout()
        f.setContentsMargins(0, 0, 0, 0)
        f.setSpacing(6)
        self.sb_vib = QSpinBox()
        self.sb_vib.setFixedWidth(_SPIN_W)
        # 供料速度：单位 Pcs/Min（示例值 12000），运行时按播放节拍折算为每节拍产品数
        self.sb_vib.setRange(1, 999999)
        self.sb_vib.setSuffix(" Pcs/Min")
        self.sb_vib.valueChanged.connect(self._apply)
        f.addRow("供料速度", self.sb_vib)
        inner.addLayout(f)
        outer.addWidget(box)

        # 圆振
        rbox, rinner = _section_box("圆振")
        rf = QFormLayout()
        rf.setContentsMargins(0, 0, 0, 0)
        rf.setSpacing(6)
        self.sb_round_v = QDoubleSpinBox()
        self.sb_round_v.setFixedWidth(_SPIN_W)
        self.sb_round_v.setRange(0.0, 220.0)
        self.sb_round_v.setSingleStep(0.5)
        self.sb_round_v.setSuffix(" V")
        self.sb_round_v.valueChanged.connect(self._apply)
        rf.addRow("电压", self.sb_round_v)
        rinner.addLayout(rf)
        self.btn_round_start = _action_btn("启动")
        self.btn_round_stop = _action_btn("停止")
        self.btn_round_start.clicked.connect(self._round_start)
        self.btn_round_stop.clicked.connect(self._round_stop)
        rrow = QHBoxLayout()
        rrow.setSpacing(8)
        rrow.addWidget(self.btn_round_start)
        rrow.addWidget(self.btn_round_stop)
        rrow.addStretch(1)
        rinner.addLayout(rrow)
        outer.addWidget(rbox)

        # 直振
        lbox, linner = _section_box("直振")
        lf = QFormLayout()
        lf.setContentsMargins(0, 0, 0, 0)
        lf.setSpacing(6)
        self.sb_line_v = QDoubleSpinBox()
        self.sb_line_v.setFixedWidth(_SPIN_W)
        self.sb_line_v.setRange(0.0, 220.0)
        self.sb_line_v.setSingleStep(0.5)
        self.sb_line_v.setSuffix(" V")
        self.sb_line_v.valueChanged.connect(self._apply)
        lf.addRow("电压", self.sb_line_v)
        linner.addLayout(lf)
        self.btn_line_start = _action_btn("启动")
        self.btn_line_stop = _action_btn("停止")
        self.btn_line_start.clicked.connect(self._line_start)
        self.btn_line_stop.clicked.connect(self._line_stop)
        lrow = QHBoxLayout()
        lrow.setSpacing(8)
        lrow.addWidget(self.btn_line_start)
        lrow.addWidget(self.btn_line_stop)
        lrow.addStretch(1)
        linner.addLayout(lrow)
        outer.addWidget(lbox)

        outer.addStretch(1)
        return w

    # —— 高压静电 ——
    def _tab_esd(self):
        w = QWidget()
        box, inner = _section_box("高压静电")
        f = QFormLayout()
        f.setContentsMargins(0, 0, 0, 0)
        f.setSpacing(6)
        self.sb_esd = QDoubleSpinBox()
        self.sb_esd.setFixedWidth(_SPIN_W)
        self.sb_esd.setRange(0.0, 5.0)
        self.sb_esd.setSingleStep(0.1)
        self.sb_esd.setSuffix(" KV")
        self.sb_esd.valueChanged.connect(self._apply)
        self.sb_esd_lo = QDoubleSpinBox()
        self.sb_esd_lo.setFixedWidth(_SPIN_W)
        self.sb_esd_lo.setRange(0.0, 5.0)
        self.sb_esd_lo.setSingleStep(0.1)
        self.sb_esd_lo.setSuffix(" KV")
        self.sb_esd_lo.valueChanged.connect(self._apply)
        self.sb_esd_hi = QDoubleSpinBox()
        self.sb_esd_hi.setFixedWidth(_SPIN_W)
        self.sb_esd_hi.setRange(0.0, 5.0)
        self.sb_esd_hi.setSingleStep(0.1)
        self.sb_esd_hi.setSuffix(" KV")
        self.sb_esd_hi.valueChanged.connect(self._apply)
        f.addRow("目标电压", self.sb_esd)
        f.addRow("报警下限", self.sb_esd_lo)
        f.addRow("报警上限", self.sb_esd_hi)
        inner.addLayout(f)

        # 运行控制：通电 / 断电（玻璃清洁前需先断电，由生产界面「玻璃清洁」按钮做安全判断）
        ctrl_box, ctrl_inner = _section_box("运行控制")
        self.btn_esd_on = _action_btn("通电")
        self.btn_esd_off = _action_btn("断电")
        self.btn_esd_on.clicked.connect(self._esd_on)
        self.btn_esd_off.clicked.connect(self._esd_off)
        esd_row = QHBoxLayout()
        esd_row.setSpacing(8)
        esd_row.addWidget(self.btn_esd_on)
        esd_row.addWidget(self.btn_esd_off)
        esd_row.addStretch(1)
        ctrl_inner.addLayout(esd_row)

        outer = QVBoxLayout(w)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(box)
        outer.addWidget(ctrl_box)
        outer.addStretch(1)
        return w

    # —— 高压静电 运行控制 ——
    def _esd_on(self):
        cfg = self.pv.dev_cfg["hv_esd"]
        cfg["powered"] = True
        self._refresh_esd_btns()
        self.pv.log_operation(getattr(self.pv, "_op_user", "操作员"), "高压静电：通电")

    def _esd_off(self):
        cfg = self.pv.dev_cfg["hv_esd"]
        cfg["powered"] = False
        self._refresh_esd_btns()
        self.pv.log_operation(getattr(self.pv, "_op_user", "操作员"), "高压静电：断电")

    def _refresh_esd_btns(self):
        cfg = self.pv.dev_cfg["hv_esd"]
        powered = bool(cfg.get("powered", True))
        _active_style(self.btn_esd_on, powered)
        _active_style(self.btn_esd_off, not powered)

    # —— 负压 ——
    def _tab_np(self):
        w = QWidget()
        box, inner = _section_box("负压")
        f = QFormLayout()
        f.setContentsMargins(0, 0, 0, 0)
        f.setSpacing(6)
        self.sb_np = QDoubleSpinBox()
        self.sb_np.setFixedWidth(_SPIN_W)
        self.sb_np.setRange(0.0, 0.50)
        self.sb_np.setSingleStep(0.01)
        self.sb_np.setSuffix(" MPa")
        self.sb_np.valueChanged.connect(self._apply)
        self.sb_np_lo = QDoubleSpinBox()
        self.sb_np_lo.setFixedWidth(_SPIN_W)
        self.sb_np_lo.setRange(0.0, 0.50)
        self.sb_np_lo.setSingleStep(0.01)
        self.sb_np_lo.setSuffix(" MPa")
        self.sb_np_lo.valueChanged.connect(self._apply)
        self.sb_np_hi = QDoubleSpinBox()
        self.sb_np_hi.setFixedWidth(_SPIN_W)
        self.sb_np_hi.setRange(0.0, 0.50)
        self.sb_np_hi.setSingleStep(0.01)
        self.sb_np_hi.setSuffix(" MPa")
        self.sb_np_hi.valueChanged.connect(self._apply)
        f.addRow("目标压力", self.sb_np)
        f.addRow("报警下限", self.sb_np_lo)
        f.addRow("报警上限", self.sb_np_hi)
        inner.addLayout(f)
        outer = QVBoxLayout(w)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(box)
        outer.addStretch(1)
        return w

    # ---- DD 马达运行模式 ----
    _DD_MODES = ("生产运行", "玻璃清洁", "点动旋转")

    def _set_dd_mode(self, name):
        """切换 DD 马达工作模式（默认「生产模式」），切到对应参数页并同步到模拟转速。"""
        if name not in self._DD_MODES:
            name = "生产运行"
        self._dd_mode = name
        self.dd_stack.setCurrentIndex(self._DD_MODES.index(name))
        self._highlight_mode_btns()
        self.pv.dev_cfg["dd_motor"]["mode"] = name
        # 把当前模式的目标转速同步到「旋转盘」模拟转速并刷新运行态显示
        self._apply()

    def _highlight_mode_btns(self):
        """高亮当前选中的运行模式按钮。"""
        for b in self._mode_btns:
            _active_style(b, b.text() == self._dd_mode)

    def _dd_mode_page(self, name, spinbox, label_text):
        """单个工作模式的参数页：转速输入（目标转速 / 点动转速）+ 运行/停止/正转/反转。"""
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)

        f = QFormLayout()
        f.setContentsMargins(0, 0, 0, 0)
        f.setSpacing(6)
        f.addRow(label_text, spinbox)
        v.addLayout(f)

        op = QHBoxLayout()
        op.setSpacing(8)
        b_run = _action_btn("运行")
        b_stop = _action_btn("停止")
        b_fwd = _action_btn("正转")
        b_rev = _action_btn("反转")
        b_run.clicked.connect(self._dd_run)
        b_stop.clicked.connect(self._dd_stop)
        b_fwd.clicked.connect(self._dd_fwd)
        b_rev.clicked.connect(self._dd_rev)
        self._dd_run_btns.append(b_run)
        self._dd_stop_btns.append(b_stop)
        self._dd_fwd_btns.append(b_fwd)
        self._dd_rev_btns.append(b_rev)
        op.addWidget(b_run)
        op.addWidget(b_stop)
        op.addStretch(1)
        op.addWidget(b_fwd)
        op.addWidget(b_rev)
        v.addLayout(op)
        return page

    # ---- DD 马达操作 ----
    def _dd_run(self):
        self.pv.dev_cfg["dd_motor"]["running"] = True
        self._log_dd("运行")
        self._refresh_dd_btns()

    def _dd_stop(self):
        self.pv.dev_cfg["dd_motor"]["running"] = False
        self._log_dd("停止")
        self._refresh_dd_btns()

    def _dd_fwd(self):
        self.pv.dev_cfg["dd_motor"]["direction"] = 1
        self._log_dd("正转")
        self._refresh_dd_btns()

    def _dd_rev(self):
        self.pv.dev_cfg["dd_motor"]["direction"] = -1
        self._log_dd("反转")
        self._refresh_dd_btns()

    def _log_dd(self, action):
        actor = getattr(self.pv, "_op_user", "操作员")
        self.pv.log_operation(actor, f"DD马达：{action}")

    def _refresh_dd_btns(self):
        cfg = self.pv.dev_cfg["dd_motor"]
        running = cfg.get("running", False)
        fwd = cfg.get("direction", 1) == 1
        for b in self._dd_run_btns:
            _active_style(b, running)
        for b in self._dd_stop_btns:
            _active_style(b, not running)
        for b in self._dd_fwd_btns:
            _active_style(b, running and fwd)
        for b in self._dd_rev_btns:
            _active_style(b, running and not fwd)
        self._highlight_mode_btns()

    # ---- 振动盘操作 ----
    def _round_start(self):
        self.pv.dev_cfg["vibrator"]["round_running"] = True
        actor = getattr(self.pv, "_op_user", "操作员")
        self.pv.log_operation(actor, "圆振：启动")
        self._refresh_vib_btns()

    def _round_stop(self):
        self.pv.dev_cfg["vibrator"]["round_running"] = False
        actor = getattr(self.pv, "_op_user", "操作员")
        self.pv.log_operation(actor, "圆振：停止")
        self._refresh_vib_btns()

    def _line_start(self):
        self.pv.dev_cfg["vibrator"]["line_running"] = True
        actor = getattr(self.pv, "_op_user", "操作员")
        self.pv.log_operation(actor, "直振：启动")
        self._refresh_vib_btns()

    def _line_stop(self):
        self.pv.dev_cfg["vibrator"]["line_running"] = False
        actor = getattr(self.pv, "_op_user", "操作员")
        self.pv.log_operation(actor, "直振：停止")
        self._refresh_vib_btns()

    def _refresh_vib_btns(self):
        cfg = self.pv.dev_cfg["vibrator"]
        _active_style(self.btn_round_start, cfg.get("round_running", False))
        _active_style(self.btn_round_stop, not cfg.get("round_running", False))
        _active_style(self.btn_line_start, cfg.get("line_running", False))
        _active_style(self.btn_line_stop, not cfg.get("line_running", False))

    def _spin_style(self, disabled=False):
        # 与「报警设置」的数值输入框样式保持一致（边框 1px、圆角 4px、内边距、字号、上下按钮宽）
        fg = COLORS["text_secondary"] if disabled else COLORS["text_primary"]
        bg = COLORS["bg_panel"] if disabled else COLORS["bg_card"]
        return (
            f"QSpinBox, QDoubleSpinBox {{ background-color: {bg}; color: {fg}; "
            f"border: 1px solid {COLORS['border']}; border-radius: 4px; "
            f"padding: 2px 8px; font-size: 11px; min-height: 20px; }}"
            f"QSpinBox::up-button, QSpinBox::down-button, "
            f"QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 16px; }}")

    def _apply_spin_style(self):
        """把报警设置同款样式套用到本对话框所有数值输入框。"""
        for sp in self.findChildren((QSpinBox, QDoubleSpinBox)):
            sp.setStyleSheet(self._spin_style())

    # ---- 读写 ----
    def _apply(self):
        # 载入配置期间（_load 回填各数值框）不写回配置：
        # 否则尚未回填、值仍为 0/1 的输入框会把配置覆盖掉（例如打开窗口即把振动盘电压改成 0）。
        if getattr(self, "_loading", False):
            return
        # 基础参数（各模式转速 / 振动盘 / 静电 / 负压）实时生效
        cfg = self.pv.dev_cfg
        mode = getattr(self, "_dd_mode", "生产运行")
        cfg["dd_motor"]["mode"] = mode
        cfg["dd_motor"]["prod_rpm"] = self.sb_prod.value()
        cfg["dd_motor"]["clean_rpm"] = self.sb_clean.value()
        cfg["dd_motor"]["jog_rpm"] = self.sb_jog.value()
        # 当前运行模式的目标转速驱动「旋转盘」模拟转速
        if mode == "生产运行":
            cfg["dd_motor"]["speed_rpm"] = self.sb_prod.value()
        elif mode == "玻璃清洁":
            cfg["dd_motor"]["speed_rpm"] = self.sb_clean.value()
        else:  # 点动旋转
            cfg["dd_motor"]["speed_rpm"] = self.sb_jog.value()
        cfg["vibrator"]["feed_rate"] = int(self.sb_vib.value())
        cfg["vibrator"]["round_voltage"] = self.sb_round_v.value()
        cfg["vibrator"]["line_voltage"] = self.sb_line_v.value()
        cfg["hv_esd"]["voltage_kv"] = self.sb_esd.value()
        lo, hi = sorted((self.sb_esd_lo.value(), self.sb_esd_hi.value()))
        cfg["hv_esd"]["lo"], cfg["hv_esd"]["hi"] = lo, hi
        cfg["neg_press"]["pressure_mpa"] = self.sb_np.value()
        lo, hi = sorted((self.sb_np_lo.value(), self.sb_np_hi.value()))
        cfg["neg_press"]["lo"], cfg["neg_press"]["hi"] = lo, hi
        self.pv.apply_device_settings()

    def _on_save(self):
        """保存：将全部设备设置（基础参数 + DD马达高级参数）写入配置并记录日志。"""
        self._apply()  # 先把当前 UI 上的基础参数同步进 dev_cfg
        cfg = self.pv.dev_cfg["dd_motor"]
        cfg["init_freq_pulse"] = int(self.sb_dd_freq.value())
        cfg["interval_ms"] = int(self.sb_dd_interval.value())
        cfg["accum_pulse"] = int(self.sb_dd_accum.value())
        self.pv.apply_device_settings()
        self.pv.save_device_config()   # 写盘，重启后保留上次保存的全部设备设置
        actor = getattr(self.pv, "_op_user", "操作员")
        self.pv.log_operation(actor, "保存了设备设置（基础参数 + DD马达高级参数）")
        self.close()   # 保存即确认并退出窗口

    def _on_close(self):
        """关闭即保存：把当前全部设备设置持久化到 device_config.json 后关闭窗口。"""
        self._apply()
        self.pv.apply_device_settings()
        self.pv.save_device_config()
        actor = getattr(self.pv, "_op_user", "操作员")
        self.pv.log_operation(actor, "关闭设备设置并保存")
        self.close()

    def _on_apply(self):
        """应用：把当前设备设置同步进运行系统（实时生效）并持久化，窗口保持打开。"""
        self._apply()
        self.pv.apply_device_settings()
        self.pv.save_device_config()

    def _load(self):
        self._loading = True      # 回填期间禁止 _apply 写回配置（见 _apply 顶部守卫）
        cfg = self.pv.dev_cfg
        # 全部数值框「静默写入」：阻断 valueChanged→_apply 的级联覆盖
        # （否则先写入的项会被尚未回填、值为 0 的其它项通过 _apply 反向写回配置，
        #  例如打开窗口就把振动盘电压/供料速度改成 0），最后统一 _apply 一次刷新运行态显示。
        _spins = [self.sb_prod, self.sb_clean, self.sb_jog,
                  self.sb_vib, self.sb_round_v, self.sb_line_v,
                  self.sb_esd, self.sb_esd_lo, self.sb_esd_hi,
                  self.sb_np, self.sb_np_lo, self.sb_np_hi,
                  self.sb_dd_freq, self.sb_dd_interval, self.sb_dd_accum]
        for sp in _spins:
            sp.blockSignals(True)
        self.sb_prod.setValue(cfg["dd_motor"].get("prod_rpm", 21.0))
        self.sb_clean.setValue(cfg["dd_motor"].get("clean_rpm", 1.0))
        self.sb_jog.setValue(cfg["dd_motor"].get("jog_rpm", 5.0))
        # 恢复上次保存的运行模式（默认「生产运行」），并切到对应参数页
        self._set_dd_mode(cfg["dd_motor"].get("mode", "生产运行"))
        self.sb_vib.setValue(cfg["vibrator"]["feed_rate"])
        self.sb_round_v.setValue(cfg["vibrator"]["round_voltage"])
        self.sb_line_v.setValue(cfg["vibrator"]["line_voltage"])
        self.sb_esd.setValue(cfg["hv_esd"]["voltage_kv"])
        self.sb_esd_lo.setValue(cfg["hv_esd"]["lo"])
        self.sb_esd_hi.setValue(cfg["hv_esd"]["hi"])
        self.sb_np.setValue(cfg["neg_press"]["pressure_mpa"])
        self.sb_np_lo.setValue(cfg["neg_press"]["lo"])
        self.sb_np_hi.setValue(cfg["neg_press"]["hi"])
        # DD 马达高级参数（需点击「保存」才写入，故仅从配置回填显示）
        self.sb_dd_freq.setValue(cfg["dd_motor"]["init_freq_pulse"])
        self.sb_dd_interval.setValue(cfg["dd_motor"]["interval_ms"])
        self.sb_dd_accum.setValue(cfg["dd_motor"]["accum_pulse"])
        for sp in _spins:
            sp.blockSignals(False)
        self._loading = False
        # 统一落一次（各框已是配置值，等价于空操作），刷新运行态显示
        self._apply()
        # 按当前状态刷新按钮高亮
        self._refresh_dd_btns()
        self._refresh_vib_btns()
        self._refresh_esd_btns()


class TriggerSettingsDialog(QDialog):
    """触发设定：6 路可见相机参数表格 + 当前相机的触发光源 1-18。

    表格首行为「相机1..相机6」按钮，首列依次为 采图使能 / 多次曝光使能 /
    触发位置 / 曝光增益 / 曝光时间 / 最小匹配 / 最大匹配；多次曝光使能开启时
    追加 曝光次数 / 曝光延时 两行。点击表头相机按钮会切换下方触发光源区，
    显示该相机已选光源（光源交互逻辑与改造前保持一致）。
    编辑先写入工作副本，点「保存」才提交到 dev_cfg 并持久化到 device_config.json。
    """

    def __init__(self, mw, initial_cam=None):
        super().__init__(mw)
        self.mw = mw
        self.pv = mw.production
        self.setWindowTitle("触发设定")
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        self._cam_names = [f"相机{i}" for i in range(1, VISIBLE_CAMERA_COUNT + 1)]
        # 2026-12-11：窗口宽度按可见相机列自适应，不再预留相机7/8 的空白区
        self._table_w = (self._ROW_LABEL_W + len(self._cam_names) * self._CELL_W
                         + len(self._cam_names) * 6 + 12)
        self.setMinimumSize(self._table_w + 48, 560)
        self.resize(self._table_w + 64, 760)
        self.setStyleSheet(f"QDialog {{ background-color: {COLORS['bg_panel']}; }}")
        # 工作副本：编辑先写入 _work，点保存才提交到 dev_cfg
        cfg = self.pv.get_trigger_config()
        self._work = {}
        for name in self._cam_names:
            cam = cfg.get(name, {"enable": False, "position": 5112, "lights": [True] * 18,
                                 "multi_enable": False, "multi_count": 2, "multi_delay": 100})
            lights = list(cam.get("lights", [True] * 18))
            while len(lights) < 18:
                lights.append(False)
            self._work[name] = {
                # 采图使能 / 多次曝光使能默认均为关闭
                "enable": bool(cam.get("enable", False)),
                "position": int(cam.get("position", 5112)),
                "lights": [bool(x) for x in lights[:18]],
                "multi_enable": bool(cam.get("multi_enable", False)),
                "multi_count": int(cam.get("multi_count", 2)),
                "multi_delay": int(cam.get("multi_delay", 100)),
                # 相机参数（曝光增益 / 曝光时间 / 最小匹配 / 最大匹配），每相机独立
                "exposure_gain": int(cam.get("exposure_gain", 16)),
                "exposure_time": int(cam.get("exposure_time", 2000)),
                "min_match": int(cam.get("min_match", 50)),
                "max_match": int(cam.get("max_match", 90)),
            }
        # 光源通道名称（跨相机共享、可编辑），与 dev_cfg["trigger"]["light_names"] 同步
        names = list(cfg.get("light_names", [f"光源{i + 1}" for i in range(18)]))
        while len(names) < 18:
            names.append(f"光源{len(names) + 1}")
        self._light_names = names[:18]
        # 光源通道亮度值（跨相机共享、默认 255），与 light_names 同步
        values = list(cfg.get("light_values", [255] * 18))
        while len(values) < 18:
            values.append(255)
        self._light_values = values[:18]
        # 初始选中相机：外部（相机调试界面「拍照设置」）可指定当前工位相机序号，
        # 否则默认选中相机1
        if initial_cam is not None and 0 <= int(initial_cam) < len(self._cam_names):
            self._current = self._cam_names[int(initial_cam)]
        else:
            self._current = self._cam_names[0]
        self._cam_btns = {}
        # 构建表格时控件 setValue / setChecked 会触发回写信号，用 _loading 屏蔽；
        # _select() 结束时解除屏蔽。
        self._loading = True
        self._build()
        self._select(self._current)

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)

        # 主内容区：放入可滚动容器，避免内容超出窗口被裁剪
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setStyleSheet(
            f"QScrollArea {{ border: none; background: {COLORS['bg_panel']}; }}")
        content = QWidget()
        clay = QVBoxLayout(content)
        clay.setContentsMargins(0, 0, 0, 0)
        clay.setSpacing(12)

        # 相机参数表格：首行为相机1~8（点击切换下方触发光源），首列为各参数行
        clay.addWidget(self._build_param_table())

        # 触发光源区（按当前选中相机显示/编辑，显示与交互逻辑保持不变）
        self.detail_box, d_inner = _section_box("相机参数")
        lbl_style = f"color: {COLORS['text_primary']}; font-size: 12px;"

        # 触发光源 1-18（每行 3 个；勾选框紧跟名称，间距收紧；名称可编辑，跨相机共享）
        src_row = QHBoxLayout()
        src_lbl = QLabel("触发光源（勾选需要使用的光源，名称可双击修改）")
        src_lbl.setStyleSheet(lbl_style)
        src_row.addWidget(src_lbl)
        src_row.addStretch(1)
        # 默认「显示已选」：只显示当前相机已勾选的光源，未勾选的单元隐藏；
        # 按钮文字表示「点击后切换到的模式」，故默认态为「显示所有」。
        self._light_filter = "selected"  # 全部(all) / 仅已选(selected)
        self.light_filter_btn = QPushButton("显示所有")
        self.light_filter_btn.setFixedWidth(90)
        self.light_filter_btn.setToolTip(
            "当前仅显示已勾选光源；需勾选新光源时点击切换为「显示所有」")
        self.light_filter_btn.setStyleSheet(
            f"background-color: {COLORS['bg_card']}; color: {COLORS['text_primary']}; "
            f"border: 1px solid {COLORS['border']}; border-radius: 4px; "
            f"padding: 4px 12px; font-size: 12px;")
        self.light_filter_btn.clicked.connect(self._on_light_filter_toggle)
        src_row.addWidget(self.light_filter_btn)
        d_inner.addLayout(src_row)
        self.lights = []
        self.name_edits = []
        self.light_vals = []
        self.light_cells = []
        for r in range(6):
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(16)  # 每 3 组之间的间隔
            for c in range(3):
                i = r * 3 + c
                cell = QWidget()
                ch = QHBoxLayout(cell)
                ch.setContentsMargins(0, 0, 0, 0)
                ch.setSpacing(4)  # 勾选框/名称/亮度值之间的间距
                ck = QCheckBox()
                ck.setStyleSheet(f"color: {COLORS['text_primary']}; font-size: 11px;")
                ck.toggled.connect(self._sync_work)
                le = QLineEdit(self._light_names[i])
                le.setFixedWidth(72)
                le.setStyleSheet(
                    f"color: {COLORS['text_primary']}; font-size: 12px; "
                    f"background-color: {COLORS['bg_card']}; "
                    f"border: 1px solid {COLORS['border']}; border-radius: 4px; padding: 3px 6px;")
                le.textChanged.connect(lambda txt, idx=i: self._on_name(idx, txt))
                # 亮度值：每个光源通道右侧一列，示例数值 255
                sp = QSpinBox()
                sp.setFixedWidth(72)
                sp.setRange(0, 255)
                sp.setStyleSheet(self._spin_style())
                sp.setValue(int(self._light_values[i]))
                ch.addWidget(ck)
                ch.addWidget(le)
                ch.addWidget(sp)
                row.addWidget(cell)
                self.lights.append(ck)
                self.name_edits.append(le)
                self.light_vals.append(sp)
                self.light_cells.append(cell)
            row.addStretch(1)
            d_inner.addLayout(row)
        clay.addWidget(self.detail_box)

        # 触发高级参数（全局，所有相机共用同一组值）
        trig = self.pv.dev_cfg["trigger"]
        adv_box, adv_inner = _section_box("触发高级参数")
        adv_lbl = QLabel("输入滤波 / 触发应答为全局参数，对全部相机生效。")
        adv_lbl.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 11px;")
        adv_inner.addWidget(adv_lbl)
        # 输入滤波 / 触发应答：一行两列
        af_ar_row = QHBoxLayout()
        af_ar_row.setSpacing(32)
        # 输入滤波
        af_col = QHBoxLayout()
        af_col.setSpacing(8)
        af_lbl = QLabel("输入滤波")
        af_lbl.setStyleSheet(lbl_style)
        self.adv_filter = QSpinBox()
        self.adv_filter.setFixedWidth(_SPIN_W)
        self.adv_filter.setRange(0, 999999)
        self.adv_filter.setSuffix(" μs")
        self.adv_filter.setStyleSheet(self._spin_style())
        self.adv_filter.setValue(int(trig.get("input_filter", 5000)))
        af_col.addWidget(af_lbl)
        af_col.addWidget(self.adv_filter)
        af_ar_row.addLayout(af_col)
        # 触发应答
        ar_col = QHBoxLayout()
        ar_col.setSpacing(8)
        ar_lbl = QLabel("触发应答")
        ar_lbl.setStyleSheet(lbl_style)
        self.adv_response = QSpinBox()
        self.adv_response.setFixedWidth(_SPIN_W)
        self.adv_response.setRange(0, 99999)
        self.adv_response.setSuffix(" ms")
        self.adv_response.setStyleSheet(self._spin_style())
        self.adv_response.setValue(int(trig.get("trigger_response", 5)))
        ar_col.addWidget(ar_lbl)
        ar_col.addWidget(self.adv_response)
        af_ar_row.addLayout(ar_col)
        af_ar_row.addStretch()
        adv_inner.addLayout(af_ar_row)
        clay.addWidget(adv_box)

        hint = QLabel("点击相机按钮查看并设置，编辑后点「保存」方可生效并持久化。")
        hint.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 11px;")
        clay.addWidget(hint)
        clay.addStretch(1)
        scroll.setWidget(content)
        lay.addWidget(scroll, 1)

        # 底部：应用 / 保存 / 关闭
        apply_btn = QPushButton("应用")
        apply_btn.setFixedWidth(90)
        apply_btn.setStyleSheet(
            f"background-color: {COLORS['accent_blue']}; color: white; border: none; "
            f"border-radius: 4px; padding: 6px 20px; font-size: 13px;")
        apply_btn.clicked.connect(self._on_apply)
        save = QPushButton("保存")
        save.setFixedWidth(90)
        save.setStyleSheet(
            f"background-color: {COLORS['accent_orange']}; color: white; border: none; "
            f"border-radius: 4px; padding: 6px 20px; font-size: 13px;")
        save.clicked.connect(self._on_save)
        close = QPushButton("关闭")
        close.setFixedWidth(90)
        close.setStyleSheet(
            f"background-color: {COLORS['bg_card']}; color: {COLORS['text_primary']}; "
            f"border: 1px solid {COLORS['border']}; border-radius: 4px; "
            f"padding: 6px 20px; font-size: 13px;")
        close.clicked.connect(self.close)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(apply_btn)
        row.addWidget(save)
        row.addWidget(close)
        lay.addLayout(row)

    # 表格列宽：首列参数名 + 可见路数的等宽相机列（保证上下对齐、无多余空白）
    _ROW_LABEL_W = 96
    _CELL_W = 112

    def _build_param_table(self):
        """相机参数表格：表头首行为「相机1..相机6」按钮（点击切换下方触发光源），
        首列依次为 采图使能 / 多次曝光使能 / 触发位置 / 曝光增益 / 曝光时间 /
        最小匹配 / 最大匹配；多次曝光使能开启时在其下方追加 曝光次数 / 曝光延时 两行。
        行宽按可见相机数自适应，右侧不再留出隐藏相机的空白。"""
        box, inner = _section_box("相机参数表（点击表头相机切换下方触发光源）")
        inner.setSpacing(4)

        def new_row(label, header=False):
            w = QWidget()
            w.setObjectName("paramRow")
            w.setFixedWidth(self._table_w)
            bg = COLORS["bg_panel"] if header else COLORS["bg_card"]
            w.setStyleSheet(
                f"QWidget#paramRow {{ background-color: {bg}; "
                f"border: 1px solid {COLORS['border']}; border-radius: 4px; }}")
            h = QHBoxLayout(w)
            h.setContentsMargins(6, 4, 6, 4)
            h.setSpacing(6)
            lbl = QLabel(label)
            lbl.setFixedWidth(self._ROW_LABEL_W)
            lbl.setStyleSheet(
                f"color: {COLORS['text_primary']}; font-size: 12px; "
                f"background-color: transparent;")
            h.addWidget(lbl)
            return w, h

        def cell(widget, center=False):
            holder = QWidget()
            holder.setFixedWidth(self._CELL_W)
            ch = QHBoxLayout(holder)
            ch.setContentsMargins(0, 0, 0, 0)
            ch.setSpacing(0)
            if center:
                ch.addStretch(1)
                ch.addWidget(widget)
                ch.addStretch(1)
            else:
                widget.setFixedWidth(self._CELL_W)
                ch.addWidget(widget)
            return holder

        # —— 表头首行：相机1 ~ 相机6（点击后 _select 切换触发光源显示）——
        head, hh = new_row("", header=True)
        self._cam_btns = {}
        for name in self._cam_names:
            btn = QPushButton(name)
            btn.setFixedWidth(self._CELL_W)
            btn.setFixedHeight(28)
            btn.setCheckable(True)
            btn.setStyleSheet(self._cam_btn_style(False))
            btn.clicked.connect(lambda _, n=name: self._select(n))
            hh.addWidget(btn)
            self._cam_btns[name] = btn
        inner.addWidget(head)

        def switch_row(label, key, slot):
            w, h = new_row(label)
            d = {}
            for name in self._cam_names:
                sw = ToggleSwitch(on=bool(self._work[name][key]), on_color="#2F80ED")
                sw.toggled.connect(slot)
                h.addWidget(cell(sw, center=True))
                d[name] = sw
            inner.addWidget(w)
            return w, d

        def spin_row(label, key, suffix, lo, hi, step):
            w, h = new_row(label)
            d = {}
            for name in self._cam_names:
                sp = QSpinBox()
                sp.setRange(lo, hi)
                sp.setSingleStep(step)
                sp.setSuffix(suffix)
                sp.setStyleSheet(self._spin_style())
                sp.setValue(int(self._work[name][key]))
                sp.valueChanged.connect(self._sync_work)
                h.addWidget(cell(sp))
                d[name] = sp
            inner.addWidget(w)
            return w, d

        # 采图使能 / 多次曝光使能：默认均为关闭
        _, self.enable_switches = switch_row("采图使能", "enable", self._on_enable_toggled)
        _, self.multi_switches = switch_row("多次曝光使能", "multi_enable",
                                            self._on_multi_toggled)

        # 多次曝光使能开启后才显示的两行（紧跟「多次曝光使能」下方）
        cnt_row, self.multi_counts = spin_row("曝光次数", "multi_count", " 次", 2, 16, 1)
        dly_row, self.multi_delays = spin_row("曝光延时", "multi_delay", " Pulse", 0, 9999, 1)
        self.multi_extra_rows = [cnt_row, dly_row]

        # 常规参数行（顺序与需求一致）
        _, self.positions = spin_row("触发位置", "position", " Pulse", 0, 99999, 1)
        specs = [
            ("exposure_gain", "曝光增益", "", 0, 64, 1),
            ("exposure_time", "曝光时间", " µs", 0, 100000, 100),
            ("min_match", "最小匹配", " %", 0, 100, 1),
            ("max_match", "最大匹配", " %", 0, 100, 1),
        ]
        self.cam_param_spins = {}
        for key, label, suffix, lo, hi, step in specs:
            _, spins = spin_row(label, key, suffix, lo, hi, step)
            self.cam_param_spins[key] = spins

        # 底部：自动获取触发位置（作用于表头当前选中的相机）+ 说明
        foot = QHBoxLayout()
        foot.setSpacing(10)
        self._auto_cur_lbl = QLabel("")
        self._auto_cur_lbl.setStyleSheet(
            f"color: {COLORS['text_secondary']}; font-size: 11px;")
        auto_btn = QPushButton("自动获取触发位置")
        auto_btn.setFixedWidth(140)
        auto_btn.setToolTip("从运行系统获取当前触发位置（Pulse），填入表头当前选中的相机")
        auto_btn.setStyleSheet(
            f"QPushButton {{ background-color: {COLORS['bg_card']}; color: {COLORS['accent_blue']}; "
            f"border: 1px solid {COLORS['border']}; border-radius: 4px; "
            f"padding: 4px 0; font-size: 12px; }}"
            f"QPushButton:hover {{ border-color: {COLORS['accent_blue']}; }}")
        auto_btn.clicked.connect(self._on_auto_get_position)
        foot.addWidget(self._auto_cur_lbl)
        foot.addWidget(auto_btn)
        foot.addStretch(1)
        tip = QLabel("多次曝光使能开启后显示曝光次数 / 曝光延时两行")
        tip.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 11px;")
        foot.addWidget(tip)
        inner.addLayout(foot)

        self._update_multi_rows_visibility()
        return box

    def _update_multi_rows_visibility(self):
        """任一相机的「多次曝光使能」开启 → 显示曝光次数 / 曝光延时两行；全部关闭则隐藏。
        未开启多次曝光的相机列，其两行数值框置灰禁用（配置值仍保留）。"""
        any_on = any(sw.is_on() for sw in self.multi_switches.values())
        for w in self.multi_extra_rows:
            w.setVisible(any_on)
        for name in self._cam_names:
            on = self.multi_switches[name].is_on()
            for sp in (self.multi_counts[name], self.multi_delays[name]):
                sp.setEnabled(on)
                sp.setStyleSheet(self._spin_style(disabled=not on))

    def _cam_btn_style(self, selected):
        if selected:
            return (
                f"QPushButton {{ background-color: {COLORS['accent_orange']}; color: white; "
                f"border: 1px solid {COLORS['accent_orange']}; border-radius: 4px; "
                f"font-size: 12px; font-weight: bold; }}")
        return (
            f"QPushButton {{ background-color: {COLORS['bg_panel']}; "
            f"color: {COLORS['text_primary']}; border: 1px solid {COLORS['border']}; "
            f"border-radius: 4px; font-size: 12px; }}"
        f"QPushButton:hover {{ border-color: {COLORS['accent_blue']}; "
        f"color: {COLORS['accent_blue']}; }}")

    def _spin_style(self, disabled=False):
        # 与「报警设置」的数值输入框样式保持一致
        fg = COLORS["text_secondary"] if disabled else COLORS["text_primary"]
        bg = COLORS["bg_panel"] if disabled else COLORS["bg_card"]
        return (
            f"QSpinBox {{ background-color: {bg}; color: {fg}; "
            f"border: 1px solid {COLORS['border']}; border-radius: 4px; "
            f"padding: 4px 8px; font-size: 12px; }}"
            f"QSpinBox::up-button, QSpinBox::down-button {{ width: 16px; }}"
        )

    def set_current_cam(self, idx):
        """外部（相机调试界面「拍照设置」）指定选中某相机（0-based 序号）。"""
        if 0 <= int(idx) < len(self._cam_names):
            self._select(self._cam_names[int(idx)])

    def _select(self, name):
        """点击表头相机：高亮该列并切换下方触发光源区为该相机已选光源。

        相机参数表格本身同时展示 8 个相机的全部参数，无需按选中相机回填；
        触发光源区沿用原有的「按当前相机显示/编辑」逻辑（保持不变）。
        """
        if name not in self._work:
            return
        self._loading = True
        self._current = name
        for n, btn in self._cam_btns.items():
            btn.setChecked(n == name)
            btn.setStyleSheet(self._cam_btn_style(n == name))
        cam = self._work[name]
        for ck, v in zip(self.lights, cam["lights"][:18]):
            ck.setChecked(bool(v))
        for le, nm in zip(self.name_edits, self._light_names):
            if le.text() != nm:
                le.setText(nm)
        self.detail_box.setTitle(f"相机参数 - {name}")
        if getattr(self, "_auto_cur_lbl", None) is not None:
            self._auto_cur_lbl.setText(f"当前相机（自动获取作用于）：{name}")
        self._apply_light_filter()
        self._loading = False

    def _on_enable_toggled(self, on):
        """采图使能切换：同步工作副本（表格中每个相机独立开关）。"""
        self._sync_work()

    def _on_multi_toggled(self, on):
        """多次曝光使能切换：同步工作副本，并即时增删曝光次数/曝光延时两行。"""
        self._sync_work()
        self._update_multi_rows_visibility()

    def _sync_work(self):
        """把表格中 8 个相机的全部参数回写工作副本。

        光源复选框是共享的 18 个控件，仅代表「当前选中相机」，故只更新
        _work[self._current]["lights"]，其余相机的光源配置保持不变。
        """
        if self._loading:
            return
        for name in self._cam_names:
            cam = self._work[name]
            cam["enable"] = bool(self.enable_switches[name].is_on())
            cam["multi_enable"] = bool(self.multi_switches[name].is_on())
            cam["multi_count"] = int(self.multi_counts[name].value())
            cam["multi_delay"] = int(self.multi_delays[name].value())
            cam["position"] = int(self.positions[name].value())
            for key, spins in self.cam_param_spins.items():
                cam[key] = int(spins[name].value())
        lights = getattr(self, "lights", None)
        if lights:
            self._work[self._current]["lights"] = [ck.isChecked() for ck in lights]
        self._apply_light_filter()

    def _on_name(self, idx, txt):
        # 光源名称跨相机共享、可编辑，存入工作副本（保存时一并落盘）
        self._light_names[idx] = (txt or f"光源{idx + 1}").strip()

    def _on_auto_get_position(self):
        """「自动获取」：从运行系统读取当前脉冲位置，填入表头当前选中相机的触发位置。"""
        try:
            pos = int(self.pv.get_current_pulse_position())
        except Exception:
            return
        sp = self.positions[self._current]
        sp.setValue(max(sp.minimum(), min(sp.maximum(), pos)))

    def _on_light_filter_toggle(self):
        """切换「显示所有 / 显示已选」：按钮文字随当前模式变化，并即时刷新可见性。"""
        if self._light_filter == "all":
            self._light_filter = "selected"
            self.light_filter_btn.setText("显示所有")
        else:
            self._light_filter = "all"
            self.light_filter_btn.setText("显示已选")
        self._apply_light_filter()

    def _apply_light_filter(self):
        """根据当前筛选模式，控制 18 个光源单元的可见性。"""
        show_all = (self._light_filter == "all")
        for cell, ck in zip(self.light_cells, self.lights):
            cell.setVisible(show_all or ck.isChecked())

    def _on_save(self):
        for name, cam in self._work.items():
            self.pv.set_trigger_config(
                name, enable=cam["enable"], position=cam["position"], lights=cam["lights"],
                multi_enable=cam["multi_enable"], multi_count=cam["multi_count"],
                multi_delay=cam["multi_delay"],
                exposure_gain=cam["exposure_gain"], exposure_time=cam["exposure_time"],
                min_match=cam["min_match"], max_match=cam["max_match"])
        # 光源通道名称一并保存到 dev_cfg，重启后保留
        self.pv.dev_cfg["trigger"]["light_names"] = list(self._light_names)
        # 光源通道亮度值一并保存
        self.pv.dev_cfg["trigger"]["light_values"] = [int(x.value()) for x in self.light_vals]
        # 触发高级参数（全局）一并保存
        self.pv.dev_cfg["trigger"]["input_filter"] = int(self.adv_filter.value())
        self.pv.dev_cfg["trigger"]["trigger_response"] = int(self.adv_response.value())
        self.pv.save_device_config()
        actor = getattr(self.pv, "_op_user", "操作员")
        self.pv.log_operation(actor, "保存了触发设定")
        self.close()   # 保存即确认并退出窗口

    def _on_apply(self):
        """应用：把当前触发设定提交到运行系统（实时生效）并持久化，窗口保持打开。"""
        for name, cam in self._work.items():
            self.pv.set_trigger_config(
                name, enable=cam["enable"], position=cam["position"], lights=cam["lights"],
                multi_enable=cam["multi_enable"], multi_count=cam["multi_count"],
                multi_delay=cam["multi_delay"],
                exposure_gain=cam["exposure_gain"], exposure_time=cam["exposure_time"],
                min_match=cam["min_match"], max_match=cam["max_match"])
        self.pv.dev_cfg["trigger"]["light_names"] = list(self._light_names)
        self.pv.dev_cfg["trigger"]["light_values"] = [int(x.value()) for x in self.light_vals]
        self.pv.dev_cfg["trigger"]["input_filter"] = int(self.adv_filter.value())
        self.pv.dev_cfg["trigger"]["trigger_response"] = int(self.adv_response.value())
        self.pv.save_device_config()


class RejectSettingsDialog(QDialog):
    """剔除设定：各剔除口（顺序/名称/启用/位置/吹气保持/优先级/测试）+ 默认剔除口设置。"""

    def __init__(self, mw):
        super().__init__(mw)
        self.mw = mw
        self.pv = mw.production
        self.setWindowTitle("剔除设定")
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        self.setMinimumSize(780, 600)
        self.setStyleSheet(f"QDialog {{ background-color: {COLORS['bg_panel']}; }}")
        self._build()
        self._load()
        # 「剔除位置调试」为可配置权限项（默认仅超级管理员）；对话框创建时按当前
        # 登录用户判定，无权限则强制回默认并禁用控件（保持可见但不可操作）。
        self._debug_allowed = True
        try:
            um = getattr(self.mw, "user_manager", None)
            cu = getattr(self.mw, "current_user", None)
            if um is not None and cu is not None:
                self._debug_allowed = bool(um.can(cu, "reject_debug"))
        except Exception:
            self._debug_allowed = True
        self._last_debug_mode = self.pv.dev_cfg["reject"].get(
            "debug_mode", "by_settings")
        self.apply_debug_permission(self._debug_allowed)

    def _build(self):
        self._loading = True
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)
        lbl_style = f"color: {COLORS['text_primary']}; font-size: 12px;"

        # 各剔除口：顺序 / 名称 / 启用 / 剔除位置 / 吹气保持时间 / 剔除优先级 / 剔除测试
        box, inner = _section_box("剔除口设置")
        grid = QGridLayout()
        self.grid = grid
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        headers = ["剔除口顺序", "剔除口名称", "启用", "剔除位置 (Pulse)",
                   "吹气保持时间 (ms)", "剔除优先级", "剔除测试"]
        for c, t in enumerate(headers):
            h = QLabel(t)
            h.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 12px;")
            grid.addWidget(h, 0, c)
        self._port_rows = {}
        self._offline_ports = [("ok", "OK"), ("ng1", "NG1"), ("ng2", "NG2"), ("rst", "RST")]
        for r, (key, label) in enumerate(self._offline_ports, start=1):
            seq = QLabel(str(r))
            seq.setStyleSheet(f"color: {COLORS['text_primary']}; font-size: 12px;")
            name = QLabel(label)
            name.setStyleSheet(f"color: {COLORS['text_primary']}; font-size: 12px;")
            ck = QCheckBox("启用")
            ck.toggled.connect(self._apply)
            pos = QSpinBox()
            pos.setFixedWidth(120)
            pos.setRange(0, 99999)
            pos.setSuffix(" Pulse")
            pos.setStyleSheet(self._spin_style())
            pos.valueChanged.connect(self._apply)
            # 「自动获取」按钮：位于「剔除位置」右侧，从运行系统自动获取该口当前位置并填入
            auto_btn = QPushButton("自动获取")
            auto_btn.setFixedWidth(88)
            auto_btn.setToolTip("从运行系统自动获取该剔除口当前剔除位置（Pulse）并填入")
            auto_btn.setStyleSheet(
                f"QPushButton {{ background-color: {COLORS['bg_card']}; color: {COLORS['accent_blue']}; "
                f"border: 1px solid {COLORS['border']}; border-radius: 4px; "
                f"padding: 4px 0; font-size: 12px; }}"
                f"QPushButton:hover {{ border-color: {COLORS['accent_blue']}; }}")
            auto_btn.clicked.connect(
                lambda _checked=False, sp=pos, idx=r - 1: self._on_auto_get_port(sp, idx))
            pos_cell = QWidget()
            pos_lay = QHBoxLayout(pos_cell)
            pos_lay.setContentsMargins(0, 0, 0, 0)
            pos_lay.setSpacing(6)
            pos_lay.addWidget(pos)
            pos_lay.addWidget(auto_btn)
            blow = QSpinBox()
            blow.setFixedWidth(110)
            blow.setRange(0, 9999)
            blow.setSuffix(" ms")
            blow.setStyleSheet(self._spin_style())
            blow.valueChanged.connect(self._apply)
            pri = QSpinBox()
            pri.setFixedWidth(80)
            pri.setRange(1, 4)
            pri.setStyleSheet(self._spin_style())
            pri.valueChanged.connect(self._apply)
            test_btn = QPushButton("测试")
            test_btn.setFixedWidth(64)
            test_btn.setStyleSheet(
                f"QPushButton {{ background-color: {COLORS['bg_card']}; color: {COLORS['accent_blue']}; "
                f"border: 1px solid {COLORS['border']}; border-radius: 4px; "
                f"padding: 4px 0; font-size: 12px; }}"
                f"QPushButton:hover {{ border-color: {COLORS['accent_blue']}; }}")
            test_btn.clicked.connect(
                lambda _checked=False, k=key, lb=label: self._on_test(k, lb))
            grid.addWidget(seq, r, 0)
            grid.addWidget(name, r, 1)
            grid.addWidget(ck, r, 2)
            grid.addWidget(pos_cell, r, 3)
            grid.addWidget(blow, r, 4)
            grid.addWidget(pri, r, 5)
            grid.addWidget(test_btn, r, 6)
            self._port_rows[key] = (ck, pos, blow, pri, test_btn)
        inner.addLayout(grid)
        lay.addWidget(box)

        # 剔除位置调试：5 种位置剔除模式（单选，默认「按剔除设置剔除」）
        #   + 过滤重检 / 隔料剔除 两个可选项（可多选，也可都不勾）
        box_dbg, inner_dbg = _section_box("剔除位置调试")
        self._debug_modes = [
            ("by_settings", "按剔除设置剔除"),
            ("all_ok", "全踢OK料盒"),
            ("all_ng1", "全踢NG1料盒"),
            ("all_ng2", "全踢NG2料盒"),
            ("all_rst", "全踢RST料盒"),
        ]
        # 2026-11-12 UI 需求（二次修订）：方块/圆形勾选框——未勾选：白色空心边框；
        # 勾选：蓝色实心（方块 / 圆形同规格，纯色填充不依赖图片）。补 `:disabled`
        # 态——无 reject_debug 权限被禁用时视觉可辨（半透明白描边 + 暗底），
        # 避免"看着能点、点了没反应"的困惑
        radio_style = (
            f"QRadioButton {{ color: {COLORS['text_primary']}; font-size: 12px; spacing: 6px; }}"
            f"QRadioButton::indicator {{ width: 14px; height: 14px; border-radius: 7px; "
            f"border: 1px solid #FFFFFF; background-color: transparent; }}"
            f"QRadioButton::indicator:checked {{ border: 1px solid {COLORS['accent_blue']}; "
            f"background-color: {COLORS['accent_blue']}; }}"
            f"QRadioButton::indicator:disabled {{ border: 1px solid rgba(255,255,255,90); "
            f"background-color: rgba(255,255,255,18); }}"
            f"QRadioButton::indicator:checked:disabled {{ border: 1px solid #3450E0; "
            f"background-color: #3450E0; }}")
        cb_style = (
            f"QCheckBox {{ color: {COLORS['text_primary']}; font-size: 12px; spacing: 6px; }}"
            f"QCheckBox::indicator {{ width: 14px; height: 14px; border-radius: 3px; "
            f"border: 1px solid #FFFFFF; background-color: transparent; }}"
            f"QCheckBox::indicator:checked {{ border: 1px solid {COLORS['accent_blue']}; "
            f"background-color: {COLORS['accent_blue']}; }}"
            f"QCheckBox::indicator:disabled {{ border: 1px solid rgba(255,255,255,90); "
            f"background-color: rgba(255,255,255,18); }}"
            f"QCheckBox::indicator:checked:disabled {{ border: 1px solid #3450E0; "
            f"background-color: #3450E0; }}")
        self._debug_group = QButtonGroup(self)
        self._debug_group.setExclusive(True)   # 5 种位置剔除模式只能单选
        self._debug_radios = {}
        radio_row = QHBoxLayout()
        radio_row.setSpacing(16)
        for key, label in self._debug_modes:
            rb = QRadioButton(label)
            rb.setStyleSheet(radio_style)
            rb.setToolTip(f"位置调试剔除口：{label}（点击圆圈选中，5 选 1）")
            self._debug_group.addButton(rb)
            self._debug_radios[key] = rb
            radio_row.addWidget(rb)
            rb.toggled.connect(self._on_debug_mode_changed)
        radio_row.addStretch()
        inner_dbg.addLayout(radio_row)

        opt_row = QHBoxLayout()
        opt_row.setSpacing(24)
        self.debug_filter_recheck = QCheckBox("过滤重检")
        self.debug_filter_recheck.setStyleSheet(cb_style)
        self.debug_filter_recheck.setToolTip("位置调试时过滤重检件（可勾选，也可不勾选）")
        self.debug_filter_recheck.toggled.connect(self._apply)
        self.debug_skip_feed = QCheckBox("隔料剔除")
        self.debug_skip_feed.setStyleSheet(cb_style)
        self.debug_skip_feed.setToolTip("位置调试时隔料剔除（可勾选，也可不勾选）")
        self.debug_skip_feed.toggled.connect(self._apply)
        opt_row.addWidget(self.debug_filter_recheck)
        opt_row.addWidget(self.debug_skip_feed)
        opt_row.addStretch()
        inner_dbg.addLayout(opt_row)
        lay.addWidget(box_dbg)

        # 默认剔除口设置（含合并进来的「软件脱机/超时剔除口」）
        # 2026-12-11 需求：左侧为默认剔除口设置（控件宽度自适应调小），
        # 右侧为「剔除口满料自动换口」（良品 / 不良品两个开关 + 指定换到的剔除口）。
        box4, inner4 = _section_box("默认剔除口设置")
        cols4 = QHBoxLayout()
        cols4.setSpacing(18)
        left4 = QVBoxLayout()
        left4.setSpacing(8)
        right4 = QVBoxLayout()
        right4.setSpacing(8)
        right4.setAlignment(Qt.AlignmentFlag.AlignTop)   # 右侧内容与左侧首行齐平
        # —— 左栏：默认剔除口相关设置（控件宽度自适应调小）——
        # 软件脱机/超时剔除口（默认 RST）—— 由独立区块合并而来
        off_row = QHBoxLayout()
        off_row.setSpacing(8)
        off_lbl = QLabel("软件脱机/超时剔除口")
        off_lbl.setStyleSheet(lbl_style)
        self.offline_combo = QComboBox()
        self.offline_combo.setFixedWidth(110)
        self.offline_combo.setStyleSheet(self._combo_style())
        for key, label in self._offline_ports:
            self.offline_combo.addItem(label, key)
        self.offline_combo.currentIndexChanged.connect(self._apply)
        off_row.addWidget(off_lbl)
        off_row.addSpacing(8)
        off_row.addWidget(self.offline_combo)
        off_row.addStretch()
        left4.addLayout(off_row)
        # 默认未检状态剔除口（可选 OK/NG1/NG2/RST，默认 RST）
        uc_row = QHBoxLayout()
        uc_row.setSpacing(8)
        uc_lbl = QLabel("默认未检状态剔除口")
        uc_lbl.setStyleSheet(lbl_style)
        self.uc_combo = QComboBox()
        self.uc_combo.setFixedWidth(110)
        self.uc_combo.setStyleSheet(self._combo_style())
        for key, label in self._offline_ports:
            self.uc_combo.addItem(label, key)
        self.uc_combo.currentIndexChanged.connect(self._apply)
        uc_row.addWidget(uc_lbl)
        uc_row.addSpacing(8)
        uc_row.addWidget(self.uc_combo)
        uc_row.addStretch()
        left4.addLayout(uc_row)
        # 默认 OK / 待定 / NG 剔除口编号（1-4）
        self._def_port_spins = {}
        for key, label, default in (
            ("default_ok_port", "默认 OK 剔除口", 1),
            ("default_pending_port", "默认待定剔除口", 4),
            ("default_ng_port", "默认 NG 剔除口", 2),
        ):
            d_row = QHBoxLayout()
            d_row.setSpacing(8)
            d_lbl = QLabel(label)
            d_lbl.setStyleSheet(lbl_style)
            sp = QSpinBox()
            sp.setFixedWidth(110)
            sp.setRange(1, 4)
            sp.setStyleSheet(self._spin_style())
            sp.setValue(default)
            sp.valueChanged.connect(self._apply)
            d_row.addWidget(d_lbl)
            d_row.addSpacing(8)
            d_row.addWidget(sp)
            d_row.addStretch()
            left4.addLayout(d_row)
            self._def_port_spins[key] = sp
        cols4.addLayout(left4)
        # —— 右栏：剔除口满料自动换口（默认关闭，可指定换到哪个口）——
        auto_title = QLabel("剔除口满料自动换口")
        auto_title.setStyleSheet(f"color: {COLORS['accent_orange']}; font-size: 12px;")
        right4.addWidget(auto_title)
        self._auto_switch_toggles = {}
        self._auto_switch_ports = {}
        for key, label, def_port in (
            ("ok", "良品剔除满料自动换口", "ng1"),
            ("ng", "不良品剔除满料自动换口", "rst"),
        ):
            a_row = QHBoxLayout()
            a_row.setSpacing(8)
            a_lbl = QLabel(label)
            a_lbl.setStyleSheet(lbl_style)
            sw = ToggleSwitch(on=False)
            sw.toggled.connect(self._apply)
            port_cb = QComboBox()
            port_cb.setFixedWidth(90)
            port_cb.setStyleSheet(self._combo_style())
            for pkey, plabel in self._offline_ports:
                port_cb.addItem(plabel, pkey)
            port_cb.setCurrentIndex(max(0, next(
                (i for i, (k, _l) in enumerate(self._offline_ports) if k == def_port), 1)))
            port_cb.currentIndexChanged.connect(self._apply)
            a_row.addWidget(a_lbl)
            a_row.addSpacing(8)
            a_row.addWidget(sw)
            a_row.addSpacing(8)
            a_row.addWidget(QLabel("换到"))
            a_row.addWidget(port_cb)
            a_row.addStretch()
            right4.addLayout(a_row)
            self._auto_switch_toggles[key] = sw
            self._auto_switch_ports[key] = port_cb
        cols4.addLayout(right4)
        inner4.addLayout(cols4)
        lay.addWidget(box4)

        lay.addWidget(_hint())
        lay.addStretch(1)

        apply_btn = QPushButton("应用")
        apply_btn.setFixedWidth(90)
        apply_btn.setStyleSheet(
            f"background-color: {COLORS['accent_blue']}; color: white; "
            f"border: none; border-radius: 4px; "
            f"padding: 6px 20px; font-size: 13px;")
        apply_btn.clicked.connect(self._on_apply)
        save = QPushButton("保存")
        save.setFixedWidth(90)
        save.setStyleSheet(
            f"background-color: {COLORS['accent_orange']}; color: white; "
            f"border: none; border-radius: 4px; "
            f"padding: 6px 20px; font-size: 13px;")
        save.clicked.connect(self._on_save)
        close = QPushButton("关闭")
        close.setFixedWidth(90)
        close.setStyleSheet(
            f"background-color: {COLORS['bg_card']}; color: {COLORS['text_primary']}; "
            f"border: 1px solid {COLORS['border']}; border-radius: 4px; "
            f"padding: 6px 20px; font-size: 13px;")
        close.clicked.connect(self.close)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(apply_btn)
        row.addWidget(save)
        row.addWidget(close)
        lay.addLayout(row)

    def _spin_style(self, disabled=False):
        # 与「报警设置」的数值输入框样式保持一致
        fg = COLORS["text_secondary"] if disabled else COLORS["text_primary"]
        bg = COLORS["bg_panel"] if disabled else COLORS["bg_card"]
        return (
            f"QSpinBox {{ background-color: {bg}; color: {fg}; "
            f"border: 1px solid {COLORS['border']}; border-radius: 4px; "
            f"padding: 4px 8px; font-size: 12px; }}"
            f"QSpinBox::up-button, QSpinBox::down-button {{ width: 16px; }}"
        )

    def _on_save(self):
        """保存：立即保存当前剔除设定并关闭窗口。"""
        self._apply()
        actor = getattr(self.pv, "_op_user", "操作员")
        self.pv.log_operation(actor, "保存了剔除设定")
        self.close()

    def _on_apply(self):
        """应用：把当前剔除设定提交到运行系统（实时生效）并持久化，窗口保持打开。"""
        self._apply()

    def _combo_style(self):
        return (
            f"QComboBox {{ background-color: {COLORS['bg_card']}; color: {COLORS['text_primary']}; "
            f"border: 1px solid {COLORS['border']}; border-radius: 4px; padding: 4px 8px; font-size: 12px; }}"
            f"QComboBox::drop-down {{ width: 16px; border: none; }}")

    def apply_debug_permission(self, allowed):
        """按权限启用 / 禁用「剔除位置调试」5 个单选与 2 个附加项。

        无权限时控件仍然可见（不隐藏），但置灰不可操作；并强制选中
        「按剔除设置剔除」、两个附加项取消勾选，写回运行系统与配置文件。
        """
        self._debug_allowed = bool(allowed)
        for rb in self._debug_radios.values():
            rb.setEnabled(self._debug_allowed)
        self.debug_filter_recheck.setEnabled(self._debug_allowed)
        self.debug_skip_feed.setEnabled(self._debug_allowed)
        if not self._debug_allowed:
            prev_loading = getattr(self, "_loading", False)
            self._loading = True       # 回填期间禁止 _apply 递归写回
            try:
                self._debug_radios["by_settings"].setChecked(True)
                self.debug_filter_recheck.setChecked(False)
                self.debug_skip_feed.setChecked(False)
            finally:
                self._loading = prev_loading
            rj = self.pv.dev_cfg["reject"]
            rj["debug_mode"] = "by_settings"
            rj["debug_filter_recheck"] = False
            rj["debug_skip_feed"] = False
            self._last_debug_mode = "by_settings"
            self.pv.save_device_config()

    def _on_debug_mode_changed(self, checked):
        """位置调试模式切换：仅在新模式被选中时写回一次（toggled 会成对触发）。"""
        if checked:
            self._apply()

    def _on_test(self, key, label):
        """剔除测试：向指定剔除口发送测试信号（演示用，记录操作日志并提示）。"""
        actor = getattr(self.pv, "_op_user", "操作员")
        self.pv.log_operation(actor, f"测试剔除口 {label}")
        QMessageBox.information(self, "剔除测试", f"已向 {label} 剔除口发送测试信号。")

    def _on_auto_get_port(self, spin, idx):
        """「自动获取」：从运行系统读取该剔除口当前位置（Pulse）并填入（随 _apply 实时生效）。"""
        try:
            pos = int(self.pv.get_current_pulse_position(offset=idx))
        except Exception:
            return
        spin.setValue(max(spin.minimum(), min(spin.maximum(), pos)))

    def _apply(self):
        if getattr(self, "_loading", False):
            return
        # 无「剔除位置调试」权限时，任何控件改动都不允许写入非默认调试方式
        if not getattr(self, "_debug_allowed", True):
            _rj = self.pv.dev_cfg["reject"]
            _rj["debug_mode"] = "by_settings"
            _rj["debug_filter_recheck"] = False
            _rj["debug_skip_feed"] = False
        p = self.pv.dev_cfg["reject"]["ports"]
        for key, (ck, pos, blow, pri, test_btn) in self._port_rows.items():
            p[key]["enable"] = bool(ck.isChecked())
            p[key]["position"] = int(pos.value())
            p[key]["blow_time"] = int(blow.value())
            p[key]["priority"] = int(pri.value())
        off_key = self.offline_combo.currentData()
        self.pv.dev_cfg["reject"]["offline_port"] = off_key if off_key else "rst"
        uc_key = self.uc_combo.currentData()
        self.pv.dev_cfg["reject"]["default_unchecked_port"] = uc_key if uc_key else "rst"
        for key, sp in self._def_port_spins.items():
            self.pv.dev_cfg["reject"][key] = int(sp.value())
        # 剔除口满料自动换口（默认关闭）
        rj0 = self.pv.dev_cfg["reject"]
        rj0["auto_switch_ok_enabled"] = bool(self._auto_switch_toggles["ok"].is_on())
        rj0["auto_switch_ok_port"] = self._auto_switch_ports["ok"].currentData() or "ng1"
        rj0["auto_switch_ng_enabled"] = bool(self._auto_switch_toggles["ng"].is_on())
        rj0["auto_switch_ng_port"] = self._auto_switch_ports["ng"].currentData() or "rst"
        rj = self.pv.dev_cfg["reject"]
        mode = next(
            (k for k, rb in self._debug_radios.items() if rb.isChecked()), "by_settings")
        rj["debug_mode"] = mode
        rj["debug_filter_recheck"] = bool(self.debug_filter_recheck.isChecked())
        rj["debug_skip_feed"] = bool(self.debug_skip_feed.isChecked())
        self.pv.save_device_config()
        # 模式变化后刷新所有调试界面检测项列表「收料位置」列的可编辑性
        if getattr(self, "_last_debug_mode", None) != mode:
            self._last_debug_mode = mode
            fn = getattr(getattr(self, "mw", None),
                         "on_reject_debug_mode_changed", None)
            if fn is not None:
                fn()

    def _load(self):
        r = self.pv.dev_cfg["reject"]
        p = r["ports"]
        for key, (ck, pos, blow, pri, test_btn) in self._port_rows.items():
            cfg = p.get(key, {"enable": True, "position": 0, "priority": 1, "blow_time": 200})
            ck.setChecked(bool(cfg["enable"]))
            pos.setValue(int(cfg["position"]))
            blow.setValue(int(cfg.get("blow_time", 200)))
            pri.setValue(int(cfg["priority"]))
        off_key = r.get("offline_port", "rst")
        idx = next((i for i, (k, _) in enumerate(self._offline_ports) if k == off_key), 3)
        self.offline_combo.setCurrentIndex(idx)
        uc_key = r.get("default_unchecked_port", "rst")
        uc_idx = next((i for i, (k, _) in enumerate(self._offline_ports) if k == uc_key), 3)
        self.uc_combo.setCurrentIndex(uc_idx)
        for key, sp in self._def_port_spins.items():
            sp.setValue(int(r.get(key, sp.value())))
        # 剔除口满料自动换口：回填开关与目标剔除口
        for key, def_port in (("ok", "ng1"), ("ng", "rst")):
            sw = self._auto_switch_toggles.get(key)
            cb = self._auto_switch_ports.get(key)
            if sw is None or cb is None:
                continue
            sw.set_on(bool(r.get(f"auto_switch_{key}_enabled", False)))
            port = r.get(f"auto_switch_{key}_port", def_port)
            idx = next((i for i, (k, _l) in enumerate(self._offline_ports) if k == port), -1)
            if idx >= 0:
                cb.setCurrentIndex(idx)
        mode = r.get("debug_mode", "by_settings")
        (self._debug_radios.get(mode) or self._debug_radios["by_settings"]).setChecked(True)
        self.debug_filter_recheck.setChecked(bool(r.get("debug_filter_recheck", False)))
        self.debug_skip_feed.setChecked(bool(r.get("debug_skip_feed", False)))
        self._loading = False
