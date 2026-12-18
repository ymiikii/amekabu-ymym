# 米国株スクリーニング（平日自動実行）

米国市場の大引け後（日本時間 翌朝7:30ごろ）に GitHub Actions で米国株をスクリーニングし、
結果を GitHub Pages に HTML で公開します。一覧の銘柄をタップすると、
ページ内でローソク足チャート（移動平均線・出来高・RSライン付き）が開きます。
日本株版（ymiikii/kkkbbb_ymym）と同じ仕組み・同じ条件です。

## 仕組み

| 項目 | 内容 |
|---|---|
| ユニバース | NASDAQ・NYSE の普通株のうち時価総額10億ドル以上（NASDAQ Trader の上場銘柄一覧 ＋ Yahoo の時価総額、7日ごとに更新）。ETF・ADR・優先株・ワラント・ユニット・債券などは除外 |
| 条件1 | RSレーティング70以上（0.4×3か月＋0.2×6か月＋0.2×9か月＋0.2×12か月の騰落率を、ユニバース内で1〜99に順位付け） |
| 条件2 | トレンドテンプレート: 終値＞50日線＞100日線＞200日線、200日線が1か月（21営業日）以上上向き、52週安値から+30%以上、52週高値から−25%以内 |
| 条件3 | RSライン（株価÷S&P500）が252営業日高値を更新。高値の3%以内で、ブレイクすれば20日以上ぶりになる銘柄（ブレイク直前）も一覧の後ろに高値に近い順で表示し、「日ぶり」欄は「n（x%）」＝ブレイクした場合の日数（高値までの距離） |
| 条件3（VCP） | 条件2まで同じ。ZigZag（5%反転）で高値・安値を検出し、各項目を0〜1で採点し重み付き合計（前日まで）。スコア0.6以上を表示。RSラインにも該当する銘柄はRSライン側に赤字で表示 |
| 出来高急増 | ユニバースのうち時価総額10億ドル以上で当日の売買代金2,000万ドル以上。当日の売買代金 ÷ 過去100営業日平均（当日除く）の大きい順に20銘柄 |
| 高RS | ユニバースのうちRSレーティング95以上をRSの高い順に表示（チャートなし） |
| コピーボタン | RSライン・VCPは上位20銘柄が買われている理由、出来高急増は売買代金急増の理由をClaudeに聞く文をコピー |
| 株価 | yfinance（`auto_adjust=False` → **株式分割のみ調整**、配当調整なし） |
| 実行 | `.github/workflows/screening.yml`（平日 22:30 UTC、NYSEの休場日はスキップ） |
| 出力 | `public/` → `gh-pages` ブランチ（最新1コミットのみ保持）を GitHub Pages で公開 |
| 過去分 | 直近60営業日分を `archive/YYYY-MM-DD.html` に保持（日付は米国の日付） |

条件の数値はすべて `config.yaml` で変更できます。

## 初回セットアップ（GitHub 上で1回だけ）

1. **Actions** タブ → `daily-screening` → **Run workflow**（`force` にチェックすると休場日でも実行）
2. **Settings → Pages → Build and deployment** で Source を **Deploy from a branch**、Branch を **gh-pages** / **(root)** にして Save
3. 完了後、`https://<ユーザー名>.github.io/<リポジトリ名>/` で結果を確認

## ローカル実行

```bash
pip install -r requirements.txt
python main.py --force                    # 全対象で実行
python main.py --force --codes AAPL NVDA  # 銘柄を絞って試す
# 結果: public/index.html
```

## 注意

- yfinance は Yahoo Finance の非公式 API です。仕様変更で取得できなくなる可能性があります。
- リポジトリと結果ページは公開されます。
- チャート描画: [TradingView Lightweight Charts](https://github.com/tradingview/lightweight-charts)（Apache-2.0、`web/assets/`）
