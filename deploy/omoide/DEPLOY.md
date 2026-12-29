# 思い出アルバム 本番構築の手順書（KAGOYA CLOUD VPS）

KAGOYA CLOUD VPS（メモリ 2GB、2コア、NVMe 200GB）に、HTTPS 付きで公開するまでの手順です。
コマンドは、コードの枠ごとにコピーして、そのまま貼って実行できます。手順4以降はサーバーの中で実行します。

所要時間の目安は1〜2時間です。DNS の反映待ちで、もう少しかかることがあります。

---

## 0. 用意するもの

| もの | 用途 |
|---|---|
| KAGOYA のアカウント | VPS の契約 |
| サイト用のドメイン（例：`album.example.jp`） | DNS の A レコードを設定できること |
| メールアカウント（CoreServer など） | 登録確認やパスワード再設定のメールを送る（SMTP） |
| Backblaze B2 のアカウント | バックアップの送り先（あとからでも可） |
| パスワード管理ツール | `.env` の中身（パスワード類）を控えておく |

以下の例では、ドメインを `album.example.jp`、サーバーの IP アドレスを `203.0.113.10` と書きます。自分の値に読み替えてください。

---

## 1. SSH 鍵を作る（自分の PC で）

サーバーに入る人が、**それぞれ自分の PC で1つずつ**作ります（今はまこととむぎさんの2人）。秘密鍵のファイルを人に渡したり、共有したりはしません。

Mac、または Windows の PowerShell で（`-C` の後ろは、誰の鍵か分かる名前にする）：

```bash
ssh-keygen -t ed25519 -C "omoide-album-makoto"
```

パスフレーズを聞かれたら設定します。`~/.ssh/id_ed25519.pub`（公開鍵）の中身を、次の手順で VPS に登録します。
`id_ed25519`（`.pub` の付かないほう）は**秘密鍵**です。人に渡したり、どこかに貼ったりしないでください。

> KAGOYA のコントロールパネルで鍵を作ってダウンロードする方法もあります。その場合は、ダウンロードした秘密鍵を `~/.ssh/` に置いて使います。

## 2. VPS を作る（KAGOYA のコントロールパネル）

画面の名前は変わることがあるので、近い項目を選んでください。

1. 新しくインスタンス（VPS）を作る
2. **OS：Ubuntu 26.04 LTS**（一覧に無ければ 24.04 LTS。以下の手順はどちらでも同じ）。「Docker 入り」などのアプリ入りテンプレートではなく、何も入っていない OS を選ぶ
3. **プラン：メモリ 2GB / 2コア / NVMe 200GB**
4. **ログイン用の認証キー**：手順1の公開鍵を登録する（または作ってダウンロードする）。作成画面で登録できるのが1本だけなら、まことの鍵を登録し、むぎさんの鍵は手順4の「2人目の鍵を足す」で足す
5. **セキュリティグループ / ファイアウォール**：受信を許可するのは **22（SSH）、80（HTTP）、443（HTTPS）** だけにする
6. 作成後に表示される **IP アドレス**を控える

## 3. DNS を設定する（ドメインの管理画面）

ドメインを管理しているサービスの DNS 設定で、A レコードを追加します。バリュードメインの場合は、次の1行を追加します。

```
a album 203.0.113.10
```

`album.example.jp` の A レコードが、VPS の IP アドレスを指せば大丈夫です。反映には数分〜数時間かかります。自分の PC で次のコマンドを実行し、IP アドレスが返れば反映済みです。

```bash
nslookup album.example.jp
```

**HTTPS の証明書は、DNS が反映されてからでないと取得できません。** 手順8の前に確認してください。

## 4. サーバーに入って初期設定

```bash
ssh root@203.0.113.10
```

（作成時に別のユーザー名が表示された場合は、`root` をそれに読み替えます。以下は root で実行する前提です。）

```bash
# パッケージを最新にする
apt update && apt -y upgrade
# 時刻を日本時間にする
timedatectl set-timezone Asia/Tokyo
# セキュリティ更新を自動で入れる
apt -y install unattended-upgrades && dpkg-reconfigure -f noninteractive unattended-upgrades
# ファイアウォール（SSH・HTTP・HTTPS だけ許可）。入っていない OS もあるので先に入れる
apt -y install ufw
ufw allow 22/tcp && ufw allow 80/tcp && ufw allow 443/tcp && ufw --force enable
ufw status    # 22/tcp、80/tcp、443/tcp が ALLOW になっていれば OK
```

Docker が公開するポートは ufw の設定を通らずに開きます。この構成で外に開くのは 80 と 443（nginx-proxy）だけで、データベースなどは外に開きません。

### スワップ（2GB プランでは必須）

動画を変換している瞬間だけ、メモリが 2GB をわずかに超えることがあります（実測で、アプリ全体の最大は約1.8GB）。止まらないように、ディスクの一部をメモリの代わりに使えるようにしておきます。

先に、最初からスワップがあるかを確かめます。

```bash
swapon --show    # 何も表示されなければ、スワップは無い
```

何か表示された場合（KAGOYA の OS に最初から入っている場合）は、作らずに次の「パスワードでの SSH ログインを禁止する」へ進みます。何も表示されなければ、次を実行します。

```bash
fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab
sysctl vm.swappiness=10 && echo 'vm.swappiness=10' > /etc/sysctl.d/99-swap.conf
free -h    # Swap: 2.0Gi と出れば OK
```

### 2人目の鍵を足す

作成画面で登録しなかった人の**公開鍵**（`id_ed25519.pub` の中身、`ssh-ed25519 AAAA… omoide-album-mugi` のような1行）をもらい、サーバーで次を実行します。公開鍵は人に見られても問題ありません。

```bash
read -rp '足す公開鍵（1行）: ' KEY
mkdir -p ~/.ssh && chmod 700 ~/.ssh
printf '%s\n' "$KEY" >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys
unset KEY
cut -d' ' -f3 ~/.ssh/authorized_keys    # 登録された鍵の名前の一覧。両方の名前が出れば OK
```

鍵を足された人が、自分の PC から `ssh root@203.0.113.10` で入れることを確かめます。
PC をなくしたなどで鍵を外すときは、`~/.ssh/authorized_keys` からその人の名前の行を消します。

### パスワードでの SSH ログインを禁止する

**先に、別のターミナルから鍵でログインできることを（鍵を登録した全員分）確かめてから**実行してください。

```bash
printf '%s\n' 'PasswordAuthentication no' 'KbdInteractiveAuthentication no' > /etc/ssh/sshd_config.d/00-omoide.conf
sshd -t && systemctl restart ssh
sshd -T | grep -iE '^(passwordauthentication|kbdinteractiveauthentication) '    # 両方 no なら OK
```

`/etc/ssh/sshd_config` 本体ではなく `sshd_config.d/` に書きます。クラウド用の Ubuntu には `sshd_config.d/50-cloud-init.conf` などに `PasswordAuthentication yes` が入っていることがあり、ファイル名の順に読まれて最初の値が使われるので、本体を書き換えても効かないことがあるためです（`00-` で始まる名前にして、一番先に読ませます）。

## 5. Docker を入れる

Docker 公式の apt リポジトリから入れます（公式の手順と同じです）。

```bash
apt -y install ca-certificates curl
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
cat > /etc/apt/sources.list.d/docker.sources <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")
Components: stable
Signed-By: /etc/apt/keyrings/docker.asc
EOF
apt update
apt -y install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
docker compose version    # v2.24 以上なら OK
docker run --rm hello-world    # 「Hello from Docker!」と出れば OK
```

`apt update` で docker.com のリポジトリにエラーが出た場合は、その OS の版に Docker がまだ対応していません。その場合は 24.04 LTS で作り直すのが確実です。

## 6. アプリを置く

```bash
git clone https://github.com/makoto0712/omoide-album.git /opt/omoide-album
cd /opt/omoide-album
cp .env.example .env
```

パスワードを2つ作ります（表示された文字列を控えておきます）。

```bash
openssl rand -base64 18    # → 管理者のパスワード（ADMIN_PASSWORD）
openssl rand -hex 24       # → データベースのパスワード（POSTGRES_PASSWORD）
```

`.env` を編集します。

```bash
nano .env
```

| 項目 | 書く内容 |
|---|---|
| `DOMAIN` | `album.example.jp` |
| `PORTAL_NAME` | サイト名（例：`○○町 思い出アルバム`） |
| `LETSENCRYPT_EMAIL` | 証明書の通知を受け取るメールアドレス |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | 最初の管理者のメールアドレスと、上で作ったパスワード |
| `POSTGRES_PASSWORD` | 上で作ったデータベースのパスワード。**最初の起動より前に決める** |
| `EMAIL_HOST` など | メール送信の設定（下の「メール送信の設定」を参照） |
| `OMOIDE_OPERATOR_NAME` | 利用規約に出す運営者の名前（例：`○○町会`）。空なら「このサイトの運営者」とだけ書かれる |
| `OMOIDE_REQUIRE_REVIEW` | 投稿を管理者が確認してから公開するか。既定は `True`（承認制）のままでよい |

保存したら、`.env` の中身をパスワード管理ツールにも控えておきます。

```bash
chmod 600 .env
```

### メール送信の設定（CoreServer のメールを使う場合）

CoreServer のコントロールパネルでサイト用のメールアカウント（例：`album@example.jp`）を作り、メールソフトの設定画面に表示される **SMTP サーバー名とポート**を `.env` に書きます。

```
EMAIL_HOST=（CoreServer の SMTP サーバー名）
EMAIL_PORT=587
EMAIL_HOST_USER=album@example.jp
EMAIL_HOST_PASSWORD=（メールアカウントのパスワード）
EMAIL_USE_TLS=True
EMAIL_USE_SSL=False
DEFAULT_FROM_EMAIL=album@example.jp
```

ポート 465（SSL）を使う場合は、`EMAIL_PORT=465`、`EMAIL_USE_TLS=False`、`EMAIL_USE_SSL=True` にします。

## 7. イメージを作る

MediaCMS の公式イメージに、HEIC の読み込み部品を足したイメージを作ります（数分かかります）。

```bash
docker compose build
```

## 8. 起動する

**DNS が反映済み（手順3）であることを確認してから**起動します。

```bash
docker compose up -d
docker compose logs -f migrations
```

`動画の変換上限 720p` と `RUNNING COLLECTSTATIC` が出て止まれば、初期設定は完了です（`Ctrl+C` でログの表示を抜けます）。

証明書の取得状況は次のコマンドで確かめます。1〜2分で取得されます。

```bash
docker compose logs acme-companion | tail -20
```

ブラウザで `https://album.example.jp` を開き、トップページが表示されれば公開完了です。

## 9. 最初にやる設定（ブラウザで）

1. 右上の SIGN IN から、`.env` の管理者でログインする
2. 管理画面 `https://album.example.jp/admin/` を開く
   - **Categories**：イベントを作る（例：`夏祭り2026`）
   - 撮影場所や撮影日時を直すときは、「撮影場所・日時」を開く
3. 自分のアカウントで写真を1枚投稿し、次の点を確認する
   - サムネイルが正しい向きで表示される
   - `/map` と `/timeline` に出てくる
   - 写真をダウンロードしたファイルに、位置情報が残っていない
4. 承認制（`OMOIDE_REQUIRE_REVIEW=True`）を確かめる
   - 管理者・編集者の投稿は確認を省いてすぐ公開されるので、**一般の会員のアカウント**で投稿して試す
   - 投稿した写真は、確認するまで公開されない（一覧に出ない）
   - 確認待ちの知らせが、`ADMIN_EMAIL` のアドレスにメールで届く。**`EMAIL_HOST` などのメール送信の設定が空だと届かない**ので、そのときは `/review` を定期的に開いて確認する
   - `https://album.example.jp/review` で公開にすると、一覧に出るようになる

## 10. バックアップを設定する（Backblaze B2）

1. Backblaze B2 で**非公開（Private）のバケット**を作る（例：`omoide-album-backup`）
2. **Application Key** を、そのバケット専用で作る。表示される `keyID` と `applicationKey` を控える
3. サーバーで rclone を入れて、送り先を登録する

```bash
apt -y install rclone
# keyID と applicationKey は、聞かれたら貼り付ける（画面にもコマンドの履歴にも残らない）
read -rp 'keyID: ' B2_ID; read -rsp 'applicationKey: ' B2_KEY; echo
rclone config create b2 b2 account "$B2_ID" key "$B2_KEY" >/dev/null
unset B2_ID B2_KEY
rclone lsd b2:    # バケットが表示されれば OK
```

4. `.env` に送り先を書く

```
BACKUP_REMOTE=b2:omoide-album-backup
```

5. 一度、手動で実行する

```bash
/opt/omoide-album/deploy/omoide/backup.sh
```

6. 毎日 3:15 に自動で実行する

```bash
(crontab -l 2>/dev/null; echo '15 3 * * * /opt/omoide-album/deploy/omoide/backup.sh >> /var/log/omoide-backup.log 2>&1') | crontab -
```

バックアップされるもの：
- データベース：毎日1つ書き出し、サーバー上では14日分を保管（`BACKUP_KEEP_DAYS`）
- 写真・動画（`media_files/`）：差分だけ送る。サーバーで消えたファイルは、B2 の `deleted/日時/` に退避
- `.env` は送らない：パスワード管理ツールに控えておく

## 11. 復元（サーバーが壊れたとき）

1. 新しい VPS で、手順4〜7まで進める。`.env` は控えておいたものを使う
2. 写真・動画とデータベースの書き出しを戻す

```bash
cd /opt/omoide-album
rclone copy b2:omoide-album-backup/media_files media_files
rclone copy b2:omoide-album-backup/db backups
docker compose up -d
./deploy/omoide/restore.sh backups/db-（いちばん新しい日時）.dump
```

3. DNS の A レコードを新しい IP アドレスに変える

## 12. ふだんの運用

| やりたいこと | コマンド（`/opt/omoide-album` で実行） |
|---|---|
| 状態を見る | `docker compose ps` |
| ログを見る | `docker compose logs --tail 100 web`（`celery_worker` は動画変換） |
| メモリ・スワップを見る | `free -h` |
| ディスクを見る | `df -h /` |
| 再起動 | `docker compose restart` |

### 更新（GitHub に新しい変更を入れたとき）

```bash
cd /opt/omoide-album
git pull
docker pull mediacms/mediacms:latest
docker compose build
docker compose up -d
```

## 13. 4GB プランに上げるとき

次のどれかが起きたら上げる目安です。
- 動画の変換待ちが気になる
- `free -h` でスワップをいつも使っている
- ディスクの使用率が 70% を超えた

1. KAGOYA のコントロールパネルでプランを変更する（データと IP アドレスが残るかを事前に確認）
2. `.env` を変更する

```
OMOIDE_MAX_RESOLUTION=1080
OMOIDE_CELERY_SHORT_CONCURRENCY=4
OMOIDE_CELERY_LONG_CONCURRENCY=2
```

3. `docker compose up -d` で反映する

## 困ったとき

| 症状 | 確認すること |
|---|---|
| `https://` で開けない | DNS が反映されているか（`nslookup`）。`docker compose logs acme-companion` |
| ログインできない（403） | `.env` の `DOMAIN` と、ブラウザで開いているアドレスが同じか |
| 動画がいつまでも「変換中」 | `docker compose logs --tail 100 celery_worker`。`free -h` でメモリ不足になっていないか |
| メールが届かない | `.env` の `EMAIL_*`。`docker compose logs celery_worker` でエラーが出ていないか |
| 投稿が非公開になった | 位置情報を消せない形式の可能性。`docker compose logs web | grep omoide` |
