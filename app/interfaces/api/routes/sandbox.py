"""沙箱管理路由。

提供 Docker 沙箱状态、资源使用、配置管理等 API。
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.config import get_settings
from app.logging_config import get_logger

logger = get_logger(__name__)
router = APIRouter()


@router.get("/status", summary="沙箱状态")
async def sandbox_status():
    """获取沙箱运行状态和资源使用情况。"""
    settings = get_settings()

    # 尝试获取真实的 Docker 状态
    docker_available = False
    containers: list[dict] = []

    try:
        import docker
        client = docker.from_env()
        client.ping()
        docker_available = True

        # 获取 yunxuan 相关容器
        for c in client.containers.list(all=True, limit=10):
            if "yunxuan" in c.name or c.name.startswith("sandbox-"):
                containers.append({
                    "id": c.short_id,
                    "name": c.name,
                    "status": c.status,
                    "image": c.image.tags[0] if c.image.tags else "",
                })
    except Exception as e:
        logger.warning(f"Docker 不可用: {e}")

    return {
        "enabled": settings.sandbox.enabled,
        "runtime": settings.sandbox.runtime,
        "docker_available": docker_available,
        "config": {
            "image": settings.sandbox.image,
            "cpu_limit": settings.sandbox.cpu_limit,
            "memory_limit_mb": settings.sandbox.memory_limit_mb,
            "timeout_seconds": settings.sandbox.timeout_seconds,
            "network_enabled": settings.sandbox.network_enabled,
            "network_allowlist": settings.sandbox.network_allowlist,
        },
        "active_containers": containers,
    }


@router.get("/config", summary="沙箱配置")
async def sandbox_config():
    """获取沙箱配置。"""
    settings = get_settings()
    return {
        "enabled": settings.sandbox.enabled,
        "runtime": settings.sandbox.runtime,
        "image": settings.sandbox.image,
        "cpu_limit": settings.sandbox.cpu_limit,
        "memory_limit_mb": settings.sandbox.memory_limit_mb,
        "timeout_seconds": settings.sandbox.timeout_seconds,
        "network_enabled": settings.sandbox.network_enabled,
        "network_allowlist": settings.sandbox.network_allowlist,
    }


@router.put("/config", summary="更新沙箱配置")
async def update_sandbox_config(
    cpu_limit: float | None = None,
    memory_limit_mb: int | None = None,
    timeout_seconds: int | None = None,
    network_enabled: bool | None = None,
):
    """更新沙箱资源配置（运行时生效，重启后恢复 config.yaml 配置）。"""
    settings = get_settings()

    if cpu_limit is not None:
        settings.sandbox.cpu_limit = cpu_limit
    if memory_limit_mb is not None:
        settings.sandbox.memory_limit_mb = memory_limit_mb
    if timeout_seconds is not None:
        settings.sandbox.timeout_seconds = timeout_seconds
    if network_enabled is not None:
        settings.sandbox.network_enabled = network_enabled

    return {"message": "沙箱配置已更新", "config": {
        "cpu_limit": settings.sandbox.cpu_limit,
        "memory_limit_mb": settings.sandbox.memory_limit_mb,
        "timeout_seconds": settings.sandbox.timeout_seconds,
        "network_enabled": settings.sandbox.network_enabled,
    }}


@router.post("/test", summary="测试沙箱")
async def test_sandbox():
    """测试沙箱是否可用（运行一个简单命令）。"""
    settings = get_settings()

    if not settings.sandbox.enabled:
        raise HTTPException(status_code=400, detail="沙箱未启用")

    try:
        import docker
        client = docker.from_env()
        client.ping()

        # 运行一个简单的测试容器
        result = client.containers.run(
            settings.sandbox.image,
            "echo 'sandbox test passed'",
            remove=True,
            mem_limit=f"{settings.sandbox.memory_limit_mb}m",
            cpu_period=100000,
            cpu_quota=int(settings.sandbox.cpu_limit * 100000),
        )

        return {
            "success": True,
            "output": result.decode("utf-8").strip(),
            "message": "沙箱测试通过",
        }
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "message": "沙箱测试失败",
        }
