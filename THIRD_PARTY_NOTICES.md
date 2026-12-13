# サードパーティソフトウェア著作権表示・ライセンス通知 (Third-Party Notices)

本ドキュメントは、**NGS Key Display Overlay**（Windows 配布パッケージおよび関連ドキュメント）に同梱または利用されているサードパーティ製オープンソースソフトウェア・ランタイムの著作権表示およびライセンス条件を記載したものです。

本アプリケーション本体（ソースコード・実行ファイル・ドキュメント）は **All Rights Reserved / 二次配布禁止**（同梱の [`LICENSE`](./LICENSE)）の下で提供されており、同梱のサードパーティ製コンポーネントには以下の各ライセンス（全文は [`licenses/`](./licenses/) ディレクトリに収録）が適用されます。

---

## 非公式ツール・商標に関する免責表記 (Unofficial Tool & Trademark Notice)

* 本ソフトウェアは個人制作の非公式外部ツールであり、**株式会社セガ（SEGA Corporation）およびその関連会社とは一切関係ありません**（公認・監修・提携等を受けたものではありません）。
* 本ソフトウェアは Windows 標準 API を用いて入力デバイス操作を独立した透過ウィンドウ上に可視化する汎用ツールであり、ゲームプログラムの解析・改変・メモリ読み取りや、ゲーム内画像・フォント・音声・データ等の著作物の同梱は一切行っていません。
* 本ソフトウェアおよび説明書に記載されている会社名・製品名・サービス名（『PSO2 ニュージェネシス』『PHANTASY STAR ONLINE 2 NEW GENESIS』『ファンタシースターオンライン2』等）は、株式会社セガまたは各権利者の登録商標もしくは商標です。

---

## 1. Qt for Python (`PySide6` / `shiboken6`) および Qt 6 Framework

* **対象ファイル**: `_internal/PySide6/` および `_internal/shiboken6/` 配下の動的ライブラリ・プラグイン・翻訳ファイル（`Qt6Core.dll`, `Qt6Gui.dll`, `Qt6Widgets.dll`, `QtCore.pyd`, `QtGui.pyd`, `QtWidgets.pyd`, `pyside6.abi3.dll`, `shiboken6.abi3.dll`, `Shiboken.pyd`, `plugins/platforms/*.dll`, `plugins/styles/qmodernwindowsstyle.dll`, `plugins/imageformats/qico.dll`, `translations/*.qm`）
* **著作権表示**: `Copyright (C) The Qt Company Ltd. and other contributors.`
* **適用ライセンス**: **GNU Lesser General Public License Version 3 (`LGPL-3.0-only`)**
* **ライセンス全文**: [`licenses/LGPL-3.0.txt`](./licenses/LGPL-3.0.txt) および [`licenses/GPL-3.0.txt`](./licenses/GPL-3.0.txt)

### LGPLv3 に基づく利用およびライブラリ差し替えに関するご案内

1. 本ソフトウェアは、The Qt Company が提供する `PySide6` / `shiboken6` / `Qt 6`（`QtCore`, `QtGui`, `QtWidgets` モジュール）を一切改変せず、**GNU LGPL Version 3** の条件の下で動的リンク（独立した `.dll` / `.pyd` ファイル）により利用しています（GPL 専用モジュールは同梱していません）。
2. 利用者は LGPLv3 の定めに従い、`_internal/PySide6/` および `_internal/shiboken6/` 内の Qt / PySide6 / shiboken6 ライブラリを互換性のあるバージョンへ自由に置き換えて実行すること、ならびに当該変更のデバッグに必要な範囲でリバースエンジニアリングを行うことができます。
3. 本アプリケーション自体のソースコードおよびビルド定義ファイル（`key_display_overlay.spec`, `build_exe.bat`）は以下の公開リポジトリから入手できます：
   * https://github.com/sialuron/key-display-overlay
4. Qt 6 および Qt for Python（PySide6 / shiboken6）の公式ソースコードは以下から入手できます：
   * Qt 公式リリースソースアーカイブ: https://download.qt.io/official_releases/qt/
   * Qt for Python (PySide6 / shiboken6): https://download.qt.io/official_releases/QtForPython/ および https://code.qt.io/cgit/pyside/pyside-setup.git/

### Qt 6 内部に含まれるサードパーティ製コンポーネントの表記

`Qt6Core.dll` / `Qt6Gui.dll` / `Qt6Widgets.dll` のバイナリ内部には、Qt プロジェクトによって以下のパーミッシブ（MIT / BSD / FTL / zlib 等）ライセンスのコンポーネントが組み込まれています。完全な一覧と詳細は Qt 公式ドキュメント（https://doc.qt.io/qt-6/licenses-used-in-qt.html）をご参照ください。

* **The FreeType Project** (FreeType Project License):
  > Portions of this software are copyright © The FreeType Project (www.freetype.org). All rights reserved.
* **HarfBuzz** (Old MIT License):
  > Copyright © 2010-2024 Google, Inc., Behdad Esfahbod, Red Hat, Inc., Nokia Corporation and others.
* **PCRE2** (BSD-3-Clause License):
  > PCRE2 is a library of functions to support regular expressions whose syntax and semantics are as close as possible to those of the Perl 5 language.
  > Copyright (c) 1997-2024 University of Cambridge, Philip Hazel. All rights reserved.
* **double-conversion** (BSD-3-Clause License):
  > Copyright 2006-2011, the V8 project authors. All rights reserved.
* **libpng** (libpng License):
  > Copyright (c) 1995-2024 The PNG Reference Library Authors.
* **zlib** (zlib License):
  > Copyright (C) 1995-2024 Jean-loup Gailly and Mark Adler.
* **MD4C** (MIT License):
  > Copyright (c) 2016-2020 Martin Mitáš.
* **TinyCBOR** (MIT License):
  > Copyright (c) 2017 Intel Corporation.

---

## 2. Python 3.12 Runtime & Standard Library

* **対象ファイル**: `_internal/python312.dll`, `_internal/python3.dll`, `_internal/base_library.zip`, `_internal/*.pyd`
* **著作権表示**: `Copyright (c) 2001-2026 Python Software Foundation. All Rights Reserved.`（および CWI, CNRI, BeOpen.com の各著作権表示）
* **適用ライセンス**: **Python Software Foundation License Version 2 (`PSF-2.0`)**
* **ライセンス全文**: [`licenses/PSF-2.0.txt`](./licenses/PSF-2.0.txt)
* **公式サイト**: https://www.python.org/

---

## 3. OpenSSL 3.0 (`libcrypto`)

* **対象ファイル**: `_internal/libcrypto-3.dll`（Python 標準ライブラリ `_hashlib` の依存ランタイム）
* **著作権表示**:
  * `Copyright (c) 1998-2025 The OpenSSL Project Authors. All Rights Reserved.`
  * `Copyright (C) 1995-1998 Eric Young (eay@cryptsoft.com). All rights reserved.`
* **適用ライセンス**: **Apache License, Version 2.0 (`Apache-2.0`)**
* **ライセンス全文**: [`licenses/Apache-2.0.txt`](./licenses/Apache-2.0.txt)
* **公式サイト**: https://www.openssl.org/

---

## 4. libffi (`Foreign Function Interface Library`)

* **対象ファイル**: `_internal/libffi-8.dll`（Python 標準ライブラリ `_ctypes` の依存ランタイム）
* **適用ライセンス**: **MIT License**

```text
libffi - Copyright (c) 1996-2024  Anthony Green, Red Hat, Inc and others.
See source files for details.

Permission is hereby granted, free of charge, to any person obtaining
a copy of this software and associated documentation files (the
``Software''), to deal in the Software without restriction, including
without limitation the rights to use, copy, modify, merge, publish,
distribute, sublicense, and/or sell copies of the Software, and to
permit persons to whom the Software is furnished to do so, subject to
the following conditions:

The above copyright notice and this permission notice shall be
included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED ``AS IS'', WITHOUT WARRANTY OF ANY KIND,
EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.
IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY
CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT,
TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE
SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
```

---

## 5. Python 標準拡張モジュールに含まれるその他のライブラリ

### 5-1. bzip2 (`_internal/_bz2.pyd`)

```text
This program, "bzip2", the associated library "libbzip2", and all
documentation, are copyright (C) 1996-2019 Julian R Seward.  All
rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions
are met:

1. Redistributions of source code must retain the above copyright
   notice, this list of conditions and the following disclaimer.

2. The origin of this software must not be misrepresented; you must
   not claim that you wrote the original software.  If you use this
   software in a product, an acknowledgment in the product
   documentation would be appreciated but is not required.

3. Altered source versions must be plainly marked as such, and must
   not be misrepresented as being the original software.

4. The name of the author may not be used to endorse or promote
   products derived from this software without specific prior written
   permission.

THIS SOFTWARE IS PROVIDED BY THE AUTHOR ``AS IS'' AND ANY EXPRESS
OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
ARE DISCLAIMED.  IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR ANY
DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE
GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY,
WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING
NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

### 5-2. mpdecimal (`_internal/_decimal.pyd`) — BSD-2-Clause License

```text
Copyright (c) 2008-2020 Stefan Krah. All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions
are met:

1. Redistributions of source code must retain the above copyright
   notice, this list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright
   notice, this list of conditions and the following disclaimer in the
   documentation and/or other materials provided with the distribution.

THIS SOFTWARE IS PROVIDED BY THE AUTHOR AND CONTRIBUTORS "AS IS" AND
ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
ARE DISCLAIMED.  IN NO EVENT SHALL THE AUTHOR OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS
OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION)
HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT
LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY
OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF
SUCH DAMAGE.
```

### 5-3. XZ Utils / liblzma (`_internal/_lzma.pyd`) — BSD Zero Clause License (`0BSD`) / Public Domain

* `liblzma` in XZ Utils is distributed under the BSD Zero Clause License (`0BSD`) / public domain dedication by Lasse Collin and Igor Pavlov.

---

## 6. PyInstaller Bootloader

* **対象ファイル**: `NGSKeyDisplayOverlay_v*.exe`（起動ブートローダー部）
* **著作権表示**: `Copyright (c) 2010-2026, PyInstaller Development Team. Copyright (c) 2005-2009, Giovanni Bajo. Based on previous work under copyright (c) 2002 McMillan Enterprises, Inc.`
* **適用ライセンス**: **GNU GPL Version 2 or later with PyInstaller Bootloader Exception** / **Apache License 2.0**
  * PyInstaller の特別例外条項（Bootloader Exception）により、生成された実行ファイルの配布にあたってバンドル対象コードへ GPL が伝播しないことが明示的に許諾されています。
* **公式サイト**: https://pyinstaller.org/

---

## 7. Microsoft Visual C++ Redistributable Runtime & Universal CRT

* **対象ファイル**: `VCRUNTIME140.dll`, `VCRUNTIME140_1.dll`, `MSVCP140*.dll`, `ucrtbase.dll`, `api-ms-win-*.dll`
* **著作権表示**: `Copyright (c) Microsoft Corporation. All rights reserved.`
* Microsoft Visual Studio / Windows SDK の再頒布可能コード条項に基づき、Python および Qt ランタイムの動作に必要な未改変のランタイム DLL としてアプリケーションに同梱しています。

---

## 8. ドキュメント埋め込みフォント（`使い方説明書.pdf`）

* `使い方説明書.pdf` の文字描画には、以下のオープンソースフォントが PDF サブセットとして埋め込まれています。
  * **Noto Sans CJK JP / Noto Sans Mono CJK JP**: `Copyright 2014-2024 Adobe (http://www.adobe.com/), Google LLC` — **SIL Open Font License, Version 1.1 (`OFL-1.1`)**
  * **Noto Color Emoji**: `Copyright Google LLC` — **SIL Open Font License, Version 1.1 (`OFL-1.1`)** / **Apache License 2.0**
