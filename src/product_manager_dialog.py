"""产品管理对话框。

表格展示已创建产品，底部按钮支持编辑/切换/拷贝/删除/导入/导出。
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from uuid import uuid4

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton,
    QTableWidget, QTableWidgetItem, QFrame, QMessageBox,
    QAbstractItemView, QSizePolicy, QHeaderView, QTabWidget,
)
from PyQt6.QtGui import QFont
from PyQt6.QtCore import Qt

from styles import COLORS
from new_product_dialog import NewProductDialog


_TYPE_DESCRIPTION = {
    "电容": "MLCC",
    "电阻": "贴片厚膜电阻",
    "电感": "叠层电感",
    "磁珠": "磁珠",
    "晶振": "晶振",
    "LTCC": "LTCC",
    "LED": "LED",
}


def _yahei(size, bold=False):
    # 使用像素字号（12px），与列头样式表的 font-size:12px 严格一致，
    # 避免 QFont(...,12) 被解释为 12pt（≈16px）导致字号不一致。
    f = QFont("Microsoft YaHei")
    f.setPixelSize(size)
    f.setBold(bold)
    return f


def _description_for(product_type: str) -> str:
    return _TYPE_DESCRIPTION.get(product_type, product_type)


def _now_str() -> str:
    return datetime.now().strftime("%Y%m%d %H:%M:%S")


# 2026-12-11 需求：产品管理按「母版 / 复制」两页，每页六个动作独立授权。
# 母版页：新建产品进入该页；复制页：由「拷贝产品」产生、带 is_copy 标记的产品进入该页。
PRODUCT_PAGE_PERMISSIONS = {
    "master": {
        "edit": "product_master_edit",
        "copy": "product_master_copy",
        "switch": "product_master_switch",
        "delete": "product_master_delete",
        "import": "product_master_import",
        "export": "product_master_export",
    },
    "copy": {
        "edit": "product_copy_edit",
        "copy": "product_copy_copy",
        "switch": "product_copy_switch",
        "delete": "product_copy_delete",
        "import": "product_copy_import",
        "export": "product_copy_export",
    },
}


def _make_default_product() -> dict:
    """生成与界面初始状态一致的默认产品。"""
    return {
        "id": str(uuid4()),
        "created_at": _now_str(),
        "product_type": "电容",
        "product_model": "0402",
        "product_spec": "Ver01",
        "description": _description_for("电容"),
        "custom_capacitance_display": "",
        "custom_capacitance_unit": "uF",
        "custom_voltage_display": "",
        "custom_material_display": "",
        "camera_configs": list(NewProductDialog.CAMERA_DEFAULTS),
        # 2026-12-11：新建产品进「母版」页（不带 is_copy 标记）
        "is_template": True,
    }


def _make_template_product(product_type: str, product_model: str) -> dict:
    """生成一个不可删除的母版产品（电容 0402 / 电阻 0603）。"""
    return {
        "id": str(uuid4()),
        "created_at": _now_str(),
        "product_type": product_type,
        "product_model": product_model,
        "product_spec": "Ver01",
        "description": _description_for(product_type) + "，母版，不可删除",
        "custom_capacitance_display": "",
        "custom_capacitance_unit": "uF",
        "custom_voltage_display": "",
        "custom_material_display": "",
        "camera_configs": list(NewProductDialog.CAMERA_DEFAULTS),
        "is_template": True,
        # 内置种子母版（电容0402 / 电阻0603）始终不可删除；
        # 新建产品也进母版页，但可删除（由「母版-删除产品」权限控制）
        "builtin_template": True,
    }


def _make_template_products() -> list[dict]:
    """默认产品列表：两个不可删除的母版（电容 0402 / 电阻 0603）。"""
    return [
        _make_template_product("电容", "0402"),
        _make_template_product("电阻", "0603"),
    ]


def _products_config_path() -> str:
    """产品持久化落盘路径：与 exe 或脚本同目录（优先跟随可执行文件所在目录）。"""
    if getattr(sys, "frozen", False) and getattr(sys, "executable", ""):
        base = os.path.dirname(os.path.abspath(sys.executable))
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, "products_config.json")


def load_products() -> list[dict]:
    """加载产品列表；首次无文件时以两个母版种子写入并返回。

    解决「管理产品」里编辑/新增的产品在退出软件再打开后丢失的问题：
    产品列表持久化到 products_config.json，启动时优先读取。
    """
    path = _products_config_path()
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                # 2026-12-11 迁移：旧配方里的非母版产品（可删除）归入「复制」页；
                # 新版本新建产品显式带 is_template=True，复制品显式带 is_copy=True。
                for p in data:
                    if not isinstance(p, dict):
                        continue
                    if p.get("is_copy") is None and not p.get("is_template", False):
                        p["is_copy"] = True
                return data
        except Exception:
            # 损坏则回退到母版种子
            pass
    seed = _make_template_products()
    save_products(seed)
    return seed


def save_products(products: list[dict]) -> bool:
    """把产品列表持久化到 products_config.json。"""
    path = _products_config_path()
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(products, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False


class ProductManagerDialog(QDialog):
    def __init__(self, products: list[dict], parent=None):
        super().__init__(parent)
        self.setWindowTitle("产品管理")
        self.setFixedSize(800, 460)
        self.setModal(True)
        self.setStyleSheet(f"QDialog {{ background-color: {COLORS['bg_dark']}; }}")

        self.products = products
        # 2026-12-11：页面权限检查回调（由主窗口注入；无父窗口时全部放开，
        # 兼容独立使用 / 单元测试）
        self._permission_check = getattr(parent, "_can", None) if parent is not None else None
        self._build_ui()
        self._refresh_table()
        if self._visible_products():
            self.table.selectRow(0)
        self._apply_action_permissions()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        # 2026-12-11：产品内容按「母版 / 复制」拆成两个独立 table 页
        self.tabs = QTabWidget()
        self.tabs.setStyleSheet(
            f"QTabWidget::pane {{ border: none; background: transparent; }}"
            f"QTabBar::tab {{ background: {COLORS['bg_panel']}; "
            f"color: {COLORS['text_secondary']}; padding: 7px 18px; font-size: 12px; }}"
            f"QTabBar::tab:selected {{ background: {COLORS['bg_card']}; "
            f"color: {COLORS['text_primary']}; }}")
        self.master_table = self._make_table()
        self.copy_table = self._make_table()
        self.tabs.addTab(self.master_table, "母版")
        self.tabs.addTab(self.copy_table, "复制")
        self.tabs.currentChanged.connect(self._on_page_changed)
        root.addWidget(self.tabs, 1)

        # 底部按钮
        footer = QFrame()
        footer.setStyleSheet(f"background-color: {COLORS['bg_dark']};")
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(12)
        fl.addStretch()

        for txt, slot in [
            ("编辑产品", self._on_edit),
            ("切换产品", self._on_switch),
            ("拷贝产品", self._on_copy),
            ("删除产品", self._on_delete),
            ("导入产品", self._on_import),
            ("导出产品", self._on_export),
        ]:
            btn = QPushButton(txt)
            btn.setFixedHeight(34)
            btn.setFont(_yahei(12))
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {COLORS['accent_orange']}; color: white; "
                f"border: none; border-radius: 6px; padding: 0 16px; font-size: 12px; }}"
                f"QPushButton:hover {{ background-color: #C9430F; }}"
                f"QPushButton:pressed {{ background-color: #A9370C; }}"
            )
            btn.clicked.connect(slot)
            fl.addWidget(btn)
            _action_attr = {
                "编辑产品": "_btn_edit", "切换产品": "_btn_switch",
                "拷贝产品": "_btn_copy", "删除产品": "_btn_delete",
                "导入产品": "_btn_import", "导出产品": "_btn_export",
            }[txt]
            setattr(self, _action_attr, btn)
        root.addWidget(footer)
        # 选中行变化时按当前页权限与内置母版规则刷新按钮状态
        for _tbl in (self.master_table, self.copy_table):
            _tbl.itemSelectionChanged.connect(self._on_selection_changed)

    @property
    def table(self):
        """当前可见表格（兼容原有 `dlg.table` 用法：新手引导 / 既有测试）。"""
        return self.tabs.currentWidget() if hasattr(self, "tabs") else self.master_table

    def _make_table(self):
        """构造一个产品表格（母版页 / 复制页共用同一套样式与列定义）。"""
        headers = ["创建时间", "产品类型", "封装规格",
                   "产品类型（自定义）", "封装规格（自定义）", "产品描述",
                   "容值", "电压", "材料"]
        tbl = QTableWidget()
        tbl.setColumnCount(len(headers))
        tbl.setHorizontalHeaderLabels(headers)
        tbl.verticalHeader().setVisible(False)
        tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        tbl.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        tbl.setStyleSheet(
            f"QTableWidget {{ background-color: {COLORS['bg_card']}; "
            f"border: 1px solid {COLORS['border']}; "
            f"gridline-color: {COLORS['border']}; color: {COLORS['text_primary']}; "
            f"font-size: 12px; }}"
            f"QTableWidget::item {{ padding: 5px 6px; "
            f"border-bottom: 1px solid {COLORS['border']}; }}"
            f"QTableWidget::item:selected {{ background-color: {COLORS['accent_orange']}; "
            f"color: white; }}"
        )
        tbl.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        tbl.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        h = tbl.horizontalHeader()
        h.setVisible(True)
        h.setStyleSheet(
            f"QHeaderView::section {{ background-color: {COLORS['bg_panel']}; "
            f"color: {COLORS['text_primary']}; "
            f"border: 1px solid {COLORS['border']}; "
            f"padding: 6px 8px; font-size: 12px; font-weight: bold; }}"
        )
        h.setFont(_yahei(12, True))
        h.setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
        h.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        tbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        return tbl

    def _page_key(self):
        """当前表格页：master（母版）/ copy（复制）。"""
        return "copy" if getattr(self, "tabs", None) and self.tabs.currentIndex() == 1 else "master"

    def _visible_products(self):
        """当前页显示的产品（复制品带 is_copy；其余全部归母版页）。"""
        is_copy = self._page_key() == "copy"
        return [p for p in self.products if bool(p.get("is_copy", False)) == is_copy]

    def _selected_product(self):
        """当前页选中行对应的产品字典（非当前页可见列表的绝对下标）。"""
        row = self._selected_row()
        visible = self._visible_products()
        if 0 <= row < len(visible):
            return visible[row]
        return None

    def _on_page_changed(self, _index):
        self._refresh_table()
        if self._visible_products():
            self.table.selectRow(0)
        self._apply_action_permissions()

    def _can_action(self, action):
        """按当前页 + 动作检查细分权限（无父窗口 / 未注入检查器时全部放开）。"""
        key = PRODUCT_PAGE_PERMISSIONS[self._page_key()][action]
        if callable(self._permission_check):
            try:
                return bool(self._permission_check(key))
            except Exception:
                return False
        return True

    def _apply_action_permissions(self):
        """刷新六个动作按钮：按钮始终可点击，无权限动作在点击时弹窗提示。

        仅保留「内置母版不可删除」的选中态禁用保护（产品保护规则，非权限问题）。
        """
        mapping = {
            "edit": "_btn_edit", "switch": "_btn_switch", "copy": "_btn_copy",
            "delete": "_btn_delete", "import": "_btn_import", "export": "_btn_export",
        }
        for action, attr in mapping.items():
            btn = getattr(self, attr, None)
            if btn is None:
                continue
            enabled = True
            if action == "delete":
                sel = self._selected_product()
                if sel is not None and bool(sel.get("builtin_template", False)):
                    enabled = False
            btn.setEnabled(enabled)

    def _deny_no_permission(self):
        """无操作权限时统一弹窗提示。"""
        QMessageBox.warning(self, "无操作权限", "当前用户没有执行该操作的权限。")

    def _refresh_table(self):
        for tbl, is_copy in ((self.master_table, False), (self.copy_table, True)):
            self._fill_table(tbl, [p for p in self.products
                                   if bool(p.get("is_copy", False)) == is_copy])
        # 列宽按当前页内容自适应（含表头文字），保证列头与内容都完整显示
        tbl = self.table
        tbl.resizeColumnsToContents()
        tbl.resizeRowsToContents()
        needed = tbl.horizontalHeader().length() + 40  # 边距(32)+边框(2)+余量
        new_w = min(max(self.width(), needed), 1200)
        self.setFixedSize(new_w, self.height())

    def _fill_table(self, tbl, products):
        tbl.setRowCount(len(products))
        for r, p in enumerate(products):
            # 数值与单位分开存储，表格展示合并后的值（兼容旧配方里的完整字符串）
            cap = p.get("custom_capacitance_display", "")
            cap_unit = p.get("custom_capacitance_unit", "uF") or "uF"
            cap_show = f"{cap}{cap_unit}" if cap and not str(cap).strip().lower().endswith(
                ("pf", "nf", "uf")) else cap
            volt = p.get("custom_voltage_display", "")
            volt_show = f"{volt}V" if volt and not str(volt).strip().upper().endswith("V") else volt
            items = [
                p.get("created_at", ""),
                p.get("product_type", ""),
                p.get("product_model", ""),
                p.get("custom_type_display", ""),
                p.get("custom_model_display", ""),
                p.get("description", _description_for(p.get("product_type", ""))),
                cap_show,
                volt_show,
                p.get("custom_material_display", ""),
            ]
            for c, val in enumerate(items):
                item = QTableWidgetItem(str(val))
                item.setFont(_yahei(12))
                item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                tbl.setItem(r, c, item)

    def _selected_row(self) -> int:
        sel = self.table.selectedIndexes()
        return sel[0].row() if sel else -1

    def _on_selection_changed(self):
        """选中行变化：按当前页权限刷新按钮，内置母版始终不可删除。"""
        self._apply_action_permissions()

    def _on_edit(self):
        if not self._can_action("edit"):
            self._deny_no_permission()
            return
        product = self._selected_product()
        if product is None:
            QMessageBox.information(self, "提示", "请先选择要编辑的产品。")
            return
        dlg = NewProductDialog(self, edit_product=product)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            product.update({
                "product_type": dlg.product_type,
                "product_model": dlg.product_model,
                "product_spec": dlg.product_spec,
                "description": dlg.product_description or _description_for(dlg.product_type),
                "custom_type_display": dlg.custom_type_display,
                "custom_model_display": dlg.custom_model_display,
                "custom_capacitance_display": dlg.custom_capacitance_display,
                "custom_capacitance_unit": dlg.custom_capacitance_unit,
                "custom_voltage_display": dlg.custom_voltage_display,
                "custom_material_display": dlg.custom_material_display,
                "product_length": dlg.product_length,
                "product_length_lower_tol": dlg.product_length_lower_tol,
                "product_length_upper_tol": dlg.product_length_upper_tol,
                "product_length_spec_lower": dlg.product_length_spec_lower,
                "product_length_spec_upper": dlg.product_length_spec_upper,
                "product_width": dlg.product_width,
                "product_width_lower_tol": dlg.product_width_lower_tol,
                "product_width_upper_tol": dlg.product_width_upper_tol,
                "product_width_spec_lower": dlg.product_width_spec_lower,
                "product_width_spec_upper": dlg.product_width_spec_upper,
                "product_thickness": dlg.product_thickness,
                "product_thickness_lower_tol": dlg.product_thickness_lower_tol,
                "product_thickness_upper_tol": dlg.product_thickness_upper_tol,
                "product_thickness_spec_lower": dlg.product_thickness_spec_lower,
                "product_thickness_spec_upper": dlg.product_thickness_spec_upper,
                "camera_configs": list(dlg.camera_configs),
                **dlg.image_config_snapshot(),
            })
            self._refresh_table()
            self._select_product(product)

    def _select_product(self, product):
        """刷新表格后按产品对象重新定位选中行（跨页时自动切到对应页）。"""
        if product is None:
            return
        self.tabs.setCurrentIndex(1 if bool(product.get("is_copy", False)) else 0)
        _visible = self._visible_products()
        for _r, _p in enumerate(_visible):
            if _p is product:
                self.table.selectRow(_r)
                return

    def _on_switch(self):
        if not self._can_action("switch"):
            self._deny_no_permission()
            return
        product = self._selected_product()
        if product is None:
            QMessageBox.information(self, "提示", "请先选择要切换的产品。")
            return
        parent = self.parent()
        if parent is not None and hasattr(parent, "_switch_product"):
            parent._switch_product(product)
        self.accept()

    def _on_copy(self):
        if not self._can_action("copy"):
            self._deny_no_permission()
            return
        src = self._selected_product()
        if src is None:
            QMessageBox.information(self, "提示", "请先选择要拷贝的产品。")
            return
        new_product = {
            "id": str(uuid4()),
            "created_at": _now_str(),
            "product_type": src["product_type"],
            "product_model": src["product_model"],
            "product_spec": src["product_spec"],
            "description": src.get("description", _description_for(src["product_type"])),
            "custom_type_display": src.get("custom_type_display", ""),
            "custom_model_display": src.get("custom_model_display", ""),
            "custom_capacitance_display": src.get("custom_capacitance_display", ""),
            "custom_capacitance_unit": src.get("custom_capacitance_unit", "uF"),
            "custom_voltage_display": src.get("custom_voltage_display", ""),
            "custom_material_display": src.get("custom_material_display", ""),
            "product_length": src.get("product_length", ""),
            "product_length_lower_tol": src.get("product_length_lower_tol", "-0.05"),
            "product_length_upper_tol": src.get("product_length_upper_tol", "0.05"),
            "product_length_spec_lower": src.get("product_length_spec_lower", ""),
            "product_length_spec_upper": src.get("product_length_spec_upper", ""),
            "product_width": src.get("product_width", ""),
            "product_width_lower_tol": src.get("product_width_lower_tol", "-0.05"),
            "product_width_upper_tol": src.get("product_width_upper_tol", "0.05"),
            "product_width_spec_lower": src.get("product_width_spec_lower", ""),
            "product_width_spec_upper": src.get("product_width_spec_upper", ""),
            "product_thickness": src.get("product_thickness", ""),
            "product_thickness_lower_tol": src.get("product_thickness_lower_tol", "-0.05"),
            "product_thickness_upper_tol": src.get("product_thickness_upper_tol", "0.05"),
            "product_thickness_spec_lower": src.get("product_thickness_spec_lower", ""),
            "product_thickness_spec_upper": src.get("product_thickness_spec_upper", ""),
            "camera_configs": list(src.get("camera_configs", NewProductDialog.CAMERA_DEFAULTS)),
            "camera_image_config": src.get("camera_image_config", NewProductDialog.DEFAULT_IMAGE_CONFIG),
            "image_width": src.get("image_width", NewProductDialog.IMAGE_CONFIG_DETAILS[NewProductDialog.DEFAULT_IMAGE_CONFIG][0]),
            "image_height": src.get("image_height", NewProductDialog.IMAGE_CONFIG_DETAILS[NewProductDialog.DEFAULT_IMAGE_CONFIG][1]),
            "offset_x": src.get("offset_x", 0),
            "offset_y": src.get("offset_y", 0),
            # 2026-12-11：复制品带 is_copy 标记，进入产品管理「复制」页
            "is_copy": True,
            "is_template": False,
        }
        self.products.append(new_product)
        self._refresh_table()
        self._select_product(new_product)

    def _on_delete(self):
        if not self._can_action("delete"):
            self._deny_no_permission()
            return
        product = self._selected_product()
        if product is None:
            QMessageBox.information(self, "提示", "请先选择要删除的产品。")
            return
        if product.get("builtin_template", False):
            QMessageBox.information(self, "提示", "内置母版产品不可删除。\n可通过「拷贝产品」复制母版后，再修改封装规格等内容。")
            return
        reply = QMessageBox.question(
            self, "确认删除",
            f"确定要删除产品「{product['product_type']} {product['product_model']} {product['product_spec']}」吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.products.remove(product)
            self._refresh_table()
            visible = self._visible_products()
            if visible:
                self.table.selectRow(0)
            self._apply_action_permissions()

    def _on_import(self):
        if not self._can_action("import"):
            self._deny_no_permission()
            return
        QMessageBox.information(self, "提示", "导入产品功能开发中。")

    def _on_export(self):
        if not self._can_action("export"):
            self._deny_no_permission()
            return
        QMessageBox.information(self, "提示", "导出产品功能开发中。")
