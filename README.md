# LET IT DIE Wiki Decision RAG & Discord Bot

英語のゲームWiki（`letitdie.wiki.gg` / 1,028ページ）を、**日本語・VRAM 0GB・数ミリ秒**で引けるように設計した検索エンジン＋セキュアな Discord Bot です。

## 設計のポイント（なぜ「LLM一辺倒」にしないのか）

当初はローカルLLM（Ollama `qwen2.5:3b` → `7b`）によるRAG翻訳・要約を中心に組みましたが、実データでの検証で以下の課題が見つかりました：
- **横長マトリクス表の列ズレ**: 13列の `✓` テーブル（移動ショップ `Gyaku-Funsha` の階層別販売表など）を7Bモデルに読ませると列番号を誤読・ハルシネーションする。
- **ゲーム固有名詞の誤訳とVRAM消費**: ゲーム起動中に裏で常駐させる用途では、数GBのVRAM消費や数秒の推論待ちがネックになる。

そこで、**Decision型ハイブリッド構成**に切り替えました：
1. **決定論的テーブル抽出（VRAM 0GB / 約1ms）**:
   - `24F 逆噴射` のような階層×ショップ表はプログラムで列を直接特定し、`✓` の付いた販売品目のみを100%正確に抽出。
   - `アサルト 第3段階 +2` のような装備×Tier×強化値指定は、HTMLアイコン（`img alt`）から復元した素材名ヘッダー付きの強化表から該当行だけを直接抽出。
2. **日英エイリアス辞書 + SQLite FTS5（VRAM 0GB / 約2ms）**:
   - `☆1油` → `Waste Oil`、`白鋼` → `White Steel` などの表記ゆれ・略称（[data/aliases.json](data/aliases.json)）を正規化し、BM25全文検索を実行。
3. **任意ローカルLLMモード（`mode: ai`）**:
   - 自由な日本語要約が必要な場合のみ Ollama をオンデマンド実行し、`OLLAMA_KEEP_ALIVE=60s` でアイドル時にVRAMを自動解放。

## セキュリティ対策
- **ポート開放不要**: 自宅PCから Discord Gateway へのアウトバウンド接続のみで運用。
- **アクセス制御**: `ALLOWED_USER_IDS` / `ALLOWED_GUILD_IDS` によるホワイトリスト制限、ユーザー別レートリミット、クエリ長上限（300文字）。
- **シークレット分離**: `.env` とローカルDBは `.gitignore` で除外し、`.env` は `chmod 600` で管理。
- **プロンプトインジェクション対策**: LLMモード時はWiki本文を `<wiki_context>` に分離し、ツール実行権限を一切持たせない。

## 主なファイル構成
- `src/wiki_fetcher.py` — MediaWiki API からの増分取得・HTMLテーブル（画像アイコン含む）のMarkdown化・SQLite FTS5構築
- `src/glossary.py` / `src/build_aliases.py` — 全角/星記号正規化 & 日英エイリアス辞書
- `src/table_parser.py` — 逆噴射フロア表・武器/防具 Tier+N 開発表の直接抽出パーサー
- `src/decision_rag.py` — ルーティング（`EXACT_TABLE` / `DIRECT_LOOKUP` / `FTS_FAST` / `LLM_RAG`）
- `src/bot.py` — スラッシュコマンド（`/lid`, `/lid-status`）& 日英オートコンプリート対応 Discord Bot

## セットアップ

```bash
pip install -r requirements.txt

# 1. Wikiデータの取得とSQLite FTS5インデックス構築
python -m src.wiki_fetcher

# 2. CLIでの動作テスト（VRAM 0GB）
python -m src.cli "24f逆噴射の販売素材"
python -m src.cli "アサルト 第3段階 ＋２"

# 3. Discord Bot 起動（.env に DISCORD_TOKEN と ALLOWED_USER_IDS を設定）
cp .env.example .env
python -m src.bot
```

## テスト
```bash
pytest -v
```
