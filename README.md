# PSO2:NGS 格ゲー風キーディスプレイ（透過オーバーレイ）

ゲームプロセスに一切介入せず（DLL インジェクション・低レベルフック不使用）、Windows 上に独立した **最前面・背景透過・クリック透過** ウィンドウを重ねてキーボード＆マウス入力を格ゲー風の履歴表示で可視化する Python アプリです。

## 主な特徴

- **プロセス非介入・読み取り専用設計**
  - 描画: `PySide6` + Win32 拡張スタイル（`WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_NOACTIVATE`）による独立ウィンドウ重ね合わせ
  - 入力取得: Windows 標準 **Raw Input API**（`RegisterRawInputDevices` + `RIDEV_INPUTSINK`）を `ctypes` で直接利用（グローバルフック `SetWindowsHookEx` 不使用）
- **格ゲー風キーディスプレイ（コマンド履歴）**
  - 60fps 基準のホールド継続フレーム数表示（例: `12f`）
  - `WASD` の 8 方向矢印変換（`↑ ↗ → ↘ ↓ ↙ ← ↖`、斜め入力の自動マージ＆SOCD ニュートラル対応。通常のキー表示にも切替可能）
  - 同時押しマージ（既定 `40ms` 以内の複数入力を 1 行に統合）
  - マウス対応: `LMB` / `RMB` / `MMB` / サイドボタン `MB4`・`MB5` / `Wheel↑`・`Wheel↓`
  - 上部に現在押下中（`NOW`）インジケーターバー表示
- **システムトレイ常駐＆配置調整モード**
  - プレイ中はクリック透過ロック ON（誤クリック防止）
  - タスクトレイアイコンをクリックすると「配置調整モード」に切り替わり、ドラッグ移動・右下リサイズが可能（右クリックで即ロック＆座標自動保存）
- **将来の拡張を考慮した設計**
  - 入力ソースを `InputProvider` 抽象クラスで分離し、`InputManager` で複数デバイスを同時統合可能（ゲームパッド用 `XInputGamepadProviderStub` を同梱）
  - `--log-jsonl` でタイムスタンプ付き入力ログを保存でき、将来的に戦闘録画解析ツールと時刻同期可能

---

## Windows EXE 版の使い方（Python 不要・試作版 `v0.0.1`）

単体実行ファイル **`NGSKeyDisplayOverlay_v0.0.1.exe`** として利用できます。

- **黒いコンソール窓なし**で起動
- **管理者権限（UAC）を自動で要求**（PSO2:NGS フォーカス中の Raw Input 受信にそのまま対応）
- 設定ファイル（`overlay_config.json`）と `presets/` は **`.exe` と同じフォルダ**に自動保存

### 起動方法（配布を受け取った方向け）

1. ZIP を解凍し、**`NGSKeyDisplayOverlay_v0.0.1.exe`** を任意のフォルダに置きます。
2. PSO2:NGS の画面設定を **「仮想フルスクリーン」**（またはウィンドウ）にします。
3. **`NGSKeyDisplayOverlay_v0.0.1.exe`** をダブルクリックして起動します。
   - **「Windows によって PC が保護されました」と表示された場合**: 試作・未署名アプリのため初回のみ表示されます。「**詳細情報**」→「**実行**」を押すか、`.exe` を右クリック → **プロパティ** → 下部の「**許可する**」にチェックを入れて OK を押してください。
   - 管理者権限（UAC）の確認画面が表示されたら「**はい**」を選択してください。

### 入手方法 A: GitHub Actions から自動ビルド済み EXE をダウンロード

1. GitHub リポジトリの **「Actions」** タブ → **「Build Windows EXE」** の最新実行を開く
2. 下部の **Artifacts** から **`NGSKeyDisplayOverlay_v0.0.1-win64`** をダウンロードして解凍

### 入手方法 B: 手元の Windows PC で自分で EXE をビルドする

リポジトリ内の **`build_exe.bat`** をダブルクリック（または PowerShell で `.\build_exe.bat`）するだけで、テスト実行から `dist\NGSKeyDisplayOverlay_v0.0.1.exe` の生成まで自動完了します。

---

## Python から直接実行する場合（開発・カスタマイズ向け）

### 1. PSO2:NGS 側の設定（必須）

ゲーム内のグラフィック設定で画面モードを **「仮想フルスクリーン」** または **「ウィンドウ」** にしてください（排他的フルスクリーンでは別ウィンドウが背面に隠れます）。

### 2. 依存パッケージのインストール

Python 3.11 以上（Windows 64bit 推奨）で以下を実行します。

```powershell
pip install -r requirements.txt
```

※ Windows Raw Input API は Python 標準ライブラリ（`ctypes`）のみで実装しているため、追加のフック系パッケージは不要です。

### 3. 起動方法

```powershell
# 通常起動（Raw Input API：ホイール含め全対応。管理者権限ゲーム中は管理者実行が必要）
python run_key_overlay.py

# 通常権限のまま試す代替バックエンド（GetAsyncKeyState 120Hz ポーリング）
python run_key_overlay.py --backend poll

# 最初の位置決めをしやすい「配置調整モード」で起動
python run_key_overlay.py --edit

# デモ操作を再生しながら見た目・位置を確認（※勝手にデモ入力が流れます）
python run_key_overlay.py --demo --edit

# 入力ログを JSONL にも保存する場合（将来の解析連携用）
python run_key_overlay.py --log-jsonl logs/input_session.jsonl
```

### ゲーム画面フォーカス中にキーが反応しない場合

PSO2:NGS はアンチチート保護のため**管理者権限**で動作しており、Windows のセキュリティ仕様（UIPI）により、通常権限のウィンドウには `WM_INPUT`（Raw Input）メッセージが届きません。以下のいずれかをお試しください。

1. **通常権限のまま試す（推奨テスト①）**: `python run_key_overlay.py --backend poll`（`GetAsyncKeyState` 読み取り専用ポーリング。マウスホイール以外は取得可能）
2. **Raw Input をそのまま使う（推奨テスト②）**: PowerShell を **「管理者として実行」** で開いて `python run_key_overlay.py` を起動（マウスホイール含め全対応）

### 4. 操作方法（オーバーレイ右上ボタン / タスクトレイ）

オーバーレイの右上に**常時クリック可能なロック切替ボタン**（`🔒 ロック` / `🔒 完了`）が表示されます（履歴エリア全体はロック中もゲームへクリックが貫通します）。

- **右上ボタンを左クリック**: 「ロック（クリック透過）」⇔「配置調整モード（ドラッグ移動・右下リサイズ）」を即切替
- **右上ボタンを右クリック**: 設定メニューを表示（タスクトレイを開かなくても全設定変更・終了が可能）
- **配置調整モード中の操作（ロックすると自動非表示）**:
  - **右下角ドラッグでリサイズ**: 縦幅に合わせてログの最大表示・保持行数が自動で増減します
  - **`A-` / `A+` ボタン**: フォントサイズ（`9pt`〜`28pt`）をリアルタイム調整（行の高さ・カラム幅・最大行数も自動連動）
  - **`プリセット [選択 ▾]` / `編集` ボタン**: 画面上から直接プリセットを切り替え、または GUI 編集ダイアログを開けます
  - **`終了` ボタン**: 現在の位置・設定を保存してアプリを終了します
- **プリセット機能**:
  - 特定キー・同時押しに対応するアクションキーワード（例: `LMB` → `通常攻撃`、`RMB` → `武器アクション`、`Shift+LMB` → `ステップアタック`）を**ログの一番右側**に表示します
  - 右クリックメニュー →「プリセット」からも同様に切替・編集が可能です（JSON ファイルは `presets/*.json` に保存）

Windows タスクトレイ（右下）の **`K`** アイコンからも同様に切替・設定メニューを開けます。
- `WASD` を 8 方向矢印で表示 ON/OFF
- 移動のみの変化も履歴に記録 ON/OFF
- 新しい入力を上側 / 下側に表示
- 現在押下中バー・フレーム数表示 ON/OFF
- プリセットの切替 / 編集 / フォルダを開く / 再読み込み
- 背景パネルの透過度（完全透過 / うっすら暗背景 / 濃い暗背景）
- 履歴クリア / 終了

---

## プリセットのカスタマイズ（`presets/*.json`）

既定で `presets/pso2ngs_default.json` が同梱されており、起動時から有効です。
クラスや武器種ごとに別の JSON を追加（または GUI の「複製」）すると、解除時のバーまたは右クリックメニューから 1 クリックで切り替えられます。

**裏パレット対応**:
- 編集画面の各行にある **「裏切替」チェックボックス** を ON にしたキーが、裏パレット切替ボタンとして機能します。
- 切替方式は編集画面の **ラジオボタン** で **「長押し（押している間だけ裏パレット）」**（既定）と **「1回押し切替（押すたびに表⇔裏を切替）」** から選択できます。
- 裏パレット有効中は `NOW` バーに紫色の **`裏`** バッジが点灯し、「裏パレットキーワード」を設定したキーは紫枠で裏アクション名を表示します（裏欄が空のキーは表キーワードにフォールバック）。

```json
{
  "name": "PSO2:NGS 標準（キーボード＋マウス）",
  "back_palette_mode": "hold",
  "switch_keys": ["KEY_R"],
  "bindings": {
    "LMB": "通常攻撃",
    "RMB": "武器アクション",
    "MB4": "PA1",
    "Shift": "ステップ回避",
    "R": "裏パレット切替"
  },
  "back_bindings": {
    "LMB": "PA3（裏）",
    "RMB": "PA4（裏）",
    "MB4": "PA5（裏）"
  },
  "combos": {
    "Shift+LMB": "ステップアタック"
  }
}
```

※ キー名は内部コード（`MOUSE_LMB`, `KEY_LSHIFT` 等）でも短縮名（`LMB`, `Shift`, `Space`, `E`, `Wheel↑` 等）でも記述できます。

---

## 詳細設定（`key_overlay/overlay_config.json`）

初回ロックまたは設定変更時に `key_overlay/overlay_config.json` が自動生成されます。
たとえばサイドボタンや特定キーを NGS のアクション名で表示したい場合は `key_aliases` を編集できます。

```json
{
  "key_aliases": {
    "MOUSE_MB4": "PA1",
    "MOUSE_MB5": "PA2",
    "KEY_LSHIFT": "回避"
  },
  "ignore_codes": [
    "KEY_LWIN"
  ]
}
```

---

## テスト実行

```powershell
python -m unittest discover -s key_overlay/tests -v
```

---

## アーキテクチャと将来の拡張（コントローラー対応など）

```text
.
├── run_key_overlay.py         # 起動エントリーポイント
├── requirements.txt           # 依存パッケージ（PySide6 のみ）
└── key_overlay/
    ├── providers/
    │   ├── base.py            # InputProvider 抽象クラス & InputManager（複数同時稼働）
    │   ├── win_raw_input.py   # Windows Raw Input API（キーボード＋マウス）
    │   ├── demo_provider.py   # デモ再生用プロバイダ
    │   └── gamepad_stub.py    # 将来の XInput ゲームパッド拡張スケルトン
    ├── history.py             # デバイス非依存の格ゲー風履歴エンジン
    ├── models.py              # 共通 InputEvent / HistoryEntry モデル
    ├── config.py              # JSON 設定管理
    ├── logger.py              # JSONL 入力ロガー
    ├── win32_window.py        # Win32 クリック透過・最前面制御
    ├── ui/overlay_window.py   # PySide6 透過オーバーレイ描画＆トレイ制御
    └── tests/                 # ユニットテスト
```

将来コントローラーを追加する際は、`key_overlay/providers/gamepad_stub.py` を参考に `InputProvider` サブクラス（例: `xinput1_4.dll` の `XInputGetState` ポーリング）を実装し、`key_overlay/main.py` で `manager.register(...)` を 1 行追加するだけでキーボード・マウスと同時表示できます。

---

## アンチチート・利用規約に関する注意

- 本ツールは **ゲームプロセスへの非介入・読み取り専用** に徹していますが、運営公式のツールではないため規約上の問題がゼロであることを保証するものではありません。ご利用は自己責任でお願いします。
- PSO2:NGS が管理者権限で起動している環境では、Windows の仕様（UIPI）により通常権限のアプリから Raw Input を受け取れない場合があります。実機で入力が反応しない場合は、まずゲーム外（メモ帳等）で反応するか確認したうえで挙動をご確認ください。
