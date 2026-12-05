"""プリセット（最大 6 武器タブ・キー → 表／裏パレットアクションキーワード・武器切替）を GUI から作成・編集するダイアログ。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
)

from ..presets import (
    BACK_PALETTE_MODE_HOLD,
    BACK_PALETTE_MODE_TOGGLE,
    MAX_WEAPONS,
    ActionPreset,
    PresetManager,
    WeaponPalette,
    normalize_key_token,
    normalize_switch_expr,
    sanitize_preset_id,
)
from .key_capture import KeyCaptureDialog

_FIXED_COL_COUNT = 4  # 0:キー, 1:表KW, 2:裏KW, 3:裏切替


class _AddWeaponTabDialog(QDialog):
    """新しい武器タブの名前と、コピー元タブ（任意）を選択する子ダイアログ。"""

    def __init__(
        self,
        *,
        default_name: str,
        existing_weapon_names: list[str],
        default_copy_index: int = 0,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.weapon_name: str = default_name
        self.copy_source_index: int | None = None

        self.setWindowTitle("武器タブを追加")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.resize(400, 170)

        root = QVBoxLayout(self)
        root.setSpacing(10)

        name_row = QHBoxLayout()
        name_row.addWidget(QLabel("新しい武器名:"))
        self._name_edit = QLineEdit(default_name)
        self._name_edit.selectAll()
        name_row.addWidget(self._name_edit, 1)
        root.addLayout(name_row)

        copy_row = QHBoxLayout()
        copy_row.addWidget(QLabel("コピー元のタブ:"))
        self._copy_combo = QComboBox()
        self._copy_combo.addItem("コピーしない（標準の初期行で作成）", None)
        for idx, w_name in enumerate(existing_weapon_names):
            self._copy_combo.addItem(f"{w_name} からコピー", idx)

        if 0 <= default_copy_index < len(existing_weapon_names):
            self._copy_combo.setCurrentIndex(default_copy_index + 1)
        copy_row.addWidget(self._copy_combo, 1)
        root.addLayout(copy_row)

        hint = QLabel("※コピー元を選ぶと、そのタブのキー設定・表/裏キーワード・切替設定を引き継ぎます。")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #64748B; font-size: 11px;")
        root.addWidget(hint)

        bottom = QHBoxLayout()
        bottom.addStretch(1)
        btn_ok = QPushButton("追加")
        btn_ok.setDefault(True)
        btn_ok.clicked.connect(self._on_accept)
        bottom.addWidget(btn_ok)

        btn_cancel = QPushButton("キャンセル")
        btn_cancel.clicked.connect(self.reject)
        bottom.addWidget(btn_cancel)
        root.addLayout(bottom)

    def _on_accept(self) -> None:
        name = self._name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "武器名未入力", "新しい武器名（タブ名）を入力してください。")
            return
        self.weapon_name = name
        data = self._copy_combo.currentData()
        self.copy_source_index = int(data) if isinstance(data, int) else None
        self.accept()


class PresetEditorDialog(QDialog):
    """武器タブごと（最大 6 武器）の表・裏パレットキーワードおよび裏切替・武器切替キーを編集するダイアログ。"""

    def __init__(
        self,
        preset_manager: PresetManager,
        active_preset_id: str,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._manager = preset_manager
        self.selected_preset_id: str = active_preset_id
        self._current_preset_id: str | None = None
        self._updating_checks: bool = False

        self.setWindowTitle("プリセット編集（武器タブ・表／裏パレット・武器切替対応）")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.resize(860, 580)

        self._build_ui()
        self._reload_combo(select_id=active_preset_id)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)

        # 上部: プリセット選択・作成・複製・削除
        top_row = QHBoxLayout()
        top_row.addWidget(QLabel("プリセット:"))
        self._combo = QComboBox()
        self._combo.currentIndexChanged.connect(self._on_combo_changed)
        top_row.addWidget(self._combo, 1)

        btn_new = QPushButton("新規")
        btn_new.clicked.connect(self._on_new_preset)
        top_row.addWidget(btn_new)

        btn_dup = QPushButton("複製")
        btn_dup.clicked.connect(self._on_duplicate_preset)
        top_row.addWidget(btn_dup)

        btn_del = QPushButton("削除")
        btn_del.clicked.connect(self._on_delete_preset)
        top_row.addWidget(btn_del)
        root.addLayout(top_row)

        # 表示名
        name_row = QHBoxLayout()
        name_row.addWidget(QLabel("表示名:"))
        self._name_edit = QLineEdit()
        self._name_edit.setPlaceholderText("例: PSO2:NGS ハンター用")
        name_row.addWidget(self._name_edit, 1)
        root.addLayout(name_row)

        # 裏パレット切替方式（ラジオボタン: 長押し / 1回押し切替）
        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("裏パレット切替方式:"))
        self._mode_group = QButtonGroup(self)
        self._radio_hold = QRadioButton("長押し（押している間だけ裏パレット）")
        self._radio_toggle = QRadioButton("1回押し切替（押すたびに表⇔裏を切替）")
        self._radio_hold.setChecked(True)
        self._mode_group.addButton(self._radio_hold)
        self._mode_group.addButton(self._radio_toggle)
        mode_row.addWidget(self._radio_hold)
        mode_row.addWidget(self._radio_toggle)
        mode_row.addStretch(1)
        root.addLayout(mode_row)

        # 武器タブ管理バー（最大 6 武器）
        weapon_bar = QHBoxLayout()
        weapon_bar.addWidget(QLabel("武器タブ:"))

        self._btn_add_weapon = QPushButton("＋ 武器タブ追加")
        self._btn_add_weapon.clicked.connect(self._on_add_weapon_tab)
        weapon_bar.addWidget(self._btn_add_weapon)

        self._btn_rename_weapon = QPushButton("武器名を変更")
        self._btn_rename_weapon.clicked.connect(self._on_rename_weapon_tab)
        weapon_bar.addWidget(self._btn_rename_weapon)

        self._btn_del_weapon = QPushButton("選択タブを削除")
        self._btn_del_weapon.clicked.connect(self._on_delete_weapon_tab)
        weapon_bar.addWidget(self._btn_del_weapon)

        weapon_bar.addStretch(1)
        self._weapon_count_label = QLabel(f"1 / {MAX_WEAPONS}")
        self._weapon_count_label.setStyleSheet("color: #0369A1; font-weight: bold;")
        weapon_bar.addWidget(self._weapon_count_label)
        root.addLayout(weapon_bar)

        # ヒント
        hint = QLabel(
            "※「キー / 同時押し」欄をダブルクリック（または下の「⌨ キーを押して入力」）すると、実際にキー・マウス・同時押し長押しで登録できます。\n"
            "※「→武器名」にチェックを入れたキーを押すと、その武器タブへ切り替わりログ表示も切り替わります（タブのダブルクリックでも武器名変更可）。"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #64748B; font-size: 11px;")
        root.addWidget(hint)

        # 武器タブ QTabWidget（各タブに QTableWidget を格納）
        self._weapon_tabs = QTabWidget()
        self._weapon_tabs.tabBarDoubleClicked.connect(self._on_rename_weapon_tab_at)
        root.addWidget(self._weapon_tabs, 1)

        # 行追加・キーキャプチャ・削除ボタン（現在選択中の武器タブに対して操作）
        row_ops = QHBoxLayout()
        btn_add_row = QPushButton("＋ 行を追加")
        btn_add_row.clicked.connect(self._on_add_row)
        row_ops.addWidget(btn_add_row)

        btn_capture_key = QPushButton("⌨ キーを押して入力")
        btn_capture_key.clicked.connect(self._on_capture_key_for_selected_row)
        row_ops.addWidget(btn_capture_key)

        btn_remove_row = QPushButton("選択行を削除")
        btn_remove_row.clicked.connect(self._on_remove_row)
        row_ops.addWidget(btn_remove_row)
        row_ops.addStretch(1)
        root.addLayout(row_ops)

        # 下部: 保存 / 閉じる
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        btn_save = QPushButton("保存して適用")
        btn_save.setDefault(True)
        btn_save.clicked.connect(self._on_save_and_accept)
        bottom.addWidget(btn_save)

        btn_cancel = QPushButton("閉じる")
        btn_cancel.clicked.connect(self.reject)
        bottom.addWidget(btn_cancel)
        root.addLayout(bottom)

    @staticmethod
    def _create_key_cell_item(text: str) -> QTableWidgetItem:
        item = QTableWidgetItem(text)
        item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        item.setToolTip("ダブルクリックでキー・マウス・同時押しを直接入力できます")
        return item

    @staticmethod
    def _create_checkbox_item(*, checked: bool, tooltip: str) -> QTableWidgetItem:
        item = QTableWidgetItem("")
        item.setFlags(
            Qt.ItemFlag.ItemIsUserCheckable
            | Qt.ItemFlag.ItemIsEnabled
            | Qt.ItemFlag.ItemIsSelectable
        )
        item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        item.setToolTip(tooltip)
        return item

    def _get_weapon_names(self) -> list[str]:
        return [self._weapon_tabs.tabText(i) for i in range(self._weapon_tabs.count())]

    def _create_weapon_table(self, weapon_names: list[str]) -> QTableWidget:
        col_count = _FIXED_COL_COUNT + len(weapon_names)
        table = QTableWidget(0, col_count)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.itemChanged.connect(lambda item, t=table: self._on_table_item_changed(t, item))
        table.cellDoubleClicked.connect(
            lambda r, c, t=table: self._on_cell_double_clicked(t, r, c)
        )
        self._apply_table_headers(table, weapon_names)
        return table

    def _on_cell_double_clicked(self, table: QTableWidget, row: int, col: int) -> None:
        if col == 0:
            self._capture_key_for_row(table, row)

    def _on_capture_key_for_selected_row(self) -> None:
        table = self._current_table()
        if table is None:
            return
        row = table.currentRow()
        if row < 0:
            QMessageBox.information(self, "行未選択", "キーを設定する行を選択してください。")
            return
        self._capture_key_for_row(table, row)

    def _capture_key_for_row(self, table: QTableWidget, row: int) -> bool:
        item = table.item(row, 0)
        initial = item.text() if item else ""
        dlg = KeyCaptureDialog(initial_value=initial, parent=self)
        if dlg.exec() and dlg.captured_key:
            table.setItem(row, 0, self._create_key_cell_item(dlg.captured_key))
            return True
        return False

    def _apply_table_headers(self, table: QTableWidget, weapon_names: list[str]) -> None:
        headers = ["キー / 同時押し", "表キーワード", "裏パレットキーワード", "裏切替"]
        headers.extend(f"→{wname}" for wname in weapon_names)
        table.setColumnCount(len(headers))
        table.setHorizontalHeaderLabels(headers)

        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        for col in range(_FIXED_COL_COUNT, len(headers)):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)

    def _refresh_all_weapon_headers_and_buttons(self) -> None:
        weapon_names = self._get_weapon_names()
        count = len(weapon_names)
        for i in range(count):
            table = self._weapon_tabs.widget(i)
            if isinstance(table, QTableWidget):
                self._apply_table_headers(table, weapon_names)
        self._weapon_count_label.setText(f"{count} / {MAX_WEAPONS}")
        self._btn_add_weapon.setEnabled(count < MAX_WEAPONS)
        self._btn_del_weapon.setEnabled(count > 1)
        self._btn_rename_weapon.setEnabled(count >= 1)

    def _on_table_item_changed(self, table: QTableWidget, item: QTableWidgetItem) -> None:
        """同一行内の武器切替チェックを排他制御し、他タブの同一キー行とも同期する。"""
        if self._updating_checks:
            return
        col = item.column()
        if col < _FIXED_COL_COUNT:
            return
        is_checked = item.checkState() == Qt.CheckState.Checked
        row = item.row()
        key_item = table.item(row, 0)
        norm_expr = normalize_switch_expr(key_item.text()) if key_item else ""

        self._updating_checks = True
        try:
            # 同一行内の他武器列を排他 OFF
            if is_checked:
                for other_col in range(_FIXED_COL_COUNT, table.columnCount()):
                    if other_col == col:
                        continue
                    other_item = table.item(row, other_col)
                    if other_item is not None and other_item.checkState() == Qt.CheckState.Checked:
                        other_item.setCheckState(Qt.CheckState.Unchecked)

            # 他タブに同じキーの行があればチェック状態を同期して保存時の矛盾を防ぐ
            if norm_expr:
                for tab_idx in range(self._weapon_tabs.count()):
                    other_table = self._weapon_tabs.widget(tab_idx)
                    if not isinstance(other_table, QTableWidget) or other_table is table:
                        continue
                    for r in range(other_table.rowCount()):
                        ok_item = other_table.item(r, 0)
                        if not ok_item or normalize_switch_expr(ok_item.text()) != norm_expr:
                            continue
                        for c in range(_FIXED_COL_COUNT, other_table.columnCount()):
                            cell = other_table.item(r, c)
                            if cell is None:
                                continue
                            if c == col:
                                cell.setCheckState(
                                    Qt.CheckState.Checked if is_checked else Qt.CheckState.Unchecked
                                )
                            elif is_checked and cell.checkState() == Qt.CheckState.Checked:
                                cell.setCheckState(Qt.CheckState.Unchecked)
        finally:
            self._updating_checks = False

    def _current_table(self) -> QTableWidget | None:
        w = self._weapon_tabs.currentWidget()
        return w if isinstance(w, QTableWidget) else None

    def _reload_combo(self, select_id: str | None = None) -> None:
        self._combo.blockSignals(True)
        self._combo.clear()
        presets = self._manager.list_presets()
        target_index = 0
        for idx, preset in enumerate(presets):
            self._combo.addItem(f"{preset.name} ({preset.preset_id})", preset.preset_id)
            if select_id and preset.preset_id == select_id:
                target_index = idx
        self._combo.blockSignals(False)

        if presets:
            self._combo.setCurrentIndex(target_index)
            self._load_preset_into_form(presets[target_index].preset_id)
        else:
            self._current_preset_id = None
            self._name_edit.clear()
            self._radio_hold.setChecked(True)
            self._weapon_tabs.clear()
            self._refresh_all_weapon_headers_and_buttons()

    def _on_combo_changed(self, index: int) -> None:
        preset_id = self._combo.itemData(index)
        if isinstance(preset_id, str):
            self._load_preset_into_form(preset_id)

    def _populate_weapon_table(
        self,
        table: QTableWidget,
        weapon: WeaponPalette,
        *,
        weapon_names: list[str],
        back_switch_norm: set[str],
        weapon_switch_expr_map: dict[str, int],
        all_weapon_switch_raw: list[str],
        include_weapon_switch_rows: bool,
    ) -> None:
        """1 つの武器タブ用テーブルにキー行・表裏KW・チェックボックスを展開する。"""
        single_rows: dict[str, tuple[str, str, str]] = {}
        for k, v in weapon.bindings.items():
            nk = normalize_key_token(k)
            single_rows[nk] = (k, v, "")
        for k, v in weapon.back_bindings.items():
            nk = normalize_key_token(k)
            if nk in single_rows:
                raw_k, front_v, _ = single_rows[nk]
                single_rows[nk] = (raw_k, front_v, v)
            else:
                single_rows[nk] = (k, "", v)

        combo_rows: dict[str, tuple[str, str, str]] = {}
        for k, v in weapon.combos.items():
            ck = normalize_switch_expr(k) or k.strip().upper()
            combo_rows[ck] = (k, v, "")
        for k, v in weapon.back_combos.items():
            ck = normalize_switch_expr(k) or k.strip().upper()
            if ck in combo_rows:
                raw_k, front_v, _ = combo_rows[ck]
                combo_rows[ck] = (raw_k, front_v, v)
            else:
                combo_rows[ck] = (k, "", v)

        # 武器切替キー（単体・同時押し両方）がテーブルに無ければ行として展開
        switch_sources = list(all_weapon_switch_raw) if include_weapon_switch_rows else list(weapon.switch_keys)
        for k in switch_sources:
            norm_expr = normalize_switch_expr(k)
            if not norm_expr:
                continue
            if "+" in k:
                if norm_expr not in combo_rows:
                    combo_rows[norm_expr] = (k, "", "")
            else:
                if norm_expr not in single_rows:
                    single_rows[norm_expr] = (k, "", "")

        all_rows = list(single_rows.values()) + list(combo_rows.values())
        self._updating_checks = True
        try:
            table.setRowCount(len(all_rows))
            for r, (key_expr, front_kw, back_kw) in enumerate(all_rows):
                table.setItem(r, 0, self._create_key_cell_item(key_expr))
                table.setItem(r, 1, QTableWidgetItem(front_kw))
                table.setItem(r, 2, QTableWidgetItem(back_kw))

                is_combo = "+" in key_expr
                norm_k = normalize_key_token(key_expr) if not is_combo else ""
                is_back_sw = bool(norm_k and norm_k in back_switch_norm)
                table.setItem(
                    r,
                    3,
                    self._create_checkbox_item(
                        checked=is_back_sw,
                        tooltip="チェックすると、このキーが裏パレット切替ボタンとして機能します",
                    ),
                )

                norm_expr = normalize_switch_expr(key_expr)
                target_weapon_idx = weapon_switch_expr_map.get(norm_expr, -1) if norm_expr else -1
                for w_idx, w_name in enumerate(weapon_names):
                    table.setItem(
                        r,
                        _FIXED_COL_COUNT + w_idx,
                        self._create_checkbox_item(
                            checked=(target_weapon_idx == w_idx),
                            tooltip=f"チェックすると、このキーを押したときに「{w_name}」タブへ切り替わります",
                        ),
                    )
        finally:
            self._updating_checks = False

    def _load_preset_into_form(self, preset_id: str) -> None:
        preset = self._manager.get(preset_id)
        if preset is None:
            return
        self._current_preset_id = preset_id
        self._name_edit.setText(preset.name)

        if preset.back_palette_mode == BACK_PALETTE_MODE_TOGGLE:
            self._radio_toggle.setChecked(True)
        else:
            self._radio_hold.setChecked(True)

        weapons = preset.weapons[:MAX_WEAPONS] or [WeaponPalette(name="武器1")]
        weapon_names = [w.name for w in weapons]
        back_switch_norm = preset.normalized_switch_codes
        weapon_switch_expr_map = preset.normalized_weapon_switch_expr_map
        all_weapon_switch_raw: list[str] = []
        for w in weapons:
            all_weapon_switch_raw.extend(w.switch_keys)

        self._weapon_tabs.clear()
        for w_idx, weapon in enumerate(weapons):
            table = self._create_weapon_table(weapon_names)
            self._populate_weapon_table(
                table,
                weapon,
                weapon_names=weapon_names,
                back_switch_norm=back_switch_norm,
                weapon_switch_expr_map=weapon_switch_expr_map,
                all_weapon_switch_raw=all_weapon_switch_raw,
                include_weapon_switch_rows=True,
            )
            self._weapon_tabs.addTab(table, weapon.name)

        self._refresh_all_weapon_headers_and_buttons()

    def _on_add_weapon_tab(self) -> None:
        count = self._weapon_tabs.count()
        if count >= MAX_WEAPONS:
            QMessageBox.information(
                self,
                "武器タブ上限",
                f"PSO2:NGS の武器パレットに合わせて、登録できる武器タブは最大 {MAX_WEAPONS} 個までです。",
            )
            return

        existing_names = self._get_weapon_names()
        dlg = _AddWeaponTabDialog(
            default_name=f"武器{count + 1}",
            existing_weapon_names=existing_names,
            default_copy_index=max(0, self._weapon_tabs.currentIndex()),
            parent=self,
        )
        if not dlg.exec():
            return
        new_name = dlg.weapon_name
        copy_src_idx = dlg.copy_source_index

        # 既存タブのテーブル末尾に新しい武器切替チェックボックス列を追加
        new_col_idx = _FIXED_COL_COUNT + count
        self._updating_checks = True
        try:
            for i in range(count):
                t = self._weapon_tabs.widget(i)
                if isinstance(t, QTableWidget):
                    t.insertColumn(new_col_idx)
                    for r in range(t.rowCount()):
                        t.setItem(
                            r,
                            new_col_idx,
                            self._create_checkbox_item(
                                checked=False,
                                tooltip=f"チェックすると、このキーを押したときに「{new_name}」タブへ切り替わります",
                            ),
                        )
        finally:
            self._updating_checks = False

        weapon_names = existing_names + [new_name]
        new_table = self._create_weapon_table(weapon_names)

        src_table = (
            self._weapon_tabs.widget(copy_src_idx)
            if copy_src_idx is not None and 0 <= copy_src_idx < count
            else None
        )
        if isinstance(src_table, QTableWidget):
            self._clone_weapon_table_rows(src_table, new_table, weapon_names)
        else:
            # コピーなしの場合は基本的な操作キーを初期行として入れる
            starter = WeaponPalette(
                name=new_name,
                bindings={
                    "MOUSE_LMB": "通常攻撃",
                    "MOUSE_RMB": "武器アクション",
                    "MOUSE_MB4": "PA1",
                    "MOUSE_MB5": "PA2",
                },
                back_bindings={
                    "MOUSE_LMB": "PA3（裏）",
                    "MOUSE_RMB": "PA4（裏）",
                },
            )
            self._populate_weapon_table(
                new_table,
                starter,
                weapon_names=weapon_names,
                back_switch_norm=set(),
                weapon_switch_expr_map={},
                all_weapon_switch_raw=[],
                include_weapon_switch_rows=False,
            )

        new_idx = self._weapon_tabs.addTab(new_table, new_name)
        self._weapon_tabs.setCurrentIndex(new_idx)
        self._refresh_all_weapon_headers_and_buttons()

    def _clone_weapon_table_rows(
        self,
        src_table: QTableWidget,
        dst_table: QTableWidget,
        weapon_names: list[str],
    ) -> None:
        """コピー元タブのテーブル全行（キー・表/裏KW・各チェックボックス）を新タブへ複製する。"""
        row_count = src_table.rowCount()
        self._updating_checks = True
        try:
            dst_table.setRowCount(row_count)
            for r in range(row_count):
                src_key = src_table.item(r, 0)
                dst_table.setItem(r, 0, self._create_key_cell_item(src_key.text() if src_key else ""))
                for c in (1, 2):
                    src_item = src_table.item(r, c)
                    dst_table.setItem(r, c, QTableWidgetItem(src_item.text() if src_item else ""))

                src_back = src_table.item(r, 3)
                back_checked = bool(src_back and src_back.checkState() == Qt.CheckState.Checked)
                dst_table.setItem(
                    r,
                    3,
                    self._create_checkbox_item(
                        checked=back_checked,
                        tooltip="チェックすると、このキーが裏パレット切替ボタンとして機能します",
                    ),
                )

                for w_idx, w_name in enumerate(weapon_names):
                    col = _FIXED_COL_COUNT + w_idx
                    src_w = src_table.item(r, col) if col < src_table.columnCount() else None
                    w_checked = bool(src_w and src_w.checkState() == Qt.CheckState.Checked)
                    dst_table.setItem(
                        r,
                        col,
                        self._create_checkbox_item(
                            checked=w_checked,
                            tooltip=f"チェックすると、このキーを押したときに「{w_name}」タブへ切り替わります",
                        ),
                    )
        finally:
            self._updating_checks = False

    def _on_rename_weapon_tab(self) -> None:
        idx = self._weapon_tabs.currentIndex()
        if idx >= 0:
            self._on_rename_weapon_tab_at(idx)

    def _on_rename_weapon_tab_at(self, idx: int) -> None:
        if idx < 0 or idx >= self._weapon_tabs.count():
            return
        current_name = self._weapon_tabs.tabText(idx)
        new_name, ok = QInputDialog.getText(
            self,
            "武器名を変更",
            "新しい武器名（タブ名）:",
            text=current_name,
        )
        if not ok or not new_name.strip():
            return
        self._weapon_tabs.setTabText(idx, new_name.strip())
        self._refresh_all_weapon_headers_and_buttons()

    def _on_delete_weapon_tab(self) -> None:
        count = self._weapon_tabs.count()
        if count <= 1:
            return
        idx = self._weapon_tabs.currentIndex()
        if idx < 0:
            return
        w_name = self._weapon_tabs.tabText(idx)
        ans = QMessageBox.question(
            self,
            "武器タブを削除",
            f"武器タブ「{w_name}」を削除しますか？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return

        # タブを削除し、残りの全タブのテーブルから該当武器の切替列も削除
        self._weapon_tabs.removeTab(idx)
        remove_col = _FIXED_COL_COUNT + idx
        for i in range(self._weapon_tabs.count()):
            t = self._weapon_tabs.widget(i)
            if isinstance(t, QTableWidget) and remove_col < t.columnCount():
                t.removeColumn(remove_col)
        self._refresh_all_weapon_headers_and_buttons()

    def _collect_form_to_preset(self, preset_id: str) -> ActionPreset:
        existing = self._manager.get(preset_id)
        description = existing.description if existing else ""
        name = self._name_edit.text().strip() or preset_id
        mode = (
            BACK_PALETTE_MODE_TOGGLE
            if self._radio_toggle.isChecked()
            else BACK_PALETTE_MODE_HOLD
        )

        weapon_count = self._weapon_tabs.count()
        weapon_switch_lists: list[list[str]] = [[] for _ in range(weapon_count)]
        seen_weapon_switch_norm: list[set[str]] = [set() for _ in range(weapon_count)]
        back_switch_keys: list[str] = []
        seen_back_switch_norm: set[str] = set()

        weapons: list[WeaponPalette] = []
        for tab_idx in range(weapon_count):
            w_name = self._weapon_tabs.tabText(tab_idx).strip() or f"武器{tab_idx + 1}"
            table = self._weapon_tabs.widget(tab_idx)
            bindings: dict[str, str] = {}
            back_bindings: dict[str, str] = {}
            combos: dict[str, str] = {}
            back_combos: dict[str, str] = {}

            if isinstance(table, QTableWidget):
                for r in range(table.rowCount()):
                    key_item = table.item(r, 0)
                    front_item = table.item(r, 1)
                    back_item = table.item(r, 2)
                    sw_item = table.item(r, 3)

                    key_expr = key_item.text().strip() if key_item else ""
                    front_kw = front_item.text().strip() if front_item else ""
                    back_kw = back_item.text().strip() if back_item else ""
                    is_back_sw = bool(sw_item and sw_item.checkState() == Qt.CheckState.Checked)

                    if not key_expr:
                        continue

                    if "+" in key_expr:
                        if front_kw:
                            combos[key_expr] = front_kw
                        if back_kw:
                            back_combos[key_expr] = back_kw
                    else:
                        if front_kw:
                            bindings[key_expr] = front_kw
                        if back_kw:
                            back_bindings[key_expr] = back_kw
                        norm = normalize_key_token(key_expr)
                        if is_back_sw and norm and norm not in seen_back_switch_norm:
                            back_switch_keys.append(key_expr)
                            seen_back_switch_norm.add(norm)

                    # 可変の武器切替チェックボックス列を収集（単体キー・同時押しコンボ両対応）
                    norm_expr = normalize_switch_expr(key_expr)
                    if norm_expr:
                        for w_col in range(weapon_count):
                            w_item = table.item(r, _FIXED_COL_COUNT + w_col)
                            if (
                                w_item is not None
                                and w_item.checkState() == Qt.CheckState.Checked
                                and norm_expr not in seen_weapon_switch_norm[w_col]
                            ):
                                weapon_switch_lists[w_col].append(key_expr)
                                seen_weapon_switch_norm[w_col].add(norm_expr)

            weapons.append(
                WeaponPalette(
                    name=w_name,
                    bindings=bindings,
                    back_bindings=back_bindings,
                    combos=combos,
                    back_combos=back_combos,
                )
            )

        for w_idx, w_palette in enumerate(weapons):
            w_palette.switch_keys = weapon_switch_lists[w_idx]

        if not weapons:
            weapons = [WeaponPalette(name="武器1")]

        return ActionPreset(
            preset_id=preset_id,
            name=name,
            description=description,
            switch_keys=back_switch_keys,
            back_palette_mode=mode,
            weapons=weapons,
        )

    def _allocate_unique_id(self, base_name: str) -> str:
        base_id = sanitize_preset_id(base_name)
        candidate = base_id
        n = 2
        while self._manager.get(candidate) is not None:
            candidate = f"{base_id}_{n}"
            n += 1
        return candidate

    def _on_new_preset(self) -> None:
        name, ok = QInputDialog.getText(self, "新規プリセット", "新しいプリセット名:")
        if not ok or not name.strip():
            return
        preset_id = self._allocate_unique_id(name)
        preset = ActionPreset(
            preset_id=preset_id,
            name=name.strip(),
            switch_keys=["R"],
            back_palette_mode=BACK_PALETTE_MODE_HOLD,
            weapons=[
                WeaponPalette(
                    name="武器1",
                    bindings={"LMB": "通常攻撃", "R": "裏パレット切替"},
                    back_bindings={"LMB": "PA3（裏）"},
                )
            ],
        )
        self._manager.save_preset(preset)
        self._reload_combo(select_id=preset_id)

    def _on_duplicate_preset(self) -> None:
        if not self._current_preset_id:
            return
        current = self._collect_form_to_preset(self._current_preset_id)
        default_name = f"{current.name} (コピー)"
        name, ok = QInputDialog.getText(self, "プリセットを複製", "複製後の名前:", text=default_name)
        if not ok or not name.strip():
            return
        new_id = self._allocate_unique_id(name)
        copied_weapons = [
            WeaponPalette(
                name=w.name,
                bindings=dict(w.bindings),
                back_bindings=dict(w.back_bindings),
                combos=dict(w.combos),
                back_combos=dict(w.back_combos),
                switch_keys=list(w.switch_keys),
            )
            for w in current.weapons
        ]
        copied = ActionPreset(
            preset_id=new_id,
            name=name.strip(),
            description=current.description,
            switch_keys=list(current.switch_keys),
            back_palette_mode=current.back_palette_mode,
            weapons=copied_weapons,
        )
        self._manager.save_preset(copied)
        self._reload_combo(select_id=new_id)

    def _on_delete_preset(self) -> None:
        if not self._current_preset_id:
            return
        preset = self._manager.get(self._current_preset_id)
        label = preset.name if preset else self._current_preset_id
        ans = QMessageBox.question(
            self,
            "プリセット削除",
            f"プリセット「{label}」を削除しますか？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        self._manager.delete_preset(self._current_preset_id)
        self._reload_combo()

    def _on_add_row(self) -> None:
        table = self._current_table()
        if table is None:
            return
        weapon_names = self._get_weapon_names()
        row = table.rowCount()
        self._updating_checks = True
        try:
            table.insertRow(row)
            table.setItem(row, 0, self._create_key_cell_item(""))
            table.setItem(row, 1, QTableWidgetItem(""))
            table.setItem(row, 2, QTableWidgetItem(""))
            table.setItem(
                row,
                3,
                self._create_checkbox_item(
                    checked=False,
                    tooltip="チェックすると、このキーが裏パレット切替ボタンとして機能します",
                ),
            )
            for w_idx, w_name in enumerate(weapon_names):
                table.setItem(
                    row,
                    _FIXED_COL_COUNT + w_idx,
                    self._create_checkbox_item(
                        checked=False,
                        tooltip=f"チェックすると、このキーを押したときに「{w_name}」タブへ切り替わります",
                    ),
                )
        finally:
            self._updating_checks = False
        table.setCurrentCell(row, 0)
        if self._capture_key_for_row(table, row):
            # キー設定が終わったらすぐ表キーワードを入力できるよう隣セルへ移動
            table.setCurrentCell(row, 1)
            table.editItem(table.item(row, 1))

    def _on_remove_row(self) -> None:
        table = self._current_table()
        if table is None:
            return
        rows = sorted({idx.row() for idx in table.selectedIndexes()}, reverse=True)
        for r in rows:
            table.removeRow(r)

    def _find_duplicate_keys(self) -> list[str]:
        """各武器タブ内で正規化後に重複しているキー表記を検出して返す。"""
        duplicates: list[str] = []
        for tab_idx in range(self._weapon_tabs.count()):
            table = self._weapon_tabs.widget(tab_idx)
            if not isinstance(table, QTableWidget):
                continue
            w_name = self._weapon_tabs.tabText(tab_idx)
            seen: dict[str, str] = {}
            for r in range(table.rowCount()):
                key_item = table.item(r, 0)
                key_expr = key_item.text().strip() if key_item else ""
                if not key_expr:
                    continue
                if "+" in key_expr:
                    parts = sorted(
                        p for p in (normalize_key_token(t) for t in key_expr.split("+")) if p
                    )
                    norm_key = "+".join(parts)
                else:
                    norm_key = normalize_key_token(key_expr)
                if not norm_key:
                    continue
                if norm_key in seen:
                    msg = f"[{w_name}] {seen[norm_key]} / {key_expr}"
                    if msg not in duplicates:
                        duplicates.append(msg)
                else:
                    seen[norm_key] = key_expr
        return duplicates

    def _on_save_and_accept(self) -> None:
        duplicates = self._find_duplicate_keys()
        if duplicates:
            ans = QMessageBox.question(
                self,
                "重複キーの確認",
                "同じキーを指す行が重複しています（下の行が優先されます）:\n"
                + "\n".join(f"  ・{d}" for d in duplicates)
                + "\n\nこのまま保存しますか？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return

        if not self._current_preset_id:
            name = self._name_edit.text().strip() or "カスタムプリセット"
            self._current_preset_id = self._allocate_unique_id(name)
        preset = self._collect_form_to_preset(self._current_preset_id)
        try:
            self._manager.save_preset(preset)
        except OSError as exc:
            QMessageBox.critical(
                self,
                "保存エラー",
                f"プリセットの保存に失敗しました。\nフォルダの書き込み権限を確認してください。\n\n詳細: {exc}",
            )
            return
        self.selected_preset_id = preset.preset_id
        self.accept()
