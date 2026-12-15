# Kiwi TCMS 自定义 Django Settings（M2 Mac 本地运行）
#
# 使用方法: DJANGO_SETTINGS_MODULE=settings python -m django runserver 8080
# 从项目根目录启动，settings.py 在 docker/kiwi/ 下

import sys
import os

# 确保当前目录在路径中
sys.path.insert(0, os.path.dirname(__file__))

# 导入 Kiwi TCMS 生产配置
from tcms.settings.product import *  # noqa: F401,F403

# ===== 本地覆盖 =====

DEBUG = True

# PostgreSQL 数据库（Docker 容器）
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

ALLOWED_HOSTS = ["*"]

CSRF_TRUSTED_ORIGINS = [
    "http://localhost:8080",
    "http://127.0.0.1:8080",
]

# 静态文件（开发模式用 Django 自带服务）
STATICFILES_STORAGE = "django.contrib.staticfiles.storage.StaticFilesStorage"

# 上传文件目录
import pathlib
_kiwi_dir = pathlib.Path(__file__).parent
MEDIA_ROOT = str(_kiwi_dir / "uploads")
pathlib.Path(MEDIA_ROOT).mkdir(parents=True, exist_ok=True)

# 日志级别（如果存在 django logger 才设置）
if "loggers" in LOGGING and "django" in LOGGING["loggers"]:  # noqa: F405
    LOGGING["loggers"]["django"]["level"] = "INFO"  # noqa: F405
