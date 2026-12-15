#!/usr/bin/env python
"""Kiwi TCMS 初始化脚本 —— 创建默认产品/版本/构建/分类。

首次部署 Kiwi TCMS 后运行，创建基础数据供测试管理模块使用。

用法:
    python scripts/kiwi_init.py

环境变量（可选，覆盖默认值）:
    KIWI_URL        Kiwi TCMS 地址 (默认: http://localhost:8080)
    KIWI_USERNAME   用户名 (默认: admin)
    KIWI_PASSWORD   密码 (默认: admin)
"""

from __future__ import annotations

import os
import sys

# 直接复用项目内的 KiwiTCMSClient
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.test_management.kiwi_client import KiwiTCMSClient, KiwiTCMSError
from app.config import KiwiConfig

# ---------- 配置 ----------

KIWI_URL = os.environ.get("KIWI_URL", "http://localhost:8080")
KIWI_USERNAME = os.environ.get("KIWI_USERNAME", "admin")
KIWI_PASSWORD = os.environ.get("KIWI_PASSWORD", "admin")

DEFAULT_PRODUCT = "Yunxuan AI Platform"
DEFAULT_CLASSIFICATION = "General"
DEFAULT_VERSION = "0.1.0"
DEFAULT_BUILD = "build-001"
DEFAULT_CATEGORY = "General"


# ---------- 初始化逻辑 ----------

def init_kiwi() -> None:
    print(f"连接 Kiwi TCMS: {KIWI_URL} ...")

    config = KiwiConfig(
        url=KIWI_URL,
        username=KIWI_USERNAME,
        password=KIWI_PASSWORD,
        use_ssl=KIWI_URL.startswith("https://"),
    )
    client = KiwiTCMSClient(config)

    # 1. 验证连接
    try:
        products = client.filter_products()
        print("✅ 认证成功")
    except KiwiTCMSError as e:
        print(f"❌ 认证失败: {e}")
        sys.exit(1)

    classification_id: int | None = None
    product_id: int | None = None
    version_id: int | None = None
    build_id: int | None = None
    category_id: int | None = None

    # 2. 检查/创建产品分类（Product 创建的必填字段）
    try:
        classifications = client.call("Classification.filter", {"name": DEFAULT_CLASSIFICATION})
        if classifications:
            classification_id = classifications[0]["id"]
            print(f"ℹ️  产品分类已存在: {DEFAULT_CLASSIFICATION} (id={classification_id})")
        else:
            cls = client.call("Classification.create", {
                "name": DEFAULT_CLASSIFICATION,
                "description": "通用产品分类",
            })
            classification_id = cls["id"]
            print(f"✅ 创建产品分类: {DEFAULT_CLASSIFICATION} (id={classification_id})")
    except Exception as e:
        print(f"⚠️  产品分类操作失败（部分 Kiwi 版本无 Classification RPC）: {e}")
        classification_id = 1

    # 3. 检查产品是否存在
    existing = [p for p in products if p.get("name") == DEFAULT_PRODUCT]
    if existing:
        product_id = existing[0]["id"]
        print(f"ℹ️  产品已存在: {DEFAULT_PRODUCT} (id={product_id})")
    else:
        product = client.create_product({
            "name": DEFAULT_PRODUCT,
            "classification": classification_id,
        })
        product_id = product["id"]
        print(f"✅ 创建产品: {DEFAULT_PRODUCT} (id={product_id})")

    # 4. 检查/创建版本
    versions = client.filter_versions({"product": product_id, "value": DEFAULT_VERSION})
    if versions:
        version_id = versions[0]["id"]
        print(f"ℹ️  版本已存在: {DEFAULT_VERSION} (id={version_id})")
    else:
        version = client.create_version({"product": product_id, "value": DEFAULT_VERSION})
        version_id = version["id"]
        print(f"✅ 创建版本: {DEFAULT_VERSION} (id={version_id})")

    # 5. 检查/创建构建
    builds = client.filter_builds({"version": version_id, "name": DEFAULT_BUILD})
    if builds:
        build_id = builds[0]["id"]
        print(f"ℹ️  构建已存在: {DEFAULT_BUILD} (id={build_id})")
    else:
        build = client.create_build({
            "product": product_id,
            "name": DEFAULT_BUILD,
            "version": version_id,
        })
        build_id = build["id"]
        print(f"✅ 创建构建: {DEFAULT_BUILD} (id={build_id})")

    # 6. 检查/创建分类
    categories = client.filter_categories({"product": product_id, "name": DEFAULT_CATEGORY})
    if categories:
        category_id = categories[0]["id"]
        print(f"ℹ️  分类已存在: {DEFAULT_CATEGORY} (id={category_id})")
    else:
        category = client.create_category({
            "product": product_id,
            "name": DEFAULT_CATEGORY,
        })
        category_id = category["id"]
        print(f"✅ 创建分类: {DEFAULT_CATEGORY} (id={category_id})")

    # 7. 检查/创建测试计划类型
    try:
        plan_types = client.call("PlanType.filter", {"name": "Regression"})
        if not plan_types:
            client.call("PlanType.create", {"name": "Regression", "description": "回归测试"})
            print("✅ 创建计划类型: Regression")
        else:
            print("ℹ️  计划类型 Regression 已存在")
    except Exception:
        print("ℹ️  计划类型 Regression 可能已存在或无需创建")

    # 输出汇总
    print("\n🎉 Kiwi TCMS 初始化完成！")
    print(f"   产品: {DEFAULT_PRODUCT} (id={product_id})")
    print(f"   版本: {DEFAULT_VERSION} (id={version_id})")
    print(f"   构建: {DEFAULT_BUILD} (id={build_id})")
    print(f"   分类: {DEFAULT_CATEGORY} (id={category_id})")
    print(f"\n   请将以下 ID 配置到 config.yaml 或环境变量中。")


if __name__ == "__main__":
    init_kiwi()
