"""Custom dev settings for Kiwi TCMS on M2 Mac."""

import os
import sys

# Add the kiwi source to path
sys.path.insert(0, "/Users/liangchang/Code/Yunxuan_ai_engineering/.kiwi-src")

# Import devel settings
from tcms.settings.devel import *  # noqa: F401,F403

# Fix staticfiles storage
STATICFILES_STORAGE = "django.contrib.staticfiles.storage.StaticFilesStorage"

ALLOWED_HOSTS = ["*"]

CSRF_TRUSTED_ORIGINS = [
    "http://localhost:8080",
    "http://127.0.0.1:8080",
]
