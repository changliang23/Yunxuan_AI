"""测试管理路由。

提供 Kiwi TCMS 等测试管理工具的浏览 API：产品、分类、用例、计划、执行等。
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.logging_config import get_logger

logger = get_logger(__name__)
router = APIRouter()


def _get_test_manager():
    """获取测试管理器实例。"""
    from app.test_management import get_test_manager
    tm = get_test_manager()
    if not tm.enabled:
        raise HTTPException(status_code=400, detail="测试管理未启用，请先配置 Kiwi TCMS")
    return tm


@router.get("/products", summary="产品列表")
async def list_products():
    """获取测试管理中的所有产品。"""
    tm = _get_test_manager()
    try:
        products = tm.list_products()
        return {
            "products": [
                {
                    "id": p.id if hasattr(p, 'id') else p.get('id'),
                    "name": p.name if hasattr(p, 'name') else p.get('name'),
                    "description": p.description if hasattr(p, 'description') else p.get('description', ''),
                }
                for p in products
            ],
            "total": len(products),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"获取产品列表失败: {e}")


@router.get("/categories", summary="分类列表")
async def list_categories(product_id: int = Query(0, description="产品 ID")):
    """获取指定产品的测试用例分类。"""
    tm = _get_test_manager()
    try:
        categories = tm.list_categories(product_id)
        return {
            "categories": [
                {
                    "id": c.id if hasattr(c, 'id') else c.get('id'),
                    "name": c.name if hasattr(c, 'name') else c.get('name'),
                    "description": c.description if hasattr(c, 'description') else c.get('description', ''),
                }
                for c in categories
            ],
            "total": len(categories),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"获取分类列表失败: {e}")


@router.get("/cases", summary="测试用例搜索")
async def search_test_cases(
    product_id: int = Query(0, description="产品 ID"),
    category_id: int = Query(0, description="分类 ID"),
    keyword: str = Query("", description="关键词"),
    page: int = Query(1, description="页码"),
    page_size: int = Query(20, description="每页数量", ge=1, le=100),
):
    """搜索测试用例。"""
    tm = _get_test_manager()
    try:
        query: dict = {}
        if product_id:
            query["product"] = product_id
        if category_id:
            query["category"] = category_id
        if keyword:
            query["summary__icontains"] = keyword

        cases = tm.search_cases(query)
        total = len(cases)
        start = (page - 1) * page_size
        end = start + page_size
        paged = cases[start:end]

        return {
            "items": [
                {
                    "id": c.id if hasattr(c, 'id') else c.get('id'),
                    "summary": c.summary if hasattr(c, 'summary') else c.get('summary'),
                    "priority": c.priority.value if hasattr(c, 'priority') and hasattr(c.priority, 'value') else str(c.get('priority', '')),
                    "status": c.status.value if hasattr(c, 'status') and hasattr(c.status, 'value') else str(c.get('status', '')),
                    "category": c.category_name if hasattr(c, 'category_name') else c.get('category_name', ''),
                    "product": c.product_name if hasattr(c, 'product_name') else c.get('product_name', ''),
                    "author": c.author if hasattr(c, 'author') else c.get('author', ''),
                }
                for c in paged
            ],
            "total": total,
            "page": page,
            "page_size": page_size,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"搜索测试用例失败: {e}")


@router.get("/plans", summary="测试计划列表")
async def list_test_plans(
    product_id: int = Query(0, description="产品 ID"),
    page: int = Query(1, description="页码"),
    page_size: int = Query(20, description="每页数量"),
):
    """获取测试计划列表。"""
    tm = _get_test_manager()
    try:
        # 使用 TestManager.search_plans
        try:
            query = {"product_id": product_id} if product_id else {}
            plans = tm.search_plans(query)
        except Exception:
            plans = []

        total = len(plans)
        start = (page - 1) * page_size
        end = start + page_size
        paged = plans[start:end]

        return {
            "items": [
                {
                    "id": p.id if hasattr(p, 'id') else p.get('id'),
                    "name": p.name if hasattr(p, 'name') else p.get('name'),
                    "product_id": p.product_id if hasattr(p, 'product_id') else p.get('product_id'),
                    "product_version": p.product_version if hasattr(p, 'product_version') else p.get('product_version', ''),
                    "type": p.type if hasattr(p, 'type') else p.get('type', ''),
                }
                for p in paged
            ],
            "total": total,
            "page": page,
            "page_size": page_size,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"获取测试计划失败: {e}")


@router.get("/runs", summary="测试运行列表")
async def list_test_runs(
    plan_id: int = Query(0, description="测试计划 ID"),
    page: int = Query(1, description="页码"),
    page_size: int = Query(20, description="每页数量"),
):
    """获取测试运行列表。"""
    tm = _get_test_manager()
    try:
        try:
            query = {"plan_id": plan_id} if plan_id else {}
            runs = tm.search_runs(query)
        except Exception:
            runs = []

        total = len(runs)
        start = (page - 1) * page_size
        end = start + page_size
        paged = runs[start:end]

        return {
            "items": [
                {
                    "id": r.id if hasattr(r, 'id') else r.get('id'),
                    "summary": r.summary if hasattr(r, 'summary') else r.get('summary'),
                    "plan_id": r.plan_id if hasattr(r, 'plan_id') else r.get('plan_id'),
                    "build": r.build if hasattr(r, 'build') else r.get('build', ''),
                    "status": r.status if hasattr(r, 'status') else r.get('status', ''),
                }
                for r in paged
            ],
            "total": total,
            "page": page,
            "page_size": page_size,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"获取测试运行失败: {e}")


@router.get("/status", summary="测试管理连接状态")
async def test_management_status():
    """检查测试管理服务连接状态。"""
    try:
        from app.test_management import get_test_manager
        from app.config import get_settings
        tm = get_test_manager()
        url = ""
        try:
            url = get_settings().test_management.kiwi.url
        except Exception:
            url = ""
        if not tm.enabled:
            return {
                "enabled": False,
                "provider": tm.provider if hasattr(tm, 'provider') else 'unknown',
                "connected": False,
                "url": url,
                "message": "测试管理未启用",
            }
        products = tm.list_products()
        return {
            "enabled": True,
            "provider": tm.provider if hasattr(tm, 'provider') else 'unknown',
            "connected": True,
            "url": url,
            "product_count": len(products),
            "message": f"连接正常，共 {len(products)} 个产品",
        }
    except Exception as e:
        return {
            "enabled": False,
            "provider": "unknown",
            "connected": False,
            "url": "",
            "message": str(e),
        }
