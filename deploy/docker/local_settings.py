import os

FRONTEND_HOST = os.getenv('FRONTEND_HOST', 'http://localhost')
PORTAL_NAME = os.getenv('PORTAL_NAME', 'MediaCMS')
REDIS_LOCATION = os.getenv('REDIS_LOCATION', 'redis://redis:6379/1')

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv('POSTGRES_NAME', 'mediacms'),
        "HOST": os.getenv('POSTGRES_HOST', 'db'),
        "PORT": os.getenv('POSTGRES_PORT', '5432'),
        "USER": os.getenv('POSTGRES_USER', 'mediacms'),
        "PASSWORD": os.getenv('POSTGRES_PASSWORD', 'mediacms'),
        "OPTIONS": {
            "pool": {
                "min_size": 2,
                "max_size": 8,
                "timeout": 10,
                "max_lifetime": 30 * 60,
                "max_idle": 10 * 60,
            }
        },
    }
}

CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": REDIS_LOCATION,
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
        },
    }
}

# CELERY STUFF
BROKER_URL = REDIS_LOCATION
CELERY_RESULT_BACKEND = BROKER_URL

MP4HLS_COMMAND = "/home/mediacms.io/bento4/bin/mp4hls"

DEBUG = os.getenv('DEBUG', 'False') == 'True'

# gunicorn sits behind nginx on 127.0.0.1
TRUSTED_PROXIES = ["127.0.0.1"]

# 思い出アルバム: 日本時間で表示する
TIME_ZONE = os.getenv('TIME_ZONE', 'Asia/Tokyo')

# 思い出アルバム: 承認制。投稿は管理者が確認してから公開する（False にすると、すぐ公開する）
MEDIA_IS_REVIEWED = os.getenv('OMOIDE_REQUIRE_REVIEW', 'True').strip().lower() in ('false', '0', 'no')
# 利用規約に出す運営者の名前（空なら「このサイトの運営者」とだけ書く）
OMOIDE_OPERATOR_NAME = os.getenv('OMOIDE_OPERATOR_NAME', '')

# ---- 思い出アルバム: 本番用の設定（すべて環境変数 / .env から） ----
PORTAL_NAME = os.getenv('PORTAL_NAME', PORTAL_NAME)

# HTTPS の中継（nginx-proxy）の後ろで動かすための設定。
# これが無いと、ログインなどの送信が CSRF チェックで拒否される。
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
CSRF_TRUSTED_ORIGINS = [FRONTEND_HOST] if FRONTEND_HOST.startswith('https://') else []
if FRONTEND_HOST.startswith('https://'):
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

# メール送信（登録確認・パスワード再設定・管理者への通知）。CoreServer などの SMTP を使う
if os.getenv('EMAIL_HOST'):
    EMAIL_HOST = os.getenv('EMAIL_HOST')
    EMAIL_PORT = int(os.getenv('EMAIL_PORT', '587'))
    EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '')
    EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '')
    EMAIL_USE_TLS = os.getenv('EMAIL_USE_TLS', 'True') == 'True'
    EMAIL_USE_SSL = os.getenv('EMAIL_USE_SSL', 'False') == 'True'
    DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL', EMAIL_HOST_USER)
    SERVER_EMAIL = DEFAULT_FROM_EMAIL
    ADMIN_EMAIL_LIST = [a.strip() for a in os.getenv('ADMIN_EMAIL_LIST', DEFAULT_FROM_EMAIL).split(',') if a.strip()]
