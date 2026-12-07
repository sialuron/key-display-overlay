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
set DIST_APP_DIR=dist\NGSKeyDisplayOverlay_v%APP_VER%

copy /Y "THIRD_PARTY_NOTICES.md" "%DIST_APP_DIR%\" >nul
copy /Y "README.md" "%DIST_APP_DIR%\" >nul
copy /Y "使い方説明書.md" "%DIST_APP_DIR%\" >nul
copy /Y "使い方説明書.pdf" "%DIST_APP_DIR%\" >nul
if exist "LICENSE" copy /Y "LICENSE" "%DIST_APP_DIR%\" >nul
xcopy /E /I /Y "licenses" "%DIST_APP_DIR%\licenses" >nul
xcopy /E /I /Y "presets" "%DIST_APP_DIR%\presets" >nul

echo.
echo ==================================================
echo  ビルド完了!
echo  出力先: %DIST_APP_DIR%\NGSKeyDisplayOverlay_v%APP_VER%.exe
echo ==================================================
pause
