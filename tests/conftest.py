"""测试根配置。"""

import pytest

# 忽略模型类名以 "Test" 开头导致的 collection warning
pytest_plugins = []


def pytest_configure(config):
    """测试配置钩子。"""
    pass
