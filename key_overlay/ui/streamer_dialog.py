"""配信者モード（特定アプリケーションがアクティブ中のみログ記録）を設定するダイアログ。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from ..win32_window import extract_exe_basename


class StreamerModeDialog(QDialog):
    """配信者モード（対象 .exe アクティブ中のみ入力ログ表示）の専用設定画面。"""

    def __init__(
        self,
        *,
        enabled: bool,
        target_exe: str,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.streamer_mode_enabled: bool = enabled
        self.streamer_target_exe: str = target_exe

        self.setWindowTitle("アプリ限定表示設定（指定アプリ操作中のみ記録）")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.resize(580, 390)

        self._build_ui()
        self._chk_enabled.setChecked(enabled)
        self._path_edit.setText(target_exe)
        self._update_status_view()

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

        title_lbl = QLabel("アプリ限定表示とは？（他アプリ操作時の非表示・プライバシー保護）")
        title_lbl.setStyleSheet("font-weight: bold; color: #0369A1; font-size: 13px; border: none;")
        info_layout.addWidget(title_lbl)

        desc_lbl = QLabel(
            "• 指定したアプリケーション（.exe）のウィンドウが最前面（アクティブ）になっている間だけ、\n"
            "  キー・マウス入力をオーバーレイへ表示・記録します。\n"
            "• Alt+Tab でブラウザ・Discord・ログイン画面などへ切り替えた際は自動的に記録を一時停止するため、\n"
            "  パスワードや個人チャットの内容が画面共有・録画・配信等に映り込むのを防げます。\n"
            "• Windows 標準機能で「いま最前面にあるウィンドウの実行ファイルパス」を確認しているだけであり、\n"
            "  ゲーム本体の解析・改変や連動は一切行いません。"
        )
        desc_lbl.setWordWrap(True)
        desc_lbl.setStyleSheet("color: #1E293B; font-size: 11.5px; border: none;")
        info_layout.addWidget(desc_lbl)
        root.addWidget(info_box)

        # 有効化チェックボックス
        self._chk_enabled = QCheckBox(
            "アプリ限定表示を有効にする（指定した .exe がアクティブな間だけログを表示）"
        )
        self._chk_enabled.setStyleSheet("font-weight: bold; font-size: 12.5px;")
        self._chk_enabled.toggled.connect(self._update_status_view)
        root.addWidget(self._chk_enabled)

        # 対象 EXE パス入力＋参照ボタン
        path_title = QLabel("ログを記録する対象アプリの実行ファイル（.exe フルパス）:")
        root.addWidget(path_title)

        path_row = QHBoxLayout()
        self._path_edit = QLineEdit()
        self._path_edit.setPlaceholderText(
            r"例: C:\Program Files (x86)\SEGA\PHANTASYSTARONLINE2\pso2_bin\pso2.exe"
        )
        self._path_edit.textChanged.connect(self._update_status_view)
        path_row.addWidget(self._path_edit, 1)

        btn_browse = QPushButton("参照...")
        btn_browse.clicked.connect(self._on_browse_exe)
        path_row.addWidget(btn_browse)

        btn_clear = QPushButton("クリア")
        btn_clear.clicked.connect(self._path_edit.clear)
        path_row.addWidget(btn_clear)
        root.addLayout(path_row)

        # ステータス表示ラベル
        self._status_label = QLabel("")
        self._status_label.setWordWrap(True)
        self._status_label.setStyleSheet("font-size: 11.5px; padding: 4px 2px;")
        root.addWidget(self._status_label)

        hint_lbl = QLabel(
            "※ アプリ限定表示が ON のあいだ、対象アプリ以外を操作しているときはオーバーレイに「待機中」と表示されます。\n"
            "※ ロック中でも右上の「アプリ限定」ボタンからいつでもこの画面を開いて切り替えられます。"
        )
        hint_lbl.setWordWrap(True)
        hint_lbl.setStyleSheet("color: #64748B; font-size: 11px;")
        root.addWidget(hint_lbl)

        root.addStretch(1)

        # 下部ボタン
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

    def _on_browse_exe(self) -> None:
        current = self._path_edit.text().strip().strip('"')
        start_dir = ""
        if current:
            p = Path(current)
            if p.parent.exists():
                start_dir = str(p.parent)
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "ログ記録を許可する実行ファイル（.exe）を選択",
            start_dir,
            "実行ファイル (*.exe);;すべてのファイル (*.*)",
        )
        if selected:
            self._path_edit.setText(str(Path(selected)))
            if not self._chk_enabled.isChecked():
                self._chk_enabled.setChecked(True)

    def _update_status_view(self) -> None:
        enabled = self._chk_enabled.isChecked()
        raw_path = self._path_edit.text().strip().strip('"')
        basename = extract_exe_basename(raw_path)

        if not enabled:
            self._status_label.setStyleSheet("color: #475569; font-size: 11.5px; padding: 4px 2px;")
            self._status_label.setText(
                "状態: OFF（すべてのウィンドウ操作で通常どおりキーログを表示します）"
            )
            return

        if not raw_path:
            self._status_label.setStyleSheet("color: #B45309; font-size: 11.5px; padding: 4px 2px;")
            self._status_label.setText(
                "状態: 対象 .exe が未指定です。「参照...」ボタンから対象アプリの .exe を選択してください。"
            )
            return

        exists = Path(raw_path).is_file()
        if exists:
            self._status_label.setStyleSheet("color: #047857; font-size: 11.5px; padding: 4px 2px;")
            self._status_label.setText(
                f"状態: ON（対象: {basename} — ファイル確認済み。このアプリがアクティブ中のみ記録します）"
            )
        else:
            self._status_label.setStyleSheet("color: #B45309; font-size: 11.5px; padding: 4px 2px;")
            self._status_label.setText(
                f"状態: ON（対象: {basename or raw_path} — ※指定パスにファイルが見つかりません。パスを確認してください）"
            )

    def _on_save(self) -> None:
        enabled = self._chk_enabled.isChecked()
        target_path = self._path_edit.text().strip().strip('"')

        if enabled and not target_path:
            QMessageBox.warning(
                self,
                "対象ファイル未指定",
                "アプリ限定表示を有効にするには、対象アプリケーションの .exe パスを指定してください。",
            )
            return

        self.streamer_mode_enabled = enabled
        self.streamer_target_exe = target_path
        self.accept()
