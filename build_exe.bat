@echo off
chcp 65001 >nul
setlocal

echo ==================================================
echo  NGSKeyDisplayOverlay.exe ビルドを開始します
echo ==================================================

python -m pip install --upgrade pip
python -m pip install -r requirements-build.txt
if errorlevel 1 (
    echo [ERROR] 依存パッケージのインストールに失敗しました。
    pause
    exit /b 1
)

python -m unittest discover -s key_overlay/tests -v
if errorlevel 1 (
    echo [ERROR] ユニットテストが失敗したためビルドを中止しました。
    pause
    exit /b 1
)

python -m PyInstaller --clean --noconfirm key_display_overlay.spec
if errorlevel 1 (
    echo [ERROR] EXE ビルドに失敗しました。
    pause
    exit /b 1
)

for /f "delims=" %%v in ('python -c "import key_overlay; print(key_overlay.__version__)"') do set APP_VER=%%v

echo.
echo ==================================================
echo  ビルド完了!
echo  出力先: dist\NGSKeyDisplayOverlay_v%APP_VER%.exe
echo ==================================================
pause
