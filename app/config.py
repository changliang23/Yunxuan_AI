"""Yunxuan AI Engineering Platform 配置管理。

结合 Pydantic Settings + YAML + 环境变量，支持嵌套配置。
配置加载优先级：config.yaml < .env < 系统环境变量
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import yaml
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _expand_env_vars(value: Any) -> Any:
    """递归展开字符串中的 ${VAR} 和 ${VAR:-default}。"""
    if isinstance(value, str):
        def repl(match: re.Match) -> str:
            key = match.group("key")
            default = match.group("default")
            return os.getenv(key, default if default is not None else "")
        return re.sub(
            r"\$\{(?P<key>[A-Za-z_][A-Za-z0-9_]*)(:-(?P<default>[^}]*))?\}",
            repl,
            value,
        )
    if isinstance(value, dict):
        return {k: _expand_env_vars(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand_env_vars(v) for v in value]
    return value


def load_yaml_config(path: str | Path = _PROJECT_ROOT / "config.yaml") -> dict[str, Any]:
    """从 YAML 文件加载配置，并展开环境变量。"""
    path = Path(path)
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    return _expand_env_vars(raw)


# ============================================================
#  配置类
# ============================================================

class LLMConfig(BaseSettings):
    """LLM 配置。"""
    model_config = SettingsConfigDict(extra="ignore")

    provider: str = "openai_compatible"
    base_url: str = ""
    api_key: str = ""
    model: str = "gpt-4o-mini"
    temperature: float = 0.3
    max_tokens: int = 4096


class EmbeddingConfig(BaseSettings):
    """Embedding 配置。"""
    model_config = SettingsConfigDict(extra="ignore")

    provider: str = "openai_compatible"
    base_url: str = ""
    api_key: str = ""
    model: str = "text-embedding-3-small"
    dimension: int = 1536
    # 火山方舟 doubao-embedding-vision-* 多模态模型：走 /embeddings/multimodal
    multimodal: bool = False


class QdrantConfig(BaseSettings):
    """Qdrant 向量数据库配置。"""
    model_config = SettingsConfigDict(extra="ignore")

    mode: str = "local"  # local | remote
    path: str = "./data/qdrant"
    url: str = ""
    api_key: str = ""
    collection: str = "context_store"
    distance: str = "cosine"


class DatabaseConfig(BaseSettings):
    """数据库配置。"""
    model_config = SettingsConfigDict(extra="ignore")

    url: str = "sqlite:///./data/yunxuan_ai.db"
    echo: bool = False


class RedisConfig(BaseSettings):
    """Redis 配置。"""
    model_config = SettingsConfigDict(extra="ignore")

    url: str = "redis://localhost:6379/0"
    enabled: bool = False


class HumanCheckpoints(BaseSettings):
    """人工检查点配置。"""
    model_config = SettingsConfigDict(extra="ignore")

    before_code_complete: bool = True
    before_security_pass: bool = True
    before_git_push: bool = True
    before_production_deploy: bool = True


class PipelineConfig(BaseSettings):
    """流水线配置。"""
    model_config = SettingsConfigDict(extra="ignore")

    docs_dir: str = "./docs"
    workspace_dir: str = "./workspace"
    tests_dir: str = "./tests_generated"
    reports_dir: str = "./reports"
    push_threshold: float = 0.9
    max_fix_iterations: int = 3
    stability_window_size: int = 5
    golden_dataset_path: str = "./data/golden_cases.json"
    golden_delta_tolerance: float = 0.1
    human_checkpoints: HumanCheckpoints = Field(default_factory=HumanCheckpoints)


class GitConfig(BaseSettings):
    """Git 配置。"""
    model_config = SettingsConfigDict(extra="ignore")

    remote_url: str = ""
    token: str = ""
    branch_prefix: str = "ai-generated"


class CIConfig(BaseSettings):
    """CI/CD 配置。"""
    model_config = SettingsConfigDict(extra="ignore")

    platform: str = "github"  # github | gitlab
    workflow_name: str = "yunxuan_ai_deploy.yml"
    trigger_token: str = ""


class SecurityConfig(BaseSettings):
    """安全配置。"""
    model_config = SettingsConfigDict(extra="ignore")

    enabled: bool = True


class SandboxConfig(BaseSettings):
    """沙箱配置。"""
    model_config = SettingsConfigDict(extra="ignore")

    enabled: bool = True
    runtime: str = "docker"  # docker | local
    image: str = "python:3.11-slim"
    cpu_limit: float = 1.0
    memory_limit_mb: int = 512
    timeout_seconds: int = 300
    network_enabled: bool = False
    network_allowlist: list[str] = Field(default_factory=list)


class JiraConfig(BaseSettings):
    """Jira 配置。

    通用 Jira 集成配置，可被多个模块共享（测试管理、任务管理、工作流等）。
    """
    model_config = SettingsConfigDict(extra="ignore")

    # ---- 服务连接 ----
    provider: str = "atlassian_cloud"  # atlassian_cloud | server | datacenter
    base_url: str = ""
    username: str = ""
    api_token: str = ""
    timeout: float = 30.0
    verify_ssl: bool = True
    max_retries: int = 3

    # ---- 项目默认值 ----
    default_project: str = ""
    default_issue_type: str = "Story"
    default_priority: str = "Medium"
    epic_field_name: str = "Epic Name"

    # ---- Issue Type 名称 ----
    # 不同 Jira 实例的 issue type 可能用不同语言/名称
    story_issue_type: str = "Story"
    bug_issue_type: str = "Bug"
    task_issue_type: str = "Task"
    subtask_issue_type: str = "Sub-task"
    epic_issue_type: str = "Epic"

    # ---- 状态流转名称 ----
    # 工作流状态名称（不同 Jira 实例可能不同）
    todo_status: str = "待办"
    in_progress_status: str = "进行中"
    done_status: str = "完成"
    blocked_status: str = "阻塞"

    # 创建后自动流转到的初始状态（留空则不流转，使用 Jira 默认初始状态）
    story_initial_status: str = "待办"
    subtask_initial_status: str = "待办"

    # ---- Bug 相关 ----
    bug_default_priority: str = "High"
    bug_default_labels: list[str] = Field(default_factory=lambda: ["auto-generated", "test-failure"])
    bug_resolve_transition: str = "完成"

    # ---- 任务拆解 ----
    default_story_priority: str = "Medium"
    default_subtask_priority: str = "Medium"
    default_epic_priority: str = "Medium"

    @property
    def project_key(self) -> str:
        """兼容旧字段名 project_key。"""
        return self.default_project


class ConfluenceConfig(BaseSettings):
    """Confluence 配置。

    通用 Confluence 集成配置，可被多个模块共享（需求文档、测试报告、知识库等）。
    """
    model_config = SettingsConfigDict(extra="ignore")

    # ---- 服务连接 ----
    provider: str = "atlassian_cloud"  # atlassian_cloud | server | datacenter
    base_url: str = ""
    username: str = ""
    api_token: str = ""
    timeout: float = 30.0
    context_path: str = "/wiki"  # URL 前缀
    verify_ssl: bool = True  # 是否验证 SSL 证书
    max_retries: int = 3  # 请求失败重试次数

    # ---- 默认值 ----
    default_space: str = ""
    default_parent_page_id: str = ""
    enabled: bool = False

    # ---- 文档配置 ----
    report_title_prefix: str = "[测试报告] "
    requirement_doc_template: str = "default"

    @property
    def space_key(self) -> str:
        """兼容旧字段名 space_key。"""
        return self.default_space


class ZentaoConfig(BaseSettings):
    """禅道 (ZenTao) 配置。

    禅道开源版集成配置，可同时替代 Jira（任务/Bug 管理）和 Confluence（文档管理）。
    适用于禅道 18.x ~ 22.x 开源版。
    """
    model_config = SettingsConfigDict(extra="ignore")

    # ---- 服务连接 ----
    base_url: str = ""
    username: str = ""
    password: str = ""
    timeout: float = 30.0

    # ---- 产品/项目默认值 ----
    default_product: str = ""     # 默认产品 ID 或名称
    default_project: str = ""     # 默认项目 ID 或名称
    default_execution: str = ""   # 默认执行/迭代 ID 或名称

    # ---- 需求/任务 配置 ----
    default_story_pri: int = 3    # 默认需求优先级 (1-5)
    default_task_pri: int = 3     # 默认任务优先级 (1-5)
    default_story_category: str = "feature"  # 默认需求分类

    # ---- Bug 配置 ----
    bug_default_severity: int = 3  # 默认严重程度 (1-4)
    bug_default_pri: int = 2       # 默认优先级 (1-4)
    bug_default_type: str = "codeerror"  # 默认 Bug 类型

    # ---- 文档配置 ----
    doc_default_type: str = "html"
    report_title_prefix: str = "[测试报告] "

    # ---- 功能开关 ----
    enabled: bool = False  # 是否启用禅道（默认禁用，使用 Jira+Confluence）


class KiwiProviderConfig(BaseSettings):
    """Kiwi TCMS Provider 配置。"""
    model_config = SettingsConfigDict(extra="ignore")

    # 连接
    url: str = "http://localhost:8080"
    username: str = "admin"
    password: str = "admin"
    use_ssl: bool = False
    timeout: float = 30.0

    # 默认值
    default_product: str = ""
    default_version: str = ""
    default_build: str = ""
    default_category: str = "General"
    default_plan_type: str = "Regression"
    default_case_priority: str = "p3"
    default_case_status: str = "confirmed"

    # 状态/优先级 ID 映射（不同 Kiwi 版本可能不同，可配置）
    # 这些是 fallback 默认值，运行时会通过 RPC 动态查询
    status_map: dict[str, int] = Field(default_factory=lambda: {
        "idle": 1, "running": 2, "passed": 4, "failed": 5,
        "blocked": 6, "skipped": 3, "error": 7,
    })
    case_status_map: dict[str, int] = Field(default_factory=lambda: {
        "draft": 1, "review": 3, "confirmed": 2, "rejected": 4,
    })
    priority_map: dict[str, int] = Field(default_factory=lambda: {
        "p1": 1, "p2": 2, "p3": 3, "p4": 4, "p5": 5,
    })


class VectorStoreQdrantConfig(BaseSettings):
    """Qdrant 向量数据库 Provider 配置。"""
    model_config = SettingsConfigDict(extra="ignore")

    mode: str = "local"  # local | remote
    path: str = "./data/qdrant"
    url: str = ""
    api_key: str = ""
    collection: str = "context_store"
    distance: str = "cosine"

    # 检索参数
    default_top_k: int = 5
    default_score_threshold: float = 0.3


class VectorStoreConfig(BaseSettings):
    """向量数据库配置（多 Provider 可切换）。"""
    model_config = SettingsConfigDict(extra="ignore")

    provider: str = "qdrant"  # qdrant | chroma | milvus | pgvector | weaviate
    default_collection: str = "context_store"
    dimension: int = 1536

    qdrant: VectorStoreQdrantConfig = Field(default_factory=VectorStoreQdrantConfig)


class ContextConfig(BaseSettings):
    """上下文 / RAG 配置。"""
    model_config = SettingsConfigDict(extra="ignore")

    # 文档切分参数
    chunk_size: int = 1000
    chunk_overlap: int = 200
    min_chunk_size: int = 100

    # 文档来源默认值
    default_document_source: str = "manual"

    # 检索参数
    default_top_k: int = 5
    default_score_threshold: float = 0.3

    # Reranker 精排（两级检索：向量粗排 -> cross-encoder 精排）
    rerank_enabled: bool = False
    rerank_model: str = ""  # 空则用默认 cross-encoder/ms-marco-MiniLM-L-6-v2
    rerank_recall_multiplier: int = 4  # 召回 top_k*N 候选


class WorkflowConfig(BaseSettings):
    """工作流配置。"""
    model_config = SettingsConfigDict(extra="ignore")

    # HITL 节点配置
    hitl_requirement_check: bool = True
    hitl_decomposition_check: bool = True
    hitl_test_cases_check: bool = True
    hitl_final_check: bool = True

    # 任务拆解
    default_num_stories: int = 0  # 0 = 自动
    default_subtask_templates: list[dict] = Field(default_factory=lambda: [
        {"summary": "【设计】方案设计与评审", "label": "design"},
        {"summary": "【开发】功能实现", "label": "development"},
        {"summary": "【开发】单元测试编写", "label": "unit-test"},
        {"summary": "【测试】集成测试 / 联调", "label": "integration-test"},
        {"summary": "【文档】接口文档 / 使用说明", "label": "documentation"},
    ])

    # 开发阶段
    skip_development: bool = True

    # LLM 参数
    decomposition_temperature: float = 0.3
    test_case_temperature: float = 0.3


class IntegrationsConfig(BaseSettings):
    """外部系统集成配置（顶层统一入口）。

    所有第三方工具的连接配置统一放在这里，
    各业务模块（测试管理、工作流、文档管理等）共享使用。
    """
    model_config = SettingsConfigDict(extra="ignore")

    jira: JiraConfig = Field(default_factory=JiraConfig)
    confluence: ConfluenceConfig = Field(default_factory=ConfluenceConfig)
    zentao: ZentaoConfig = Field(default_factory=ZentaoConfig)


# ============================================================
#  兼容层（旧配置名 → 新结构）
# ============================================================

# 保留旧名称的别名，避免破坏已有代码
KiwiConfig = KiwiProviderConfig  # 向后兼容
ConfluenceReportConfig = ConfluenceConfig  # 向后兼容


class TestManagementConfig(BaseSettings):
    """测试管理工具配置。

    支持多 Provider 切换：kiwi / testrail / zephyr / testlink / custom
    """
    model_config = SettingsConfigDict(extra="ignore")

    enabled: bool = True
    provider: str = "kiwi"

    # 通用默认值
    default_product: str = ""
    default_version: str = ""
    default_build: str = ""
    default_category: str = "General"

    # 自动化配置
    auto_create_bugs: bool = True
    auto_sync_results: bool = True
    auto_upload_report: bool = True

    # Provider 配置
    kiwi: KiwiProviderConfig = Field(default_factory=KiwiProviderConfig)

    # ---- 兼容：集成服务引用 ----
    # jira 和 confluence 现在是顶层 integrations 配置
    # 这里保留引用属性，方便旧代码访问

    @property
    def jira(self) -> JiraConfig:
        """从顶层 integrations.jira 读取。"""
        # 延迟获取，避免循环引用
        return get_settings().integrations.jira

    @property
    def confluence_report(self) -> ConfluenceConfig:
        """从顶层 integrations.confluence 读取。"""
        return get_settings().integrations.confluence

    @property
    def zentao(self):
        """从顶层 integrations.zentao 读取。"""
        return get_settings().integrations.zentao


class LangfuseConfig(BaseSettings):
    """Langfuse（LLM 可观测性 / Token 成本统计）配置。

    所有凭证统一从 config.yaml 读取，不依赖环境变量。
    """
    model_config = SettingsConfigDict(extra="ignore")

    enabled: bool = False
    public_key: str = ""
    secret_key: str = ""
    host: str = "https://cloud.langfuse.com"


class ObservabilityConfig(BaseSettings):
    """可观测性配置。"""
    model_config = SettingsConfigDict(extra="ignore")

    tracing_enabled: bool = True
    tracing_backend: str = "console"  # noop | console | langsmith | langfuse | otel
    service_name: str = "yunxuan-ai-engineering"
    langfuse: LangfuseConfig = Field(default_factory=LangfuseConfig)


class Settings(BaseSettings):
    """全局配置。"""
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    llm: LLMConfig = Field(default_factory=LLMConfig)
    embedding: EmbeddingConfig = Field(default_factory=EmbeddingConfig)
    qdrant: QdrantConfig = Field(default_factory=QdrantConfig)
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    redis: RedisConfig = Field(default_factory=RedisConfig)
    pipeline: PipelineConfig = Field(default_factory=PipelineConfig)
    git: GitConfig = Field(default_factory=GitConfig)
    ci: CIConfig = Field(default_factory=CIConfig)
    security: SecurityConfig = Field(default_factory=SecurityConfig)
    sandbox: SandboxConfig = Field(default_factory=SandboxConfig)
    observability: ObservabilityConfig = Field(default_factory=ObservabilityConfig)
    integrations: IntegrationsConfig = Field(default_factory=IntegrationsConfig)
    vector_store: VectorStoreConfig = Field(default_factory=VectorStoreConfig)
    context: ContextConfig = Field(default_factory=ContextConfig)
    workflow: WorkflowConfig = Field(default_factory=WorkflowConfig)
    test_management: TestManagementConfig = Field(default_factory=TestManagementConfig)

    def model_post_init(self, __context: Any) -> None:
        """初始化后同步配置，确保维度等关键配置一致。

        - vector_store.dimension 始终与 embedding.dimension 保持一致
          （embedding 维度是唯一事实来源，向量库必须与其匹配）
        """
        # 向量库维度 = embedding 维度（唯一事实来源）
        self.vector_store.dimension = self.embedding.dimension


def _load_env_file(path: Path) -> dict[str, str]:
    """解析简单的 KEY=VALUE .env 文件。"""
    result: dict[str, str] = {}
    if not path.exists():
        return result
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            result[key] = value
    return result


def _nested_env_dict(env: dict[str, str]) -> dict[str, Any]:
    """将扁平环境变量映射为嵌套字典。

    例如 LLM_PROVIDER -> {"llm": {"provider": ...}}
    """
    prefix_map = {
        # 基础模块
        "LLM_": "llm",
        "EMBEDDING_": "embedding",
        "DATABASE_": "database",
        "REDIS_": "redis",
        "PIPELINE_": "pipeline",
        "GIT_": "git",
        "CI_": "ci",
        "SECURITY_": "security",
        "SANDBOX_": "sandbox",
        "OBSERVABILITY_": "observability",

        # 外部集成（顶层）
        "INTEGRATIONS_": "integrations",
        "INTEGRATION_": "integrations",
        "VECTOR_STORE_": "vector_store",
        "VECTORSTORE_": "vector_store",
        "CONTEXT_": "context",
        "WORKFLOW_": "workflow",
        "TEST_MANAGEMENT_": "test_management",
        "TESTM_": "test_management",

        # 向量库 provider 快捷前缀
        "QDRANT_": "vector_store.qdrant",

        # 集成快捷别名（直接用服务名做前缀，最常用）
        "JIRA_": "integrations.jira",
        "CONFLUENCE_": "integrations.confluence",
        "ZENTAO_": "integrations.zentao",

        # 测试管理 provider 快捷前缀
        "KIWI_": "test_management.kiwi",
    }
    result: dict[str, Any] = {}
    for key, value in env.items():
        for prefix, path in prefix_map.items():
            if key.startswith(prefix):
                field = key[len(prefix):].lower()
                target = result
                for part in path.split("."):
                    target = target.setdefault(part, {})
                target[field] = value
                break
    return result


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """深度合并两个字典，override 覆盖 base。"""
    merged = dict(base)
    for key, value in override.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def get_settings(path: str | Path | None = None) -> Settings:
    """加载全局配置。

    优先级：config.yaml < .env < 系统环境变量
    """
    if path is None:
        path = _PROJECT_ROOT / "config.yaml"

    yaml_data = load_yaml_config(path)

    env_file_data = _load_env_file(_PROJECT_ROOT / ".env")
    # 系统环境变量覆盖 .env
    combined_env = {**env_file_data, **os.environ}
    env_data = _nested_env_dict(combined_env)

    merged = _deep_merge(yaml_data, env_data)
    return Settings(**merged)


settings = get_settings()
