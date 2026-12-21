# コンビニ印刷用PDFツール (Conbini PDF Tool)

楽譜など曲ごとに分かれた複数のPDFを、日本のコンビニ（セブン-イレブン / ファミリーマート / ローソン）のマルチコピー機で印刷しやすい形へまとめて整えるツールです。  
**Web版（iOS / Android / macOS / Windows 対応・PWA）** と **Windows デスクトップ版（.exe）** の両方を用意しています。

**どちらのバージョンも、すべての処理は手元の端末内だけで完結し、PDFファイルが外部サーバーへ送信されることはありません。**

---

## Web版を使う（iOS / Android / macOS / Windows）

* **URL**: https://taiyakinosakebi.github.io/conbini-pdf-tool/
* ブラウザで開くだけでそのまま使えます（初回読み込み後はオフラインでも動作する PWA 対応）。
* スマホ（iPhone Safari / Android Chrome）で **「ホーム画面に追加」** すると、アプリのように起動できます。
* スマホでは処理完了後に **「共有 / アプリで開く」** ボタンから、かんたんnetprint やネットワークプリントアプリへそのまま PDF を渡せます。

ローカルで Web 版を確認する場合：

```powershell
python -m http.server 8000 --directory web
# ブラウザで http://localhost:8000 を開く
```

---

## 主な機能

1. **複数PDFの結合＆順番の並べ替え**
   - ドラッグ＆ドロップ（複数ファイル・フォルダごとドロップ対応）またはファイル選択で追加。
   - リスト内のドラッグ＆ドロップ、または「↑ 上へ」「↓ 下へ」ボタンで自由に並べ替え。
2. **片面印刷／両面印刷と白紙の自動挿入**
   - **両面印刷**選択時は、ページ数が奇数の曲の末尾に白紙を1ページ自動挿入し、**次の曲が必ず新しい紙の表から始まる**ようにします（白紙のサイズ・向きも元の曲の最終ページに自動で合わせます）。
   - **片面印刷**選択時は白紙を挿入しません。
3. **コンビニ別の上限プリセット＆カスタマイズ**
   - セブン-イレブン / ファミリーマート / ローソンをワンクリックで切り替え。
   - 初期上限値（アプリ内の「上限・圧縮の詳細設定」からいつでも変更・保存可能）：
     - **セブン-イレブン（ネットプリント）**: 10.0 MB / 99 ページ
     - **ファミリーマート（ネットワークプリント）**: 10.0 MB / 50 ページ
     - **ローソン（ネットワークプリント）**: 10.0 MB / 50 ページ
   - 上限の数え方（PDFページ数基準／印刷用紙の枚数基準）や、店頭Wi-Fiアプリ（30MB上限）・A3印刷（30ページ上限）向けへの変更にも対応しています。
4. **楽譜向け簡易圧縮**
   - 容量が上限を超えそうなときだけ自動で圧縮（**グレースケール化・解像度低下・コントラスト強調＋白背景クリーンアップ**）。
   - 楽譜ソフトから書き出したPDFは自動判別して保護し、必要がなければ画質を落とさずそのまま保持します。
   - 圧縮の強さは `軽め` / `標準` / `強め` / `カスタム` から選択できます。
5. **曲の区切りでの自動分割**
   - **結合 → 圧縮 → それでも上限を超える場合に自動分割** の順で処理します。
   - 曲の途中では切らず、曲の区切りで複数ファイルに分割します。両面印刷時は分割後の各ファイルの先頭も新しい紙の表から始まります。

---

## 使い方（Windows実行版をダウンロードする場合）

1. 本リポジトリの **Releases** ページから最新の `ConbiniPdfTool-win64-vX.X.X.zip` をダウンロードし、任意のフォルダへ展開します。
2. 展開したフォルダ内の `ConbiniPdfTool.exe` をダブルクリックして起動します。

> **初回起動時の Windows 警告について**  
> 個人開発の未署名バイナリのため、初回起動時に Microsoft Defender SmartScreen の「WindowsによってPCが保護されました」という画面が表示される場合があります。内容をご確認のうえ、**「詳細情報」→「実行」** を選ぶと起動できます。気になる場合は下記の「ソースコードから実行」をご利用ください。

---

## 開発・ソースコードから実行する方法

動作環境: Windows 10 / 11、Python 3.11〜3.13

```powershell
# 仮想環境を作成して依存関係をインストール
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt

# アプリを起動
.\.venv\Scripts\python.exe -m src.main
```

* `launch.vbs` をダブルクリックすると、コンソール画面なしで起動できます。

### 自動テストの実行

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

### Windows実行ファイル（.exe）のローカルビルド

```powershell
powershell -ExecutionPolicy Bypass -File .\build_exe.ps1
```

完了すると `dist\ConbiniPdfTool\ConbiniPdfTool.exe` が生成されます。

### GitHub Releases での自動リリース手順（メンテナ向け）

バージョンタグ（`v1.0.0` など）を Push すると、GitHub Actions（`.github/workflows/release.yml`）が自動でテスト・Windowsビルド・ZIP作成・GitHub Release 公開を行います。

```powershell
git tag v1.0.0
git push origin v1.0.0
```

---

## 設定ファイルの保存場所

アプリの設定は `%APPDATA%\ConbiniPdfTool\config.json` に自動保存されます。

## ライセンス

本ソフトウェアは **GNU Affero General Public License v3.0 (AGPL-3.0)** のもとで公開されています。詳細は [LICENSE](LICENSE) をご覧ください。  
同梱・利用しているサードパーティライブラリのライセンスについては [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) をご参照ください。
