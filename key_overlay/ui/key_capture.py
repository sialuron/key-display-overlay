"""プリセット編集画面でキー・マウスボタン・同時押しを実入力で登録するためのダイアログ。"""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from ..key_capture_logic import (
    HOLD_CONFIRM_SECONDS,
    KeyCaptureState,
    format_captured_tokens,
)


def qt_key_to_token(qt_key: int, native_vk: int = 0) -> str:
    """Qt のキーコード / Win32 仮想キーコードからプリセット表記用トークンを返す。"""
    # Windows の左右修飾キー等を正確に判別するため、まず native_vk を優先確認
    vk_map: dict[int, str] = {
        0xA0: "Shift",
        0xA1: "RShift",
        0xA2: "Ctrl",
        0xA3: "RCtrl",
        0xA4: "Alt",
        0xA5: "RAlt",
        0x5B: "Win",
        0x5C: "RWin",
        0x13: "Pause",
        0x1C: "変換",
        0x1D: "無変換",
        0x2C: "PrtSc",
        0x6A: "Num*",
        0x6B: "Num+",
        0x6D: "Num-",
        0x6E: "Num.",
        0x6F: "Num/",
    }
    if native_vk in vk_map:
        return vk_map[native_vk]

    key = Qt.Key(qt_key)
    special_map: dict[Qt.Key, str] = {
        Qt.Key.Key_Shift: "Shift",
        Qt.Key.Key_Control: "Ctrl",
        Qt.Key.Key_Alt: "Alt",
        Qt.Key.Key_Meta: "Win",
        Qt.Key.Key_Space: "Space",
        Qt.Key.Key_Tab: "Tab",
        Qt.Key.Key_Return: "Enter",
        Qt.Key.Key_Enter: "Enter",
        Qt.Key.Key_Escape: "Esc",
        Qt.Key.Key_Backspace: "BS",
        Qt.Key.Key_Delete: "Del",
        Qt.Key.Key_Insert: "Ins",
        Qt.Key.Key_Home: "Home",
        Qt.Key.Key_End: "End",
        Qt.Key.Key_PageUp: "PgUp",
        Qt.Key.Key_PageDown: "PgDn",
        Qt.Key.Key_CapsLock: "Caps",
        Qt.Key.Key_Up: "↑",
        Qt.Key.Key_Down: "↓",
        Qt.Key.Key_Left: "←",
        Qt.Key.Key_Right: "→",
    }
    if key in special_map:
        return special_map[key]

    # 英字 A-Z
    if Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
        return chr(ord("A") + int(key) - int(Qt.Key.Key_A))

    # 数字 0-9（テンキーは native_vk で Num0-Num9 を区別）
    if 0x60 <= native_vk <= 0x69:
        return f"Num{native_vk - 0x60}"
    if Qt.Key.Key_0 <= key <= Qt.Key.Key_9:
        return chr(ord("0") + int(key) - int(Qt.Key.Key_0))

    # ファンクションキー F1-F24
    if Qt.Key.Key_F1 <= key <= Qt.Key.Key_F24:
        return f"F{int(key) - int(Qt.Key.Key_F1) + 1}"

    return ""


def qt_mouse_button_to_token(button: Qt.MouseButton) -> str:
    """Qt のマウスボタンをプリセット表記用トークンへ変換する。"""
    mapping: dict[Qt.MouseButton, str] = {
        Qt.MouseButton.LeftButton: "LMB",
        Qt.MouseButton.RightButton: "RMB",
        Qt.MouseButton.MiddleButton: "MMB",
        Qt.MouseButton.BackButton: "MB4",
        Qt.MouseButton.XButton1: "MB4",
        Qt.MouseButton.ForwardButton: "MB5",
        Qt.MouseButton.XButton2: "MB5",
    }
    return mapping.get(button, "")


class _CapturePad(QFrame):
    """マウスクリック・サイドボタン・ホイール入力を受け付ける専用パッド領域。"""

    def __init__(self, dialog: "KeyCaptureDialog") -> None:
        super().__init__(dialog)
        self._dialog = dialog
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMinimumHeight(120)
        self.setStyleSheet(
            "QFrame {"
            "  background-color: #0F172A;"
            "  border: 2px dashed #38BDF8;"
            "  border-radius: 10px;"
            "}"
        )

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(6)

        self.preview_label = QLabel("登録したいキー / マウスボタンを押してください")
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_label.setStyleSheet(
            "color: #F8FAFC; font-size: 16px; font-weight: bold; border: none; background: transparent;"
        )
        layout.addWidget(self.preview_label)

        self.sub_label = QLabel(
            "同時押し（例: Shift + 左クリック）は、そのまま少し長押し（約0.6秒）または離すと自動で確定します"
        )
        self.sub_label.setWordWrap(True)
        self.sub_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.sub_label.setStyleSheet(
            "color: #94A3B8; font-size: 11px; border: none; background: transparent;"
        )
        layout.addWidget(self.sub_label)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        token = qt_mouse_button_to_token(event.button())
        if token:
            self._dialog.handle_token_press(token)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        token = qt_mouse_button_to_token(event.button())
        if token:
            self._dialog.handle_token_release(token)
        event.accept()

    def wheelEvent(self, event) -> None:  # noqa: N802
        delta_y = event.angleDelta().y()
        if delta_y > 0:
            self._dialog.handle_wheel("Wheel↑")
        elif delta_y < 0:
            self._dialog.handle_wheel("Wheel↓")
        event.accept()


class KeyCaptureDialog(QDialog):
    """キー単押し・同時押し・長押し・マウス入力でキー表記を設定するダイアログ。"""

    def __init__(self, initial_value: str = "", parent=None) -> None:
        super().__init__(parent)
        self.captured_key: str = initial_value.strip()
        self._state = KeyCaptureState()

        self.setWindowTitle("キー / 同時押しを入力")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.resize(470, 250)

        root = QVBoxLayout(self)
        root.setSpacing(10)

        self._pad = _CapturePad(self)
        root.addWidget(self._pad, 1)

        # 手入力フォールバック行（特殊な表記を手動編集したい場合用）
        manual_row = QHBoxLayout()
        manual_row.addWidget(QLabel("手入力:"))
        self._manual_edit = QLineEdit(self.captured_key)
        self._manual_edit.setPlaceholderText("例: LMB / Shift+LMB / R / 1")
        self._manual_edit.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        manual_row.addWidget(self._manual_edit, 1)

        btn_apply_manual = QPushButton("手入力を適用")
        btn_apply_manual.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_apply_manual.clicked.connect(self._on_apply_manual)
        manual_row.addWidget(btn_apply_manual)
        root.addLayout(manual_row)

        # 下部操作ボタン
        bottom = QHBoxLayout()
        btn_reset = QPushButton("やり直す")
        btn_reset.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_reset.clicked.connect(self._on_reset)
        bottom.addWidget(btn_reset)
        bottom.addStretch(1)

        btn_cancel = QPushButton("キャンセル")
        btn_cancel.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_cancel.clicked.connect(self.reject)
        bottom.addWidget(btn_cancel)
        root.addLayout(bottom)

        # 長押し自動確定用タイマー (50ms 間隔)
        self._hold_timer = QTimer(self)
        self._hold_timer.setInterval(50)
        self._hold_timer.timeout.connect(self._on_hold_tick)
        self._hold_timer.start()

        # ダイアログ自体がキーボード入力を受け取るようにフォーカスを設定
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFocus()

    def _finish_with(self, value: str) -> None:
        self._hold_timer.stop()
        self.captured_key = value
        self.accept()

    def handle_token_press(self, token: str) -> None:
        self._state.press(token, time.monotonic())
        preview = self._state.preview_text()
        if preview:
            self._pad.preview_label.setText(preview)
            self._pad.preview_label.setStyleSheet(
                "color: #38BDF8; font-size: 20px; font-weight: bold; border: none; background: transparent;"
            )
            self._pad.sub_label.setText("このまま少し長押しするか、キーを離すと設定されます...")

    def handle_token_release(self, token: str) -> None:
        confirmed = self._state.release(token, time.monotonic())
        if confirmed:
            self._finish_with(confirmed)

    def handle_wheel(self, token: str) -> None:
        confirmed = self._state.wheel(token)
        if confirmed:
            self._finish_with(confirmed)

    def _on_hold_tick(self) -> None:
        confirmed = self._state.check_hold_confirm(time.monotonic())
        if confirmed:
            self._finish_with(confirmed)

    def _on_reset(self) -> None:
        self._state.reset()
        self._pad.preview_label.setText("登録したいキー / マウスボタンを押してください")
        self._pad.preview_label.setStyleSheet(
            "color: #F8FAFC; font-size: 16px; font-weight: bold; border: none; background: transparent;"
        )
        self._pad.sub_label.setText(
            "同時押し（例: Shift + 左クリック）は、そのまま少し長押し（約0.6秒）または離すと自動で確定します"
        )
        self.setFocus()

    def _on_apply_manual(self) -> None:
        val = self._manual_edit.text().strip()
        if val:
            self._finish_with(val)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if self._manual_edit.hasFocus():
            super().keyPressEvent(event)
            return
        if event.isAutoRepeat():
            event.accept()
            return
        token = qt_key_to_token(event.key(), int(event.nativeVirtualKey()))
        if token:
            self.handle_token_press(token)
        event.accept()

    def keyReleaseEvent(self, event) -> None:  # noqa: N802
        if self._manual_edit.hasFocus():
            super().keyReleaseEvent(event)
            return
        if event.isAutoRepeat():
            event.accept()
            return
        token = qt_key_to_token(event.key(), int(event.nativeVirtualKey()))
        if token:
            self.handle_token_release(token)
        event.accept()
