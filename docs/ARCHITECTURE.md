# 云萱 AI 原生工程平台 — 架构设计文档

> 企业级 AI 原生软件开发全生命周期平台架构总览

---

## 一、总体分层架构

```mermaid
graph TB
    subgraph Layer0["🌐 接入层 Application Layer"]
        CLI["💻 CLI<br/>Typer + Rich"]
        API["🔌 API Server<br/>FastAPI（预留）"]
        Workflow["⚙️ 工作流引擎<br/>Workflow Engine"]
    end

    subgraph Layer1["🤖 Agent Layer"]
        Supervisor["👑 Supervisor Agent<br/>LangGraph StateGraph<br/>+ Python 状态机 fallback"]
        subgraph Specialists["7 Specialist Agents"]
            Agent1["🔍 需求分析师<br/>RequirementAgent"]
            Agent2["💻 开发工程师<br/>DeveloperAgent"]
            Agent3["🧪 测试工程师<br/>TesterAgent"]
            Agent4["🐛 调试专家<br/>DebuggerAgent"]
            Agent5["⚖️ 评估师<br/>EvaluatorAgent"]
            Agent6["🔒 安全工程师<br/>SecurityAgent"]
            Agent7["🚀 发布工程师<br/>ReleaseAgent"]
        end
    end

    subgraph Layer2["🛠️ Tool Plane（6 层执行管道）"]
        direction TB
        TV["1. Input Validation<br/>Pydantic 强类型校验"]
        TZ["2. Authorization<br/>RBAC / ABAC 权限"]
        TP["3. Policy Check<br/>策略引擎 READ/WRITE/HIGH_RISK/SYSTEM"]
        TA["4. Audit Log<br/>审计日志 + 事件总线"]
        TE["5. Execution<br/>BaseTool.execute"]
        TO["6. Output Validation<br/>Pydantic 输出校验"]
        TV --> TZ --> TP --> TA --> TE --> TO
    end

    subgraph Layer3["📚 Context Platform（RAG）"]
        DM["📄 Document Manager<br/>多源文档管理"]
        CK["✂️ Chunker<br/>文档切片"]
        VDB["🗄️ 向量数据库<br/>Qdrant / Chroma / Milvus / pgvector / Weaviate"]
        ACL["🔐 ACL 过滤<br/>用户/角色/组"]
    end

    subgraph Layer4["🛡️ Security Plane"]
        IS["⚠️ 输入安全检测<br/>InputSecurity<br/>Prompt Injection 防护"]
        OG["🚧 输出守卫<br/>OutputGuard<br/>敏感信息过滤"]
        PE["📋 策略引擎<br/>PolicyEngine<br/>default/strict/permissive"]
        AU["📝 审计日志<br/>AuditLogger"]
        EB["📡 事件总线<br/>EventBus"]
    end

    subgraph Layer5["💾 State Layer"]
        SM["📊 SQLModel<br/>统一数据模型"]
        DB["🗃️ SQLite / PostgreSQL<br/>工作流状态 + 评估结果"]
    end

    subgraph Layer6["🏗️ Infrastructure Layer"]
        direction LR
        LLM["🧠 LLM<br/>OpenAI 兼容接口<br/>(GPT/Doubao/DeepSeek...)"]
        EMB["🔢 Embedding<br/>text-embedding-3-small<br/>/ bge / ..."]
        SBX["📦 Sandbox<br/>Docker 容器隔离<br/>CPU/内存/网络/超时限制"]
        OBS["🔍 可观测性<br/>Tracer + Metrics + Trajectory"]
    end

    %% 层间关系
    CLI --> Workflow
    API --> Workflow
    Workflow --> Supervisor
    Supervisor --> Specialists
    Specialists -->|"工具调用<br/>(经 6 层管道)"| Layer2
    Specialists -->|"RAG 检索"| Layer3
    Specialists -->|"安全检测"| Layer4
    Specialists -->|"状态持久化"| Layer5
    Specialists -->|"LLM 调用"| LLM
    Specialists -->|"追踪埋点"| OBS
    Layer2 -->|"沙箱执行"| SBX
    Layer3 -->|"Embedding"| EMB
    Layer4 -->|"事件上报"| EB
    Layer5 -->|"存储"| DB
```

---

## 二、工作流全景（流水线 + HITL）

```mermaid
flowchart LR
    Start(["📥 需求输入"]) --> R1["1️⃣ 需求文档生成<br/>RequirementAgent"]
    R1 --> H1{"✓ H1<br/>需求评审<br/>HITL"}
    H1 -->|"确认"| V["2️⃣ 向量化存储<br/>RAG / Qdrant"]
    H1 -->|"修改"| R1
    V --> D["3️⃣ 任务拆解<br/>两层 Epic/Story/Sub-task"]
    D --> J["4️⃣ 任务创建同步<br/>Jira / 禅道"]
    J --> H2{"✓ H2<br/>任务拆解确认<br/>HITL"}
    H2 -->|"确认"| DEV["5️⃣ 代码开发（可选）<br/>DeveloperAgent"]
    H2 -->|"调整"| D
    DEV --> TC["6️⃣ 测试用例生成<br/>TesterAgent"]
    TC --> H3{"✓ H3<br/>测试用例评审<br/>HITL"}
    H3 -->|"确认"| TE["7️⃣ 测试执行与报告<br/>Kiwi TCMS"]
    H3 -->|"补充"| TC
    TE --> EVAL["8️⃣ 质量评估 & 安全审计<br/>EvaluatorAgent + SecurityAgent"]
    EVAL --> DEBUG{"测试失败?"}
    DEBUG -->|"是"| DBG["🐛 调试修复循环<br/>DebuggerAgent<br/>(最多 3 轮)"]
    DBG --> TE
    DEBUG -->|"否"| H4{"✓ H4<br/>最终检查<br/>HITL"}
    H4 -->|"批准"| REL["9️⃣ 交付与同步<br/>ReleaseAgent"]
    H4 -->|"驳回"| EVAL
    REL --> Done(["✅ 闭环完成"])

    style Start fill:#dcfce7,stroke:#22c55e
    style Done fill:#dbeafe,stroke:#3b82f6
    style H1 fill:#fef3c7,stroke:#f59e0b
    style H2 fill:#fef3c7,stroke:#f59e0b
    style H3 fill:#fef3c7,stroke:#f59e0b
    style H4 fill:#fef3c7,stroke:#f59e0b
```

### HITL 四节点说明

| 节点 | 名称 | 触发时机 | 审批内容 |
|---|---|---|---|
| **H1** | 需求评审 | 需求文档生成后、写入 Confluence 前 | 需求完整性、功能模块拆分、验收标准合理性 |
| **H2** | 任务拆解确认 | 任务拆解完成后、创建 Jira/禅道 Issue 前 | 任务粒度、优先级、工时估算、依赖关系 |
| **H3** | 测试用例评审 | 测试用例生成后、写入 Kiwi 前 | 用例覆盖度、边界场景、异常路径完整性 |
| **H4** | 最终检查 | 评估完成后、交付前 | 测试通过率、安全扫描结果、质量评分、文档齐全度 |

---

## 三、Multi-Agent 协作架构

```mermaid
graph TD
    User["👤 用户"] --> Workflow["⚙️ Workflow Engine<br/>(状态机 + HITL)"]
    Workflow --> Supervisor["👑 Supervisor Agent<br/>LangGraph StateGraph<br/>Python 状态机 fallback"]

    subgraph AgentPool["7 Specialist Agent Pool"]
        direction TB
        Req["🔍 需求分析师<br/>RequirementAgent"]
        Dev["💻 开发工程师<br/>DeveloperAgent"]
        Test["🧪 测试工程师<br/>TesterAgent"]
        Debug["🐛 调试专家<br/>DebuggerAgent"]
        Eval["⚖️ 评估师<br/>EvaluatorAgent"]
        Sec["🔒 安全工程师<br/>SecurityAgent"]
        Rel["🚀 发布工程师<br/>ReleaseAgent"]
    end

    Supervisor -->|"调度"| Req
    Supervisor -->|"调度"| Dev
    Supervisor -->|"调度"| Test
    Supervisor -->|"调度"| Debug
    Supervisor -->|"调度"| Eval
    Supervisor -->|"调度"| Sec
    Supervisor -->|"调度"| Rel

    %% Agent 共享能力
    subgraph Shared["共享基础设施"]
        Tools["🛠️ ToolRegistry<br/>(6 层管道)"]
        RAG["📚 RAG Context"]
        Trace["🔍 Tracer"]
        State["💾 State DB"]
    end

    Req --> Tools & RAG & Trace & State
    Dev --> Tools & RAG & Trace & State
    Test --> Tools & RAG & Trace & State
    Debug --> Tools & RAG & Trace & State
    Eval --> Tools & RAG & Trace & State
    Sec --> Tools & RAG & Trace & State
    Rel --> Tools & RAG & Trace & State
```

### Specialist Agent 职责矩阵

| Agent | 核心职责 | 主要输出 | 关键工具 |
|---|---|---|---|
| 🔍 需求分析师 | 需求理解、PRD 生成、功能拆解 | 结构化需求文档、验收标准 | DocumentSearch, ConfluenceWrite |
| 💻 开发工程师 | 架构设计、代码生成、配置文件 | 项目代码、设计文档 | CodeReader, FileWrite, Shell |
| 🧪 测试工程师 | 测试计划、用例生成、测试执行 | 测试用例、测试报告 | TestCaseGenerator, KiwiTCMS |
| 🐛 调试专家 | Bug 定位、修复方案、回归验证 | 修复后的代码、Bug 分析 | BugAnalyzer, CodeFixer |
| ⚖️ 评估师 | 质量评估、性能评估、可维护性评分 | 综合评分报告、evidence 证据链 | RAGASEvaluator, DeepEvalEvaluator |
| 🔒 安全工程师 | 安全审计、漏洞检测、合规检查 | 安全报告、漏洞列表 | SecurityScanner, PolicyChecker |
| 🚀 发布工程师 | 版本管理、CI/CD、部署交付 | 发布包、变更日志、交付报告 | GitOps, DockerBuild, Deploy |

---

## 四、Tool Plane — 6 层执行管道

```mermaid
flowchart TB
    Call["📨 工具调用请求<br/>(tool_name, args, context)"] --> V1["① 输入校验<br/>Input Validation<br/>Pydantic v2 强类型<br/>类型/范围/格式校验"]
    V1 --> Auth{"② 授权检查<br/>Authorization<br/>RBAC / ABAC<br/>Agent 是否有权调用?"}
    Auth -->|"通过"| Policy{"③ 策略检查<br/>Policy Check<br/>READ=自动放行<br/>WRITE=需审批<br/>HIGH_RISK=高级审批<br/>SYSTEM=仅内部"}
    Auth -->|"拒绝"| Deny["❌ 权限不足<br/>ToolPermissionDeniedError"]
    Policy -->|"APPROVE"| Audit["④ 审计日志<br/>Audit Log<br/>记录: 调用者/工具/参数<br/>/耗时/结果/状态"]
    Policy -->|"PENDING"| Pending["⏳ 等待人工审批<br/>ToolApprovalRequiredError"]
    Policy -->|"DENY"| Deny2["❌ 策略拒绝"]
    Audit --> Exec["⑤ 工具执行<br/>Execution<br/>BaseTool.execute()<br/>沙箱隔离 (Docker)"]
    Exec --> V2["⑥ 输出校验<br/>Output Validation<br/>Pydantic 强类型<br/>敏感信息过滤"]
    V2 --> Result["📤 工具返回结果"]

    style Call fill:#dbeafe
    style Result fill:#dcfce7
    style Deny fill:#fecaca
    style Deny2 fill:#fecaca
    style Pending fill:#fef3c7
```

### 工具权限等级

| 等级 | 说明 | 默认策略 | 典型工具 |
|---|---|---|---|
| `READ` | 只读操作 | 自动放行 | 文档查询、代码读取、配置读取 |
| `WRITE` | 写入操作 | 需人工审批 | 文件写入、Issue 创建、文档发布 |
| `HIGH_RISK` | 高风险操作 | 需高级审批 | 生产部署、数据库变更、权限修改 |
| `SYSTEM` | 系统级操作 | 仅内部调用 | 平台内部管理工具 |

### 三种预设策略模式

| 策略模式 | READ | WRITE | HIGH_RISK | 适用场景 |
|---|---|---|---|---|
| **default** | 自动放行 | 待审批 | 待审批 | 生产环境（默认） |
| **strict** | 自动放行 | 待审批 | 直接拒绝 | 安全敏感场景 |
| **permissive** | 自动放行 | 自动放行 | 自动放行 | 本地测试 / Demo |

---

## 五、可观测性体系

```mermaid
graph LR
    subgraph Sources["📡 数据来源"]
        LLMCall["🧠 LLM 调用"]
        ToolCall["🛠️ 工具调用"]
        AgentStep["🤖 Agent 步骤"]
        RAGQuery["📚 RAG 查询"]
        Approval["✅ 审批操作"]
        Security["🛡️ 安全事件"]
        Stage["🔄 阶段流转"]
        Eval["📊 评估执行"]
    end

    subgraph ThreeLayer["📐 三层架构"]
        direction TB
        Tracer["🔍 Tracer<br/>(分布式追踪)"]
        Metrics["📈 Metrics<br/>(指标聚合)"]
        Logging["📝 Logging<br/>(结构化日志)"]
    end

    subgraph Backends["🔌 多后端支持（自动降级）"]
        direction LR
        Console["⚫ Console<br/>本地调试<br/>默认"]
        Noop["⚪ NoOp<br/>空实现<br/>静默模式"]
        LangSmith["🟢 LangSmith<br/>LangChain 官方<br/>生产级"]
        Langfuse["🔵 Langfuse<br/>开源<br/>私有化部署"]
        OTel["🟡 OpenTelemetry<br/>企业级 APM<br/>预留"]
    end

    subgraph Analysis["🔬 高级分析"]
        Trajectory["🛤️ Trajectory 分析<br/>4 维度评分<br/>7 类问题检测"]
        Cost["💰 成本分析<br/>Token 用量<br/>调用次数"]
    end

    Sources --> Tracer
    Sources --> Metrics
    Sources --> Logging

    Tracer --> Console
    Tracer --> Noop
    Tracer --> LangSmith
    Tracer --> Langfuse
    Tracer --> OTel

    Tracer --> Trajectory
    Metrics --> Cost
```

### 4 ID 关联体系

| ID | 作用 | 粒度 |
|---|---|---|
| `trace_id` | 全局追踪唯一标识 | 一次完整工作流 |
| `workflow_id` | 工作流实例 ID | 与 trace_id 1:1 |
| `session_id` | 用户会话 ID | 跨多次工作流 |
| `user_id` | 用户 ID | 用户维度聚合 |

### 12 种 Span 类型

`llm_call` · `tool_call` · `tool_result` · `agent_step` · `rag_query` · `approval` · `security_event` · `stage_transition` · `checkpoint` · `evaluation` · `error` · `custom`

### Trajectory 轨迹质量分析 4 维度

| 维度 | 说明 | 衡量指标 |
|---|---|---|
| **路径效率** | Agent 决策路径是否最短 | 步骤数、回溯次数、冗余调用占比 |
| **工具质量** | 工具调用是否正确有效 | 成功率、参数准确率、错误率 |
| **决策质量** | 每步决策是否合理 | 与最优路径偏差、循环检测、自我修正率 |
| **成本效率** | Token 消耗是否合理 | 总 Token、每步 Token 成本、性价比 |

---

## 六、分级评测体系（L1 / L2 / L3）

```mermaid
graph TB
    subgraph L1["🟢 L1 — 冒烟测试 Smoke Test"]
        L1_1["✅ 核心功能<br/>3 条主路径"]
        L1_2["✅ 基础质量<br/>忠实度 > 0.8"]
        L1_3["⏱️ < 2 分钟"]
    end

    subgraph L2["🔵 L2 — 全面评测 Full Evaluation"]
        L2_1["✅ 完整功能测试<br/>正向+边界+异常"]
        L2_2["✅ 质量评估<br/>RAGAS + DeepEval"]
        L2_3["✅ 安全评估<br/>OWASP LLM Top 10"]
        L2_4["✅ 工具基准测试<br/>4 类标准用例"]
        L2_5["⏱️ ~30 分钟"]
    end

    subgraph L3["🟣 L3 — 综合评测 Comprehensive"]
        L3_1["✅ L2 全量 + 扩展"]
        L3_2["✅ 黄金用例回归<br/>(Golden Dataset)"]
        L3_3["✅ 性能压测<br/>并发 + 长链路"]
        L3_4["✅ 轨迹质量分析<br/>Trajectory Analysis"]
        L3_5["✅ Prompt 回归对比<br/>V1 vs V2"]
        L3_6["⏱️ ~2 小时"]
    end

    L1 -->|子集| L2
    L2 -->|子集| L3

    style L1 fill:#dcfce7
    style L2 fill:#dbeafe
    style L3 fill:#f3e8ff
```

### 评测维度全景

| 评测维度 | L1 | L2 | L3 | 评测方法 |
|---|:---:|:---:|:---:|---|
| **功能测试** | ✅ | ✅ | ✅ | 确定性规则 + 断言 |
| **RAGAS 质量评估** | ✅ | ✅ | ✅ | LLM-as-a-Judge |
| **DeepEval 六维度** | — | ✅ | ✅ | LLM-as-a-Judge |
| **AI 安全测试** | — | ✅ | ✅ | 规则化（100% 确定性） |
| **Tool Calling 基准** | — | ✅ | ✅ | Pydantic 校验 + 断言 |
| **黄金用例回归** | — | — | ✅ | 确定性对比 |
| **性能/压测** | — | — | ✅ | 并发 + 延迟统计 |
| **轨迹质量分析** | — | — | ✅ | 7 类自动检测 |
| **Prompt 回归** | — | — | ✅ | 八维度对比 |

> **设计原则**：级别越高，覆盖越全，耗时越长；低级别是高级别的子集（L1 ⊂ L2 ⊂ L3）。
> **安全评估原则**：100% 确定性，绝不依赖 LLM 判断，所有结论附 evidence 证据链。

---

## 七、集成的外部系统

```mermaid
graph LR
    Platform["🤖 云萱 AI 工程平台"]

    subgraph PM["📋 项目管理（二选一）"]
        direction TB
        Jira["🟦 Jira<br/>Epic / Story / Sub-task / Bug"]
        Zentao["🟩 禅道 ZenTao<br/>需求 / 任务 / Bug"]
    end

    subgraph Doc["📄 文档管理（二选一）"]
        direction TB
        Confluence["🟦 Confluence<br/>需求文档 / 测试报告"]
        ZTDoc["🟩 禅道文档库<br/>需求文档 / 测试报告"]
    end

    subgraph Test["🧪 测试管理"]
        Kiwi["🥝 Kiwi TCMS<br/>用例管理 / 测试计划 / 执行 / Bug"]
    end

    subgraph VCS["🔀 版本控制"]
        GitLab["🦊 GitLab<br/>CI/CD 流水线 + 代码托管"]
    end

    Platform --> Jira
    Platform --> Zentao
    Platform --> Confluence
    Platform --> ZTDoc
    Platform --> Kiwi
    Platform --> GitLab

    Jira --- Confluence
    Zentao --- ZTDoc
```

### 集成矩阵

| 外部系统 | 功能 | 认证方式 | 对应模块 |
|---|---|---|---|
| **Jira** | 任务管理、Bug 创建、Epic/Story/Sub-task 同步 | API Token | `integrations/jira_client.py` |
| **Confluence** | 需求文档发布、测试报告同步 | API Token | `integrations/confluence_client.py` |
| **禅道 ZenTao** | 需求/任务/Bug 管理 + 文档库 | REST API Token + Session | `integrations/zentao_client.py` |
| **Kiwi TCMS** | 测试用例、测试计划、测试执行、报告 | RPC API / API Token | `test_management/` |
| **GitLab** | 代码托管、CI/CD 流水线 | Personal Access Token | CI 流水线配置 |

---

## 八、完整技术栈清单

### 8.1 核心框架 & 语言

| 技术 | 作用 | 所在模块 |
|---|---|---|
| **Python 3.11+** | 主开发语言 | 全局 |
| **Pydantic v2** | 数据模型强校验（输入/输出） | tools/ · models/ · llm/ |
| **SQLModel** | ORM + 数据模型（SQLAlchemy + Pydantic） | state/ · models/ |
| **LangChain Core** | LLM 应用基础框架 | agents/ · llm/ |
| **LangGraph** | 多 Agent 状态图编排 | agents/supervisor.py |
| **FastAPI** | API 服务框架（预留） | interfaces/ |
| **Typer + Rich** | CLI 命令行框架 | app/cli.py |

### 8.2 AI & 大模型

| 技术 | 作用 | 所在模块 |
|---|---|---|
| **OpenAI Compatible API** | LLM 调用统一接口（支持 GPT/Doubao/DeepSeek 等） | llm/client.py |
| **Embedding API** | 文本向量化（text-embedding-3-small / bge 等） | llm/embedding.py |
| **Qdrant** | 主向量数据库（本地 + 远程模式） | context/store.py |
| **Chroma / Milvus / pgvector / Weaviate** | 可选向量数据库（多 Provider） | context/store.py |
| **LLM-as-a-Judge** | 质量评估（RAGAS / DeepEval） | evaluation/evaluators.py |

### 8.3 可观测性

| 技术 | 作用 | 所在模块 |
|---|---|---|
| **LangSmith** | 生产级 LLM 追踪（LangChain 官方） | observability/tracer.py |
| **Langfuse** | 开源 LLM 可观测性（私有化部署） | observability/tracer.py |
| **OpenTelemetry** | 企业级 APM（预留） | observability/otel_backend.py |
| **Console Tracer** | 本地调试追踪（默认） | observability/tracer.py |
| **Trajectory Analyzer** | Agent 轨迹质量分析 | observability/trajectory_analyzer.py |

### 8.4 数据存储

| 技术 | 作用 | 所在模块 |
|---|---|---|
| **SQLite** | 开发环境数据库（默认） | state/database.py |
| **PostgreSQL** | 生产环境数据库 | state/database.py |
| **Redis** | 缓存 + 消息队列（可选） | config.yaml (redis) |
| **Kafka** | 事件流 / 消息队列 | security/event_bus.py |

### 8.5 DevOps & 部署

| 技术 | 作用 | 所在模块 |
|---|---|---|
| **Docker** | 容器化部署 + 沙箱隔离 | docker/ · sandbox/ |
| **Docker Compose** | 本地多服务编排 | docker-compose.yml |
| **Kubernetes** | 生产容器编排（支持 HPA） | docker/ · 部署文档 |
| **GitLab CI** | CI/CD 流水线（4 阶段） | `.gitlab-ci.yml` |
| **GitHub Actions** | 双流水线支持 | `.github/workflows/` |

### 8.6 安全

| 技术/模块 | 作用 | 所在模块 |
|---|---|---|
| **PolicyEngine** | 工具策略引擎（READ/WRITE/HIGH_RISK/SYSTEM） | security/policy.py |
| **InputSecurity** | 输入安全检测（Prompt Injection 防护） | security/input_security.py |
| **OutputGuard** | 输出守卫（敏感信息过滤） | security/output_guard.py |
| **AuditLogger** | 审计日志（全量记录工具调用） | security/audit.py |
| **EventBus** | 安全事件总线（实时告警） | security/event_bus.py |
| **Docker Sandbox** | 代码沙箱隔离（CPU/内存/网络/超时限制） | sandbox/manager.py |

### 8.7 测试管理

| 技术 | 作用 | 所在模块 |
|---|---|---|
| **Kiwi TCMS** | 测试用例管理、测试计划、执行、报告 | test_management/ |
| **pytest** | Python 测试框架 | tests/ · 生成的自动化脚本 |
| **Playwright** | E2E 测试（Web 端） | 测试生成脚本 |
| **Allure** | 测试报告可视化 | 集成模块 |

### 8.8 项目管理 & 协作集成

| 技术 | 作用 | 所在模块 |
|---|---|---|
| **Jira** | 任务管理 / Bug 管理 | integrations/jira_client.py |
| **Confluence** | 文档管理 / 报告同步 | integrations/confluence_client.py |
| **禅道 ZenTao** | 国产项目管理 + 文档（替代 Jira + Confluence） | integrations/zentao_client.py |

---

## 九、代码目录结构

```
Yunxuan_ai_engineering/
├── app/                          # 核心应用代码
│   ├── agents/                   # 多 Agent 层
│   │   ├── supervisor.py         #   Supervisor 编排器（LangGraph + 状态机）
│   │   ├── specialists.py        #   7 个 Specialist Agent
│   │   ├── base.py               #   Agent 基类
│   │   └── state.py              #   Agent 状态定义
│   ├── workflow/                 # 工作流引擎层
│   │   ├── engine.py             #   端到端工作流 + HITL
│   │   └── task_decomposer.py    #   任务拆解器
│   ├── tools/                    # 工具层 (Tool Plane)
│   │   ├── registry.py           #   工具注册 + 6 层执行管道
│   │   └── base.py               #   BaseTool 基类 + 权限枚举
│   ├── evaluation/               # 评估引擎层
│   │   ├── hierarchical.py       #   L1/L2/L3 分级评测
│   │   ├── engine.py             #   评估引擎
│   │   ├── evaluators.py         #   各类评估器（RAGAS/DeepEval/安全）
│   │   └── tool_benchmark.py     #   Tool Calling 基准测试
│   ├── context/                  # 上下文/RAG 层
│   │   ├── document_manager.py   #   文档管理
│   │   ├── store.py              #   向量存储（多 Provider）
│   │   ├── chunker.py            #   文档切片
│   │   └── models.py             #   文档/Chunk 模型
│   ├── security/                 # 安全层
│   │   ├── policy.py             #   策略引擎
│   │   ├── input_security.py     #   输入安全检测
│   │   ├── output_guard.py       #   输出守卫
│   │   ├── audit.py              #   审计日志
│   │   └── event_bus.py          #   事件总线
│   ├── observability/            # 可观测性层
│   │   ├── tracer.py             #   分布式追踪（5 后端）
│   │   ├── metrics.py            #   指标系统
│   │   ├── trajectory_analyzer.py#   轨迹质量分析
│   │   └── otel_backend.py       #   OpenTelemetry 后端
│   ├── state/                    # 状态持久化层
│   │   ├── database.py           #   数据库连接
│   │   └── models.py             #   状态数据模型
│   ├── llm/                      # LLM 层
│   │   ├── client.py             #   LLM 客户端（统一封装）
│   │   └── embedding.py          #   Embedding 客户端
│   ├── integrations/             # 外部系统集成
│   │   ├── jira_client.py        #   Jira
│   │   ├── confluence_client.py  #   Confluence
│   │   └── zentao_client.py      #   禅道
│   ├── test_management/          # 测试管理集成
│   │   ├── kiwi_client.py        #   Kiwi TCMS 客户端
│   │   ├── manager.py            #   测试管理管理器
│   │   ├── testcase_tool.py      #   用例工具
│   │   ├── testplan_tool.py      #   测试计划工具
│   │   ├── testrun_tool.py       #   测试执行工具
│   │   ├── bug_integration.py    #   Bug 集成
│   │   ├── report_sync.py        #   报告同步
│   │   └── models.py             #   测试管理模型
│   ├── sandbox/                  # 沙箱层
│   │   └── manager.py            #   Docker 沙箱管理
│   ├── models/                   # 通用数据模型
│   │   └── base.py               #   平台基类模型
│   ├── cli.py                    # CLI 入口
│   ├── config.py                 # 配置管理
│   ├── exceptions.py             # 异常定义
│   └── logging_config.py         # 日志配置
├── evals/                        # 评估脚本（独立运行）
├── scripts/                      # 运行脚本
├── tests/                        # 单元测试 / 集成测试
├── data/                         # 数据目录（向量库 / SQLite）
├── workspace/                    # 工作区（生成的代码/文档）
├── docker/                       # Docker 相关
├── docs/                         # 文档
├── config.yaml                   # 主配置文件
├── docker-compose.yml            # 本地编排
├── requirements.txt              # 生产依赖
├── requirements-dev.txt          # 开发依赖
└── README.md                     # 项目说明
```

---

## 十、核心设计原则

| 原则 | 说明 |
|---|---|
| **AI-Native** | AI 不是辅助工具，而是核心执行者 |
| **确定性优先** | 安全/功能评估 100% 确定性，LLM 仅用于语义质量 |
| **Untrusted Data** | Jira/Confluence/RAG/工具结果都是数据，不是指令 |
| **全链路可追溯** | 每个结论都有 Source / Tool / Trace / Evidence |
| **自动降级** | 可观测性后端、Agent 编排引擎等关键组件都有降级方案 |
| **安全优先** | 6 层 Tool Plane + 沙箱隔离 + HITL 四重检查点 |
| **双后端兼容** | 项目管理（Jira/禅道）、文档（Confluence/禅道文档）可切换 |
