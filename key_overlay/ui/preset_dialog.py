"""プリセット（キー → アクションキーワード）を GUI から作成・編集するダイアログ。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..presets import ActionPreset, PresetManager, sanitize_preset_id


class PresetEditorDialog(QDialog):
    """特定キー／同時押しに対する表示キーワードを編集・保存するダイアログ。"""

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

        self.setWindowTitle("プリセット編集（キー → アクションキーワード）")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.resize(540, 480)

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

        # ヒント
        hint = QLabel(
            "キー表記例: LMB / RMB / MMB / MB4 / MB5 / Wheel↑ / Wheel↓ / "
            "Shift / Ctrl / Space / E / F / 同時押し: Shift+LMB"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #64748B; font-size: 11px;")
        root.addWidget(hint)

        # キー → キーワード テーブル
        self._table = QTableWidget(0, 2)
        self._table.setHorizontalHeaderLabels(["キー / 同時押し", "右側に表示するキーワード"])
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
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

        rows: list[tuple[str, str]] = list(preset.bindings.items()) + list(preset.combos.items())
        self._table.setRowCount(len(rows))
        for r, (key_expr, keyword) in enumerate(rows):
            self._table.setItem(r, 0, QTableWidgetItem(key_expr))
            self._table.setItem(r, 1, QTableWidgetItem(keyword))

    def _collect_form_to_preset(self, preset_id: str) -> ActionPreset:
        existing = self._manager.get(preset_id)
        description = existing.description if existing else ""
        name = self._name_edit.text().strip() or preset_id

        bindings: dict[str, str] = {}
        combos: dict[str, str] = {}
        for r in range(self._table.rowCount()):
            key_item = self._table.item(r, 0)
            kw_item = self._table.item(r, 1)
            key_expr = key_item.text().strip() if key_item else ""
            keyword = kw_item.text().strip() if kw_item else ""
            if not key_expr or not keyword:
                continue
            if "+" in key_expr:
                combos[key_expr] = keyword
            else:
                bindings[key_expr] = keyword

        return ActionPreset(
            preset_id=preset_id,
            name=name,
            description=description,
            bindings=bindings,
            combos=combos,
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
        preset = ActionPreset(preset_id=preset_id, name=name.strip(), bindings={"LMB": "通常攻撃"})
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
            combos=dict(current.combos),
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
        self._table.setCurrentCell(row, 0)
        self._table.editItem(self._table.item(row, 0))

    def _on_remove_row(self) -> None:
        rows = sorted({idx.row() for idx in self._table.selectedIndexes()}, reverse=True)
        for r in rows:
            self._table.removeRow(r)

    def _on_save_and_accept(self) -> None:
        if not self._current_preset_id:
            name = self._name_edit.text().strip() or "カスタムプリセット"
            self._current_preset_id = self._allocate_unique_id(name)
        preset = self._collect_form_to_preset(self._current_preset_id)
        self._manager.save_preset(preset)
        self.selected_preset_id = preset.preset_id
        self.accept()
