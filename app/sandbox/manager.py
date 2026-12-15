"""Sandbox 管理器 —— 基于 Docker 的隔离执行环境。

支持两种模式：
- docker: 真实 Docker 容器隔离（生产环境）
- local: 本地进程执行（开发/测试环境）

安全约束：
- CPU 限制
- 内存限制
- 超时限制
- 网络控制（默认禁用）
- 文件系统隔离
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from app.config import SandboxConfig, get_settings
from app.exceptions import SandboxError
from app.logging_config import get_logger
from app.models.base import PlatformBaseModel

logger = get_logger(__name__)


class SandboxExecutionResult(PlatformBaseModel):
    """沙箱执行结果。"""
    success: bool
    stdout: str = ""
    stderr: str = ""
    exit_code: int = -1
    execution_time_ms: float = 0.0
    timeout: bool = False
    output_truncated: bool = False


class SandboxManager:
    """沙箱管理器。

    提供安全的代码执行环境。
    """

    def __init__(self, config: SandboxConfig | None = None) -> None:
        self._config = config or get_settings().sandbox
        self._docker_client = None

    def _get_docker_client(self):
        """懒加载 Docker 客户端。"""
        if self._docker_client is not None:
            return self._docker_client
        try:
            import docker
            self._docker_client = docker.from_env()
            return self._docker_client
        except ImportError as e:
            raise SandboxError("docker 包未安装") from e
        except Exception as e:
            raise SandboxError(f"无法连接 Docker: {e}") from e

    # ---- 公开 API ----

    def execute_python(
        self,
        code: str,
        *,
        timeout_seconds: int | None = None,
        memory_limit_mb: int | None = None,
        cpu_limit: float | None = None,
        network_enabled: bool | None = None,
        files: dict[str, str] | None = None,
    ) -> SandboxExecutionResult:
        """执行 Python 代码。

        Args:
            code: Python 代码字符串
            timeout_seconds: 超时时间（秒），默认使用配置值
            memory_limit_mb: 内存限制（MB）
            cpu_limit: CPU 限制（核数）
            network_enabled: 是否启用网络
            files: 预写入沙箱的文件 {path: content}

        Returns:
            SandboxExecutionResult
        """
        if not self._config.enabled:
            raise SandboxError("沙箱未启用")

        timeout = timeout_seconds or self._config.timeout_seconds

        if self._config.runtime == "docker":
            return self._execute_docker(
                code=code,
                language="python",
                timeout=timeout,
                memory_limit_mb=memory_limit_mb or self._config.memory_limit_mb,
                cpu_limit=cpu_limit or self._config.cpu_limit,
                network_enabled=network_enabled if network_enabled is not None else self._config.network_enabled,
                files=files,
            )
        else:
            return self._execute_local(
                code=code,
                language="python",
                timeout=timeout,
                files=files,
            )

    def execute_command(
        self,
        command: str,
        *,
        timeout_seconds: int | None = None,
        workdir: str | None = None,
    ) -> SandboxExecutionResult:
        """执行 Shell 命令（仅在 local 模式下受限使用）。

        注意：生产环境下 Shell 命令必须在 Docker 沙箱中执行。
        """
        if not self._config.enabled:
            raise SandboxError("沙箱未启用")

        timeout = timeout_seconds or self._config.timeout_seconds

        if self._config.runtime == "docker":
            # Docker 模式下在容器内执行
            return self._execute_docker(
                code=command,
                language="shell",
                timeout=timeout,
                memory_limit_mb=self._config.memory_limit_mb,
                cpu_limit=self._config.cpu_limit,
                network_enabled=self._config.network_enabled,
            )
        else:
            return self._execute_local(
                code=command,
                language="shell",
                timeout=timeout,
                workdir=workdir,
            )

    # ---- Docker 执行 ----

    def _execute_docker(
        self,
        code: str,
        language: str,
        timeout: int,
        memory_limit_mb: int,
        cpu_limit: float,
        network_enabled: bool,
        files: dict[str, str] | None = None,
    ) -> SandboxExecutionResult:
        """在 Docker 容器中执行代码。"""
        client = self._get_docker_client()
        start = time.time()

        # 创建临时目录用于挂载
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)

            # 写入代码文件
            if language == "python":
                code_file = tmp_path / "main.py"
                code_file.write_text(code, encoding="utf-8")
                cmd = ["python", "/sandbox/main.py"]
            else:
                code_file = tmp_path / "run.sh"
                code_file.write_text(code, encoding="utf-8")
                cmd = ["bash", "/sandbox/run.sh"]

            # 写入预定义文件
            if files:
                for fpath, fcontent in files.items():
                    full_path = tmp_path / fpath
                    full_path.parent.mkdir(parents=True, exist_ok=True)
                    full_path.write_text(fcontent, encoding="utf-8")

            # 容器配置
            container_kwargs: dict[str, Any] = {
                "image": self._config.image,
                "command": cmd,
                "volumes": {str(tmp_path): {"bind": "/sandbox", "mode": "rw"}},
                "working_dir": "/sandbox",
                "detach": True,
                "mem_limit": f"{memory_limit_mb}m",
                "nano_cpus": int(cpu_limit * 1e9),
                "network_disabled": not network_enabled,
                "read_only": False,
                "pids_limit": 50,
            }

            container = None
            timeout_flag = False
            try:
                container = client.containers.run(**container_kwargs)

                # 等待完成或超时
                try:
                    result = container.wait(timeout=timeout)
                    exit_code = result.get("StatusCode", -1)
                except Exception:
                    timeout_flag = True
                    container.stop(timeout=1)
                    exit_code = -1

                stdout = container.logs(stdout=True, stderr=False).decode("utf-8", errors="replace")
                stderr = container.logs(stdout=False, stderr=True).decode("utf-8", errors="replace")

            except Exception as e:
                return SandboxExecutionResult(
                    success=False,
                    stderr=f"Docker 执行错误: {e}",
                    exit_code=-1,
                    execution_time_ms=round((time.time() - start) * 1000, 2),
                )
            finally:
                if container:
                    try:
                        container.remove(force=True)
                    except Exception:
                        pass

            elapsed = round((time.time() - start) * 1000, 2)

            # 截断过长输出
            truncated = False
            max_output = 100 * 1024  # 100KB
            if len(stdout) > max_output:
                stdout = stdout[:max_output] + "\n... [output truncated]"
                truncated = True
            if len(stderr) > max_output:
                stderr = stderr[:max_output] + "\n... [output truncated]"
                truncated = True

            return SandboxExecutionResult(
                success=exit_code == 0 and not timeout_flag,
                stdout=stdout,
                stderr=stderr,
                exit_code=exit_code,
                execution_time_ms=elapsed,
                timeout=timeout_flag,
                output_truncated=truncated,
            )

    # ---- Local 执行（开发模式） ----

    def _execute_local(
        self,
        code: str,
        language: str,
        timeout: int,
        files: dict[str, str] | None = None,
        workdir: str | None = None,
    ) -> SandboxExecutionResult:
        """本地进程执行（开发/测试用，无真正隔离）。"""
        start = time.time()

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)

            # 写入预定义文件
            if files:
                for fpath, fcontent in files.items():
                    full_path = tmp_path / fpath
                    full_path.parent.mkdir(parents=True, exist_ok=True)
                    full_path.write_text(fcontent, encoding="utf-8")

            cwd = workdir or str(tmp_path)

            try:
                if language == "python":
                    proc = subprocess.run(
                        ["python", "-c", code],
                        capture_output=True,
                        text=True,
                        timeout=timeout,
                        cwd=cwd,
                        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
                    )
                else:
                    proc = subprocess.run(
                        code,
                        shell=True,
                        capture_output=True,
                        text=True,
                        timeout=timeout,
                        cwd=cwd,
                    )

                elapsed = round((time.time() - start) * 1000, 2)
                return SandboxExecutionResult(
                    success=proc.returncode == 0,
                    stdout=proc.stdout,
                    stderr=proc.stderr,
                    exit_code=proc.returncode,
                    execution_time_ms=elapsed,
                    timeout=False,
                )

            except subprocess.TimeoutExpired as e:
                elapsed = round((time.time() - start) * 1000, 2)
                return SandboxExecutionResult(
                    success=False,
                    stdout=e.stdout or "",
                    stderr=f"Timeout after {timeout}s",
                    exit_code=-1,
                    execution_time_ms=elapsed,
                    timeout=True,
                )
            except Exception as e:
                elapsed = round((time.time() - start) * 1000, 2)
                return SandboxExecutionResult(
                    success=False,
                    stderr=f"Execution error: {e}",
                    exit_code=-1,
                    execution_time_ms=elapsed,
                )

    # ---- 资源清理 ----

    def cleanup(self) -> None:
        """清理资源。"""
        if self._docker_client:
            try:
                self._docker_client.close()
            except Exception:
                pass
            self._docker_client = None


# 全局单例
_instance: SandboxManager | None = None


def get_sandbox_manager() -> SandboxManager:
    """获取全局 SandboxManager 单例。"""
    global _instance
    if _instance is None:
        _instance = SandboxManager()
    return _instance
