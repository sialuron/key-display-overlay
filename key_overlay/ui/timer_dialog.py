"""大画面モードの待機タイマー用ボタン（スタート／ストップ）割り当て設定ダイアログ。"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from ..presets import normalize_combo_key
from .key_capture import KeyCaptureDialog


class TimerSettingsDialog(QDialog):
    """待機タイマーのスタート／0から再開・ストップ操作に割り当てるボタンを設定するダイアログ。"""

    def __init__(
        self,
        *,
        start_key: str,
        stop_key: str,
        on_capture_dialog_changed: Callable[[KeyCaptureDialog | None], None] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.start_key: str = start_key.strip()
        self.stop_key: str = stop_key.strip()
        self._on_capture_dialog_changed = on_capture_dialog_changed

        self.setWindowTitle("待機タイマー ボタン設定")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.resize(520, 310)

        self._build_ui()
        self._start_edit.setText(self.start_key)
        self._stop_edit.setText(self.stop_key)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setSpacing(10)

        # 機能説明パネル
        info_box = QFrame()
        info_box.setStyleSheet(
            "QFrame {"
            "  background-color: #F0F9FF;"
            "  border: 1px solid #BAE6FD;"
            "  border-left: 4px solid #0284C7;"
            "  border-radius: 6px;"
            "  padding: 8px;"
            "}"
        )
        info_layout = QVBoxLayout(info_box)
        info_layout.setContentsMargins(8, 6, 8, 6)
        info_layout.setSpacing(4)

        title_lbl = QLabel("タイマー操作ボタン（ショートカット）設定")
        title_lbl.setStyleSheet("font-weight: bold; color: #0369A1; font-size: 13px; border: none;")
        info_layout.addWidget(title_lbl)

        desc_lbl = QLabel(
            "• スタート（0から再開）とストップに、キーボード・マウス・ゲームパッドのボタンや\n"
            "  同時押し（例: F9 / Ctrl+F1 / MB5 / LB+Menu）を割り当てられます。\n"
            "• ロック中（ゲームプレイ中）でも割り当てたボタンを押すだけでタイマーを操作できます。\n"
            "• 空欄にするとショートカット無効となり、画面上のボタンクリックのみで操作します。"
        )
        desc_lbl.setWordWrap(True)
        desc_lbl.setStyleSheet("color: #1E293B; font-size: 11.5px; border: none;")
        info_layout.addWidget(desc_lbl)
        root.addWidget(info_box)

        # 1. スタート / 0から再開ボタン設定行
        root.addWidget(QLabel("▶ スタート / 0から再開ボタン:"))
        start_row = QHBoxLayout()
        self._start_edit = QLineEdit()
        self._start_edit.setPlaceholderText("未設定（例: F9 / Ctrl+F1 / MB5 / LB+Menu）")
        start_row.addWidget(self._start_edit, 1)

        btn_cap_start = QPushButton("⌨ ボタンを入力")
        btn_cap_start.clicked.connect(lambda: self._capture_into(self._start_edit, "スタート / 0から再開"))
        start_row.addWidget(btn_cap_start)

        btn_clr_start = QPushButton("クリア")
        btn_clr_start.clicked.connect(self._start_edit.clear)
        start_row.addWidget(btn_clr_start)
        root.addLayout(start_row)

        # 2. ストップボタン設定行
        root.addWidget(QLabel("■ ストップボタン:"))
        stop_row = QHBoxLayout()
        self._stop_edit = QLineEdit()
        self._stop_edit.setPlaceholderText("未設定（例: F10 / Ctrl+F2 / MB4 / LB+View）")
        stop_row.addWidget(self._stop_edit, 1)

        btn_cap_stop = QPushButton("⌨ ボタンを入力")
        btn_cap_stop.clicked.connect(lambda: self._capture_into(self._stop_edit, "ストップ"))
        stop_row.addWidget(btn_cap_stop)

        btn_clr_stop = QPushButton("クリア")
        btn_clr_stop.clicked.connect(self._stop_edit.clear)
        stop_row.addWidget(btn_clr_stop)
        root.addLayout(stop_row)

        hint = QLabel(
            "※「⌨ ボタンを入力」を押したあと、登録したいキー・マウス・ゲームパッドボタンを押してください。"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #64748B; font-size: 11px;")
        root.addWidget(hint)

        root.addStretch(1)

        # 下部確定ボタン
        bottom = QHBoxLayout()
        bottom.addStretch(1)

        btn_save = QPushButton("保存して適用")
        btn_save.setDefault(True)
        btn_save.clicked.connect(self._on_save)
        bottom.addWidget(btn_save)

        btn_cancel = QPushButton("キャンセル")
        btn_cancel.clicked.connect(self.reject)
        bottom.addWidget(btn_cancel)
        root.addLayout(bottom)

    def _capture_into(self, target_edit: QLineEdit, action_label: str) -> None:
        dlg = KeyCaptureDialog(initial_value=target_edit.text().strip(), parent=self)
        dlg.setWindowTitle(f"タイマー「{action_label}」のボタンを入力")
        if self._on_capture_dialog_changed is not None:
            self._on_capture_dialog_changed(dlg)
        try:
            if dlg.exec() and dlg.captured_key:
                target_edit.setText(dlg.captured_key)
        finally:
            if self._on_capture_dialog_changed is not None:
                self._on_capture_dialog_changed(None)

    def _on_save(self) -> None:
        start_val = self._start_edit.text().strip()[:64]
        stop_val = self._stop_edit.text().strip()[:64]

        start_codes = normalize_combo_key(start_val)
        stop_codes = normalize_combo_key(stop_val)
        if start_codes and stop_codes and start_codes == stop_codes:
            QMessageBox.warning(
                self,
                "ボタンが重複しています",
                "スタートとストップに同じボタンは設定できません。\n"
                "別のボタンを割り当てるか、片方をクリアしてください。",
            )
            return

        self.start_key = start_val
        self.stop_key = stop_val
        self.accept()
