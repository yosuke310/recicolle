# Recicolle: Receipt Collection Automation

Amazon.co.jp・note.com・モバイルSuica の注文・利用履歴から仕訳用データ（CSV）と請求書・領収書（PDF）を自動取得するCLIツール。

## 機能

- **Amazon / note.com / モバイルSuica 対応**: 複数のサービスから購入・利用履歴を一括取得
- 指定した日付範囲の注文を取得
- 各注文の請求書PDFを保存
- 仕訳ソフトインポート用CSVを出力

## インストール

```bash
pip install -e ".[dev]"
playwright install chromium
```

### 仮想環境（venv）の利用

Pythonの仮想環境の作成、有効化・無効化は以下のコマンドで行ってください。

```bash
# 仮想環境の作成
python3 -m venv .venv

# 有効化（macOS / Linux）
source .venv/bin/activate

# 無効化
deactivate
```

## 使用方法

### 基本コマンド

```bash
# 全サービスのデータを取得（デフォルト: 過去30日間）
recicolle

# 日付範囲を指定
recicolle --start 2026-01-01 --end 2026-01-31
```

### オプション

| オプション | 説明 | 例 |
| --- | --- | --- |
| `--service`, `-S` | 対象サービスを指定 (`amazon`, `note`, `mobilesuica`, `all`)。デフォルトは `all`。 | `-S amazon` |
| `--start`, `-s` | 取得開始日 (YYYY-MM-DD)。省略時は30日前。 | `-s 2026-01-01` |
| `--end`, `-e` | 取得終了日 (YYYY-MM-DD)。省略時は当日。 | `-e 2026-01-31` |
| `--debug`, `-d` | デバッグログを出力する（モバイルSuicaの取得詳細など）。 | `-d` |

```bash
# Amazonのみ実行
recicolle --service amazon

# note.comのみ実行
recicolle --service note

# モバイルSuicaのみ実行（ご利用明細書・領収書）
recicolle --service mobilesuica

# デバッグログを出して実行
recicolle --service mobilesuica --debug
```

## 初回実行と認証

初回実行時はブラウザが起動し、ログインを求められます。

1. コマンドを実行します。
2. セッションがない場合、ブラウザが起動し各サービスのログインページが開きます。
3. 手動でログインしてください（2FA含む）。
4. ログイン完了後、コンソールで Enter キーを押すとセッションが保存されます。
5. 次回以降はバックグラウンド（ヘッドレスモード）で自動実行されます。

**モバイルSuica**はセッションを保存せず、実行のたびにログイン後「ご利用明細書(領収書)」ページまで手動で遷移する方式です。

セッションファイルは `session/` ディレクトリ配下にサービスごとに保存されます（Amazon / note のみ）。

## 注意事項

- 各サービスのWebサイト構造（DOM）に依存しています。サイトのデザイン変更により動作しなくなる可能性があります。
- `note.com` の領収書取得は、高速化のため並行処理で実行されます。大量の注文がある場合は完了まで時間がかかることがあります。
- **モバイルSuica**: セッションは使わず、毎回ログイン→手動で「ご利用明細書(領収書)」ページまで遷移→Enter でデータ取得・PDF保存。PDFは印刷ボタンクリックで開始されるダウンロードとして保存します。
