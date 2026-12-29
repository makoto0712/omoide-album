# 思い出アルバム拡張（omoide）

本番サーバーの構築手順は [deploy/omoide/DEPLOY.md](../deploy/omoide/DEPLOY.md) を参照してください。

MediaCMS に追加した機能の説明です。

1. 撮影場所（GPS）と撮影日時をデータベースに保存し、元ファイルからはメタデータを削除する
2. 撮影マップ（`/map`）、タイムライン（`/timeline`）、各投稿ページへの撮影日時と地図の表示
3. 外部サービス（マイクロサービス）向けに、読み取り専用の公開 API を提供する
4. 承認制：投稿は、管理者が確認してから公開する（`/review`）
5. 利用規約（`/tos`）と投稿ルール（`/rules`）

## 1. 撮影場所・日時の保存とメタデータの削除

投稿されると、サムネイルを作ったり動画を変換したりする前に、次の順で処理します。

1. 元ファイルから撮影場所（緯度・経度・高度）と撮影日時を読み取り、`MediaLocation` テーブルに保存します。
   - 写真：EXIF の GPS 情報と `DateTimeOriginal`。時差（`OffsetTimeOriginal`）が無い場合はサイトの時間帯とみなします。
   - 動画：`com.apple.quicktime.location.ISO6709` または `location` タグ。撮影日時は `com.apple.quicktime.creationdate`（時差付き）を優先し、無ければ `creation_time` を使います。
2. 元ファイルからメタデータを削除します（下の表）。ダウンロードされたファイルには何も残りません。

撮影場所と撮影日時は**正確な値のまま公開**します（運営方針）。管理画面の「撮影場所・日時」から、投稿ごとに修正や削除ができます。管理画面で直したものは「手入力」として扱い、元ファイルの再読み取りで上書きされません。

元ファイルの処理内容：

| 種類 | 保管する形式 | 処理 |
|---|---|---|
| JPEG / PNG / WebP | そのまま | EXIF（GPS、端末名、撮影日時など）、XMP、コメントを削除します。色プロファイルは残します。 |
| HEIC / HEIF / AVIF / TIFF | **PNG**（劣化しない） | ブラウザで表示できない形式なので、PNG に変換して保管します。メタデータは削除します。 |
| GIF / BMP | そのまま | 位置情報を持たない形式なので、何もしません。 |
| 動画 | そのまま | 再変換はせず、ffmpeg のコピーモード（`-c copy`）でメタデータとチャプターを削除します。回転情報は残します。 |
| 上記以外 | － | 削除できないので、**その投稿を非公開にします**。ログには `omoide:` で始まる警告が残ります。 |

- 向き情報が付いた写真は、画素を実際に回転させてから保存します。そうしないと MediaCMS のサムネイルが横倒しになります。
- 写真の表示に使うファイル：

| 場面 | ファイル |
|---|---|
| ダウンロード（元ファイル） | 保管している形式（HEIC から変換したものは PNG） |
| クリックしたときの拡大表示 | JPEG で保管している写真は元ファイル。それ以外（PNG など）は、元ファイルの隣に作る表示用 JPEG（`<元ファイル名>.display.jpg`、長辺 2048px、品質90） |
| 写真ページとサムネイル | MediaCMS が作る JPEG（幅720px と344px） |

  表示用 JPEG は、投稿を削除すると一緒に削除されます。
- 投稿済みのファイルをまとめて処理し直すコマンド（撮影場所の保存、メタデータの削除、PNG への変換、表示用 JPEG とサムネイルの作成）：
  `docker compose exec web python manage.py strip_existing_metadata`（`--dry-run` を付けると対象の確認だけ）
- 表示用 JPEG の設定：`OMOIDE_DISPLAY_MAX_SIZE`（既定 2048）、`OMOIDE_DISPLAY_QUALITY`（既定 90）
- 機能を止めたいときは、設定に `OMOIDE_STRIP_METADATA = False` を書きます。

## 2. 撮影マップ・タイムライン・投稿ページ

| ページ | 内容 |
|---|---|
| `/map` | 撮影場所のある公開投稿を地図にピンで表示します（写真は青、動画は赤）。`?category=` でイベントを絞り込み、`?focus={id}` で特定の投稿を開いた状態にできます。 |
| `/timeline` | 撮影日時の順に、日付ごとに並べます。イベント、期間、並び順で絞り込めます。撮影日時が無い投稿は、投稿日時で代用して表示します。 |
| 各投稿ページ | タイトルの下に、撮影日時、その日のタイムラインへのリンク、撮影場所の小さな地図を表示します。 |

サイドメニューに「撮影マップ」「タイムライン」「投稿ルール」と、管理者・編集者だけに出る「確認待ち」を追加しています（`templates/config/installation/contents.html` の `mainMenuExtraItems`。同じファイルの `navMenuItems` は、今の画面では使われません）。

地図の部品（Leaflet 1.9.4）は `omoide/static/omoide/leaflet/` に同梱しています。背景の地図は、標準では OpenStreetMap のタイルを使います。アクセスが多くなったら、利用規約に沿って有料のタイル配信や自前の配信に切り替えてください。

| 設定 | 既定値 |
|---|---|
| `OMOIDE_MAP_TILE_URL` | `https://tile.openstreetmap.org/{z}/{x}/{y}.png` |
| `OMOIDE_MAP_TILE_ATTRIBUTION` | OpenStreetMap のクレジット表記 |
| `OMOIDE_MAP_DEFAULT_CENTER` | `[35.681, 139.767, 11]`（投稿が無いときの初期表示） |
| `OMOIDE_CAPTURE_TIME_ZONE` | `TIME_ZONE`（時差の記録が無い写真の撮影日時の解釈に使う） |

## 3. 公開 API（外部サービス向け）

- 認証は不要で、読み取り専用です。CORS は `*` で許可しているので、ブラウザからもサーバーからも呼び出せます。
- 返すのは、公開されていて承認済み、変換も完了した投稿だけです。限定公開（unlisted）の投稿は、ID を指定したときだけ取得できます。
- 非公開、パスワード付き、権限制カテゴリの投稿は、存在しない扱い（404）になります。
- URL はすべて完全な形（`https://…` から始まる形）で返します。基準になるのは `FRONTEND_HOST` の設定です。
- レスポンスには `Cache-Control: public, max-age=60` を付けています。アクセス数の上限は1つの IP あたり 120回/分で、`OMOIDE_PUBLIC_API_RATE` で変更できます。

### エンドポイント

| メソッドとパス | 内容 |
|---|---|
| `GET /api/v1/public/media` | 公開投稿の一覧（新しい順） |
| `GET /api/v1/public/media/{id}` | 投稿1件の詳細 |
| `GET /api/v1/public/categories` | カテゴリの一覧 |
| `GET /api/v1/public/geojson` | 撮影場所のある投稿を GeoJSON（FeatureCollection）で返します。最大2000件。地図表示向けです。 |
| `GET /api/v1/public/oembed?url={ページURL}` | oEmbed 1.0（JSON） |

一覧と GeoJSON で使えるパラメータ：

| パラメータ | 内容 |
|---|---|
| `type` | `image` か `video` |
| `category` / `tag` | カテゴリ名 / タグ名 |
| `q` | タイトルの部分一致 |
| `has_location=1` | 撮影場所のある投稿だけにする |
| `from` / `to` | 撮影日の範囲（`YYYY-MM-DD`） |
| `bbox` | 地図の表示範囲（`西の経度,南の緯度,東の経度,北の緯度`） |
| `sort` | `captured`（撮影が古い順）、`-captured`（撮影が新しい順）。省略すると投稿が新しい順 |
| `page` / `page_size` | ページ番号 / 1ページの件数（最大100、省略時は20。一覧のみ） |

### レスポンスの例（動画）

```json
{
  "id": "weIob0rwg",
  "type": "video",
  "title": "盆踊り",
  "description": "",
  "author": "taro",
  "created_at": "2026-12-08T05:23:05+00:00",
  "visibility": "public",
  "categories": ["夏祭り2026"],
  "tags": ["盆踊り"],
  "page_url": "https://example.jp/view?m=weIob0rwg",
  "embed_url": "https://example.jp/embed?m=weIob0rwg",
  "embed_html": "<iframe src=\"https://example.jp/embed?m=weIob0rwg\" ...></iframe>",
  "thumbnail_url": "https://example.jp/media/original/thumbnails/...jpg",
  "poster_url": "https://example.jp/media/original/thumbnails/...jpg",
  "original_url": "https://example.jp/media/original/user/...mov",
  "captured_at": "2026-08-15T19:30:00+09:00",
  "location": { "lat": 35.6718, "lng": 139.6956, "alt": 40.0 },
  "video": {
    "hls": "https://example.jp/media/hls/.../master.m3u8",
    "mp4": { "720": "https://...mp4", "480": "https://...mp4", "360": "...", "240": "...", "144": "..." },
    "duration": 5,
    "height": 720
  }
}
```

写真の場合は `video` がありません。撮影日時や撮影場所が無い投稿では、`captured_at` や `location` が `null` になります。表示には `poster_url`（幅720px）か `thumbnail_url`（幅344px）を使ってください。

### 使い方の例

```bash
# 「夏祭り2026」カテゴリの写真を取得する
curl "https://example.jp/api/v1/public/media?type=image&category=夏祭り2026"
```

```js
// ブラウザから一覧を取得して、サムネイルを並べる
const res = await fetch("https://example.jp/api/v1/public/media?page_size=12");
const { results } = await res.json();
results.forEach(m => console.log(m.title, m.thumbnail_url, m.embed_html));
```

### 投稿など、書き込みが必要な場合

書き込みには MediaCMS 標準の API（`/api/v1/media` など。仕様は `/swagger/` で確認できます）を使います。認証はトークンで行い、管理画面でサービス専用のユーザーを作ってトークンを発行してください。リクエストには `Authorization: Token <トークン>` ヘッダーを付けます。

## 4. 承認制（確認してから公開）

- 新しい投稿は「確認待ち」になり、投稿した人・その人が共有した相手・管理者と編集者だけが見られます。ほかの人には、ページのアドレスを知っていても、投稿のページ・ファイル・API・コメント・プレイリストのどれからも見えません（非公開の投稿と同じ扱い）。
- 管理者・編集者は、サイドメニューの「確認待ち」（`/review`）で、投稿を選んで「公開する」か「見送る」を押します。見送った投稿は非公開になります。投稿した人が公開に戻すと、また確認待ちになります。
- 管理者・編集者の投稿は、確認を省いてすぐ公開します。
- 公開したあとに投稿した人がサムネイル画像を差し替えると、確認待ちに戻ります。**題名・説明文・字幕の変更とコメントは、確認の対象外**です。
- 確認待ちの投稿が来ると、`ADMIN_EMAIL_LIST` にメールで知らせます。同じ人が続けて投稿したときは、1時間以内に投稿された確認待ちが残っている間、2件目からは送りません。

| 環境変数（`.env`） | 既定値 | 内容 |
|---|---|---|
| `OMOIDE_REQUIRE_REVIEW` | `True` | `False` にすると、投稿をすぐ公開する |
| `OMOIDE_OPERATOR_NAME` | 空 | 利用規約に出す運営者の名前。空なら「このサイトの運営者」とだけ書く |

設定を切り替えても、すでにある投稿の状態は変わりません。

## 5. 利用規約と投稿ルール

文面は `templates/cms/tos.html`（利用規約）と `omoide/templates/omoide/rules.html`（投稿ルール）にあります。会員登録の画面と投稿の画面からリンクしています。文面を変えたら、利用規約の「最終更新」の日付も直してください。

## Docker イメージ

HEIC を読み込むため、公式イメージに `pillow-heif` を追加したイメージ（`omoide-album/mediacms:latest`）を使います。`docker-compose.yaml` の各サービスはこのイメージを参照しています。最初の起動前と、公式イメージを更新したときに作り直してください。

```bash
docker compose pull db redis
docker pull mediacms/mediacms:latest
docker compose build
docker compose up -d
```

### 並列数（メモリ使用量）

公式の既定は「軽い処理 2×10並列、動画変換は CPU の数だけ並列」で、待機中でも 2GB 以上のメモリを使います。小さなサーバー向けに、軽い処理は2並列、動画変換は1並列にしています（`Dockerfile.omoide` の `ENV`）。サーバーを大きくしたら、`docker-compose.yaml` の `celery_worker` の `environment` で増やしてください。

```yaml
      OMOIDE_CELERY_SHORT_CONCURRENCY: 4
      OMOIDE_CELERY_LONG_CONCURRENCY: 2
```

作業環境で測った値（2コアに制限）：待機中は全コンテナ合計で約0.8GB。30秒の 4K HEVC 動画を変換している間の最大は約1.8GB で、変換（6段階の画質）には約2分半かかった。

## MediaCMS 本体への変更点（アップデート時に確認する箇所）

- `cms/settings.py`：`INSTALLED_APPS` に `omoide.apps.OmoideConfig` を追加
- `cms/urls.py`：`include("omoide.urls")` を追加
- `cms/settings.py`：`TEMPLATES` の context_processors に `omoide.context.processor` を追加
- `files/models/media.py`：`media_init()` から `omoide.hooks.prepare_original()` を呼ぶ処理を追加。`slideshow_items` の拡大表示 URL を `omoide.imaging.display_url()` に変更
- `Dockerfile.omoide`（新規）と `docker-compose.yaml`：pillow-heif 入りのイメージを使う
- `deploy/docker/supervisord/supervisord-celery_short.conf` と `supervisord-celery_long.conf`：並列数を環境変数（`OMOIDE_CELERY_*`）で決める
- `templates/cms/media.html`：`omoide/media_location.html` と `omoide/_pending.html` の include を追加
- `templates/config/installation/contents.html`：サイドメニューの項目と、投稿画面の説明文を追加
- 承認制のため、見てよい人の判定に `Media.access_state`（確認前は `private`）と `is_reviewed` を使うよう変更：`files/models/media.py`、`files/models/category.py`、`files/views/`（`pages.py`、`media.py`、`media_auth.py`、`playlists.py`、`comments.py`、`user.py`）、`cms/permissions.py`、`lti/deep_linking.py`、`lti/views.py`
- `files/forms.py`：サムネイル画像を差し替えたら確認待ちに戻す
- `files/methods.py`：確認待ちの投稿があったときのメール
- `templates/cms/tos.html`：利用規約の文面に差し替え
- `templates/account/signup.html`：利用規約と投稿ルールへのリンクを追加
- `deploy/docker/local_settings.py`：`TIME_ZONE` を `Asia/Tokyo` に設定。`MEDIA_IS_REVIEWED` と `OMOIDE_OPERATOR_NAME` を環境変数から読む
- `cms/dev_settings.py`：開発・テスト用の `INSTALLED_APPS` にも `omoide.apps.OmoideConfig` を追加（この一覧は `settings.py` とは別に書かれている）
- `cms/test_settings.py`：本体のテスト用に `OMOIDE_STRIP_METADATA = False`（本体のテストは、アップロードしたファイルがそのまま残る前提のため）と `MEDIA_IS_REVIEWED = True`
- `tests/admin/test_admin_smoke.py`：管理画面のテストに「撮影場所・日時」のデータを1件追加
- `.github/workflows/`（`ci.yml`、`semantic-release.yaml`、`docker-build-push.yml`）：元の MediaCMS のリリースと Docker Hub への公開は、`mediacms-io/mediacms` のときだけ動かす

## テスト

omoide のテストは `tests/omoide/` にあります。CI（GitHub Actions）と同じように、開発用の構成で実行します。

```bash
docker compose -f docker-compose-dev.yaml exec --env TESTING=True -T web pytest -n auto
```
