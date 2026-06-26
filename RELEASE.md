# リリース手順 (GitHub で配布する)

他社が「インストーラーをダウンロード → インストール」で使えるようにする手順です。
ビルドは GitHub Actions が Windows 上で自動実行するため、手元で exe を作る必要はありません。

## 前提
- このフォルダ(`ActivityTracker/`)が**リポジトリのルート**になります。
- GitHub アカウントと、空のリポジトリ(例: `pointlights/ActivityTracker`)を1つ用意。

## 1. 初回: リポジトリを作って push

`ActivityTracker/` フォルダで以下を実行(GitHub 上で先に空リポジトリを作成しておく):

```bat
cd /d C:\Users\owner\Documents\tools\maya\scripts\PLs-Tools\ActivityTracker
git init
git add .
git commit -m "ActivityTracker v0.1.0"
git branch -M main
git remote add origin https://github.com/<あなたのユーザー名>/ActivityTracker.git
git push -u origin main
```

> `.iss` 内の `MyAppURL` と、`README.md` のダウンロードリンクの `pointlights/ActivityTracker`
> を実際のリポジトリ名に置き換えておくと、リンクが正しくなります。

## 2. リリース: タグを打つだけ

```bat
git tag v0.1.0
git push origin v0.1.0
```

これで GitHub Actions (`.github/workflows/release.yml`) が起動し、Windows 環境で:
1. 依存をインストール → PyInstaller で `ActivityTracker.exe` をビルド
2. Inno Setup でインストーラー `ActivityTracker-Setup-0.1.0.exe` をビルド
3. **Release を自動作成し、インストーラーと exe を添付**

数分後、`https://github.com/<ユーザー名>/ActivityTracker/releases` にダウンロード可能な
インストーラーが公開されます。他社にはこの Releases ページの URL を共有すればOKです。

## 3. 次バージョンの出し方
- `tracker/__init__.py` の `__version__` を更新(例: 0.1.1)。
- `CHANGELOG.md` に変更点を追記。
- `git commit` → `git tag v0.1.1` → `git push origin v0.1.1`。
  (インストーラーのバージョンはタグから自動反映されます)

## 手元でインストーラーを試したい場合(任意)
Windows に [Inno Setup 6](https://jrsoftware.org/isdl.php) を入れて `build_installer.bat` を実行すると、
`installer_output\ActivityTracker-Setup-0.1.0.exe` がローカル生成されます。

## 注意点
- exe はコード署名していないため、初回起動時に SmartScreen の警告が出ることがあります
  (「詳細情報」→「実行」で進めます)。社外配布で警告を消すにはコード署名証明書が必要です。
- セキュリティソフトによっては、自動起動レジストリ登録やキー入力アイドル検知に対して
  確認が出る場合があります。
