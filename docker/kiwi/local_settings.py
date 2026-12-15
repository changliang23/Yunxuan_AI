# Kiwi TCMS 本地配置（M2 Mac 开发环境）
# 此文件会被 tcms/settings/product.py 自动导入覆盖

import os

# 开启调试模式
DEBUG = True

# 数据库：PostgreSQL（Docker 容器）
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("KIWI_DB_NAME", "kiwi"),
        "USER": os.environ.get("KIWI_DB_USER", "kiwi"),
        "PASSWORD": os.environ.get("KIWI_DB_PASSWORD", "kiwi"),
        "HOST": os.environ.get("KIWI_DB_HOST", "127.0.0.1"),
        "PORT": os.environ.get("KIWI_DB_PORT", "5432"),
    }
}

# 允许所有主机
ALLOWED_HOSTS = ["*"]

# 静态文件目录（开发模式下 Django 自动服务）
STATICFILES_STORAGE = "django.contrib.staticfiles.storage.StaticFilesStorage"

# CSRF 放宽（本地开发）
CSRF_TRUSTED_ORIGINS = [
    "http://localhost:8080",
    "http://127.0.0.1:8080",
]

# 文件上传目录
import pathlib
MEDIA_ROOT = str(pathlib.Path(__file__).parent / "uploads")
pathlib.Path(MEDIA_ROOT).mkdir(parents=True, exist_ok=True)
