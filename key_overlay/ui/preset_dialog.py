"""プリセット（キー → 表／裏パレットアクションキーワード）を GUI から作成・編集するダイアログ。"""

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
    QVBoxLayout,
)

from ..presets import (
    BACK_PALETTE_MODE_HOLD,
    BACK_PALETTE_MODE_TOGGLE,
    ActionPreset,
    PresetManager,
    normalize_key_token,
    sanitize_preset_id,
)


class PresetEditorDialog(QDialog):
    """特定キー／同時押しに対する表・裏パレットの表示キーワードおよび切替ボタンを編集するダイアログ。"""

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

        self.setWindowTitle("プリセット編集（キー → アクションキーワード / 裏パレット対応）")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.resize(700, 520)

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

        # ヒント
        hint = QLabel(
            "キー表記例: LMB / RMB / MMB / MB4 / MB5 / Wheel↑ / Shift / R / Space / 同時押し: Shift+LMB\n"
            "※「裏切替」にチェックを入れたキーで裏パレットへ切り替わります（裏欄が空のキーは表キーワードを表示）。"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #64748B; font-size: 11px;")
        root.addWidget(hint)

        # 4 列テーブル: キー / 表キーワード / 裏パレットキーワード / 裏切替チェックボックス
        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(
            ["キー / 同時押し", "表キーワード", "裏パレットキーワード", "裏切替"]
        )
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        root.addWidget(self._table, 1)

        # 行追加・削除ボタン
        row_ops = QHBoxLayout()
        btn_add_row = QPushButton("＋ 行を追加")
        btn_add_row.clicked.connect(self._on_add_row)
        row_ops.addWidget(btn_add_row)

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
    def _create_switch_checkbox_item(*, checked: bool) -> QTableWidgetItem:
        item = QTableWidgetItem("")
        item.setFlags(
            Qt.ItemFlag.ItemIsUserCheckable
            | Qt.ItemFlag.ItemIsEnabled
            | Qt.ItemFlag.ItemIsSelectable
        )
        item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        item.setToolTip("チェックすると、このキーが裏パレット切替ボタンとして機能します")
        return item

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
            self._table.setRowCount(0)

    def _on_combo_changed(self, index: int) -> None:
        preset_id = self._combo.itemData(index)
        if isinstance(preset_id, str):
            self._load_preset_into_form(preset_id)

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

        switch_norm_set = preset.normalized_switch_codes

        # 単体キーを表・裏・切替キーすべて統合して重複なく並べる
        single_rows: dict[str, tuple[str, str, str, bool]] = {}
        for k, v in preset.bindings.items():
            nk = normalize_key_token(k)
            single_rows[nk] = (k, v, "", nk in switch_norm_set)
        for k, v in preset.back_bindings.items():
            nk = normalize_key_token(k)
            if nk in single_rows:
                raw_k, front_v, _, is_sw = single_rows[nk]
                single_rows[nk] = (raw_k, front_v, v, is_sw)
            else:
                single_rows[nk] = (k, "", v, nk in switch_norm_set)
        for k in preset.switch_keys:
            nk = normalize_key_token(k)
            if nk and nk not in single_rows:
                single_rows[nk] = (k, "", "", True)

        # 同時押しコンボを表・裏統合
        combo_rows: dict[str, tuple[str, str, str, bool]] = {}
        for k, v in preset.combos.items():
            ck = k.strip().upper()
            combo_rows[ck] = (k, v, "", False)
        for k, v in preset.back_combos.items():
            ck = k.strip().upper()
            if ck in combo_rows:
                raw_k, front_v, _, _ = combo_rows[ck]
                combo_rows[ck] = (raw_k, front_v, v, False)
            else:
                combo_rows[ck] = (k, "", v, False)

        all_rows = list(single_rows.values()) + list(combo_rows.values())
        self._table.setRowCount(len(all_rows))
        for r, (key_expr, front_kw, back_kw, is_switch) in enumerate(all_rows):
            self._table.setItem(r, 0, QTableWidgetItem(key_expr))
            self._table.setItem(r, 1, QTableWidgetItem(front_kw))
            self._table.setItem(r, 2, QTableWidgetItem(back_kw))
            self._table.setItem(r, 3, self._create_switch_checkbox_item(checked=is_switch))

    def _collect_form_to_preset(self, preset_id: str) -> ActionPreset:
        existing = self._manager.get(preset_id)
        description = existing.description if existing else ""
        name = self._name_edit.text().strip() or preset_id
        mode = (
            BACK_PALETTE_MODE_TOGGLE
            if self._radio_toggle.isChecked()
            else BACK_PALETTE_MODE_HOLD
        )

        bindings: dict[str, str] = {}
        back_bindings: dict[str, str] = {}
        combos: dict[str, str] = {}
        back_combos: dict[str, str] = {}
        switch_keys: list[str] = []
        seen_switch_norm: set[str] = set()

        for r in range(self._table.rowCount()):
            key_item = self._table.item(r, 0)
            front_item = self._table.item(r, 1)
            back_item = self._table.item(r, 2)
            sw_item = self._table.item(r, 3)

            key_expr = key_item.text().strip() if key_item else ""
            front_kw = front_item.text().strip() if front_item else ""
            back_kw = back_item.text().strip() if back_item else ""
            is_switch = bool(sw_item and sw_item.checkState() == Qt.CheckState.Checked)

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
                if is_switch:
                    norm = normalize_key_token(key_expr)
                    if norm and norm not in seen_switch_norm:
                        switch_keys.append(key_expr)
                        seen_switch_norm.add(norm)

        return ActionPreset(
            preset_id=preset_id,
            name=name,
            description=description,
            bindings=bindings,
            back_bindings=back_bindings,
            combos=combos,
            back_combos=back_combos,
            switch_keys=switch_keys,
            back_palette_mode=mode,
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
            bindings={"LMB": "通常攻撃", "R": "裏パレット切替"},
            back_bindings={"LMB": "PA3（裏）"},
            switch_keys=["R"],
            back_palette_mode=BACK_PALETTE_MODE_HOLD,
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
        copied = ActionPreset(
            preset_id=new_id,
            name=name.strip(),
            description=current.description,
            bindings=dict(current.bindings),
            back_bindings=dict(current.back_bindings),
            combos=dict(current.combos),
            back_combos=dict(current.back_combos),
            switch_keys=list(current.switch_keys),
            back_palette_mode=current.back_palette_mode,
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
        row = self._table.rowCount()
        self._table.insertRow(row)
        self._table.setItem(row, 0, QTableWidgetItem(""))
        self._table.setItem(row, 1, QTableWidgetItem(""))
        self._table.setItem(row, 2, QTableWidgetItem(""))
        self._table.setItem(row, 3, self._create_switch_checkbox_item(checked=False))
        self._table.setCurrentCell(row, 0)
        self._table.editItem(self._table.item(row, 0))

    def _on_remove_row(self) -> None:
        rows = sorted({idx.row() for idx in self._table.selectedIndexes()}, reverse=True)
        for r in rows:
            self._table.removeRow(r)

    def _find_duplicate_keys(self) -> list[str]:
        """テーブル内で正規化後に重複しているキー表記を検出して返す。"""
        seen: dict[str, str] = {}
        duplicates: list[str] = []
        for r in range(self._table.rowCount()):
            key_item = self._table.item(r, 0)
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
            if norm_key in seen and key_expr not in duplicates:
                duplicates.append(f"{seen[norm_key]} / {key_expr}")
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
