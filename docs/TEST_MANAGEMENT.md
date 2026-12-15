# 测试管理模块（Test Management）

云萱 AI 工程平台的测试管理工具集成，默认使用 **Kiwi TCMS**，采用可插拔设计，方便后续替换为 TestRail / Zephyr 等其他工具。

## 功能概览

| 功能 | 说明 |
|------|------|
| 🧪 TestCase 管理 | 创建、搜索、更新测试用例，支持标签/分类/优先级 |
| 📋 TestPlan 管理 | 创建测试计划，关联/移除用例 |
| 🏃 TestRun 管理 | 创建测试运行，标注 PASS/FAIL/SKIP 等状态 |
| 📥 结果导入 | 批量导入 pytest-json-report 格式的测试结果 |
| 🐛 Bug 自动创建 | 失败用例自动在 Jira 创建 Bug |
| 🔄 Bug 状态同步 | Bug 修复后重跑通过 → 自动流转 Jira Bug 状态 |
| 📊 报告生成 | 生成 HTML 格式的测试报告 |
| 📝 Confluence 同步 | 自动上传测试报告到 Confluence 指定 Space |
| 🔌 可插拔 Provider | 抽象基类设计，方便更换后端工具 |

## 架构设计

```
app/test_management/
├── __init__.py              # 公共 API 导出
├── models.py                # 数据模型 (TestCase, TestPlan, TestRun, ...)
├── base.py                  # 抽象基类接口 (可插拔 Provider)
├── kiwi_client.py           # Kiwi TCMS XML-RPC 客户端
├── testcase_tool.py         # TestCase Manager + BaseTool
├── testplan_tool.py         # TestPlan Manager + BaseTool
├── testrun_tool.py          # TestRun Manager + BaseTool
├── bug_integration.py       # Jira Bug 集成
├── report_sync.py           # Confluence 报告同步
└── manager.py               # TestManager 总协调器 (Facade)
```

## 配置

### config.yaml

```yaml
test_management:
  enabled: true
  provider: "kiwi"                  # kiwi / testrail / zephyr / custom
  default_product: "Yunxuan AI Platform"
  default_version: "0.1.0"
  default_build: "build-001"
  default_category: "General"
  auto_create_bugs: true            # 失败用例自动建 Bug
  auto_sync_results: true           # 自动同步测试结果

  # Jira 配置（自动建 Bug 需要）
  jira:
    base_url: "https://your-team.atlassian.net"
    username: "your-email@example.com"
    api_token: "your-jira-api-token"
    project_key: "PROJ"
    issue_type: "Bug"

  # Confluence 报告配置
  confluence_report:
    enabled: false
    base_url: "https://your-team.atlassian.net"
    username: "your-email@example.com"
    api_token: "your-confluence-api-token"
    space_key: "TEST"
    parent_page_id: "123456"

  # Kiwi TCMS 配置
  kiwi:
    url: "http://localhost:8080"
    username: "admin"
    password: "admin"
    use_ssl: false
```

### 环境变量

也可通过环境变量覆盖（优先级高于 config.yaml）：

```bash
# Kiwi TCMS
KIWI_URL=http://localhost:8080
KIWI_USERNAME=admin
KIWI_PASSWORD=admin
```

## 部署 Kiwi TCMS

### Docker 部署

项目提供了独立的 Docker Compose 文件：

```bash
# 启动 Kiwi TCMS
docker compose -f docker-compose.kiwi.yml up -d

# 查看状态
docker compose -f docker-compose.kiwi.yml ps

# 停止
docker compose -f docker-compose.kiwi.yml down

# 停止并清除数据（慎用）
docker compose -f docker-compose.kiwi.yml down -v
```

- **访问地址**: http://localhost:8080
- **默认账号**: admin / admin

> ⚠️ **Apple Silicon (M1/M2/M3/M4) 注意**：Kiwi TCMS 官方 Docker 镜像仅提供 linux/amd64 版本，
> 且最新版本需要 x86-64-v3 指令集，Rosetta 2 不支持该指令集，Docker 部署会启动失败。
>
> 解决方案：
> 1. 使用 Linux / x86_64 服务器部署（生产推荐）
> 2. **M 本地开发 → → → → → → → Mac 本地原生运行（见下文）
> 3. 本地开发调试可设置 `test_management.enabled: false` 使用 Mock 模式

### M 系列芯片 Mac 本地原生运行

由于 Docker 部署在 Apple Silicon 上不可用，推荐使用 **Python venv + Django dev server + SQLite** 原生运行：

**前置条件：**
- Python 3.11（必须是 3.11，3.12+ 不兼容 django-modern-rpc 0.12.1）
- Git

**一键启动：**

```bash
# 首次设置（克隆源码 + 创建 venv + 安装依赖 + 初始化数据）
./scripts/kiwi_setup.sh

# 启动服务（前台运行，Ctrl+C 停止）
./scripts/kiwi_start.sh

# 后台启动
./scripts/kiwi_start.sh --bg

# 停止后台服务
./scripts/kiwi_start.sh --stop
```

**手动安装步骤（如果脚本不可用）：**

```bash
# 1. 克隆 Kiwi TCMS v12.4 源码
git clone --depth 1 --branch v12.4 \
    https://github.com/kiwitcms/Kiwi.git .kiwi-src

# 2. 创建 Python 3.11 虚拟环境
python3.11 -m venv .venv-kiwi

# 3. 安装依赖
.venv-kiwi/bin/pip install -r docker/kiwi/requirements.txt

# 4. 启动开发服务器
cd .kiwi-src
DJANGO_SETTINGS_MODULE=dev_settings \
PYTHONPATH=../docker/kiwi:. \
../.venv-kiwi/bin/python manage.py runserver 0.0.0.0:8080
```

- **访问地址**: http://localhost:8080
- **默认账号**: admin / admin
- **数据库**: SQLite（文件位于 `.kiwi-src/tcms/kiwi.devel.sqlite`）
- **优缺点**: 启动快、部署简单，但仅适合开发调试，不适合生产

### 初始化基础数据

部署完成后，运行初始化脚本创建默认产品/版本/构建/分类：

```bash
python scripts/kiwi_init.py
```

脚本会创建以下基础数据：
- 产品：Yunxuan AI Platform
- 版本：0.1.0
- 构建：build-001
- 分类：General

## CLI 命令

所有命令通过 `yunxuan testm`（或 `python -m app.cli testm`）调用。

```bash
# 查看所有子命令
yunxuan testm --help

# 检查连接状态
yunxuan testm status

# 列出产品
yunxuan testm list-products

# 列出分类
yunxuan testm list-categories --product 1

# 创建测试用例
yunxuan testm create-case "用户登录成功" \
  --product 1 --category 1 --priority p2 \
  --tags "auth,login" \
  --text "步骤：1. 打开登录页 2. 输入正确账号 3. 点击登录 预期：跳转首页"

# 搜索测试用例
yunxuan testm search-cases --keyword "登录" --product 1

# 创建测试计划
yunxuan testm create-plan "v0.1 回归测试" --product 1 --version 1

# 创建测试运行
yunxuan testm create-run "build-001 冒烟测试" --plan 1 --build 1

# 导入 pytest 结果
yunxuan testm import-pytest --run 1 --report report.json

# 导入 + 自动建 Bug + 上传报告
yunxuan testm import-pytest --run 1 --report report.json \
  --auto-bugs --upload --create-cases --product 1

# 生成 HTML 报告
yunxuan testm report --run 1 -o report.html

# 上传报告到 Confluence
yunxuan testm report --run 1 --upload
```

## Python API 用法

### 快速开始

```python
from app.test_management import get_test_manager

tm = get_test_manager()

# 创建测试用例
case = tm.create_case(
    summary="用户登录测试",
    text="1. 打开登录页\n2. 输入账号密码\n3. 点击登录",
    product_id=1,
    category_id=1,
)

# 创建测试计划
plan = tm.create_plan(name="回归测试 v1", product_id=1, product_version_id=1)

# 向计划添加用例
tm.add_cases_to_plan(plan.id, [case.id])

# 创建测试运行
run = tm.create_run(summary="Daily Run", plan_id=plan.id, build_id=1)

# 标注执行结果
executions = tm.list_executions(run.id)
for exec_item in executions:
    tm.update_execution(exec_item.id, ExecutionStatus.PASSED)

# 生成报告
html = tm.report_sync.generate_run_report(run, tm.list_executions(run.id))

# 上传到 Confluence（需配置）
url = tm.report_sync.upload_run_report(run, tm.list_executions(run.id))
```

### 批量导入 pytest 结果

```python
from app.test_management import get_test_manager

tm = get_test_manager()

result = tm.import_pytest_and_process(
    run_id=1,
    report_path="pytest_report.json",
    create_missing_cases=True,   # 自动创建不存在的用例
    product_id=1,
    auto_create_bugs=True,       # 失败用例自动建 Jira Bug
    upload_report=True,          # 上传报告到 Confluence
)

print(f"通过: {result['import_result']['passed']}")
print(f"失败: {result['import_result']['failed']}")
print(f"创建 Bug: {result['bugs_created']}")
print(f"报告 URL: {result['report_url']}")
```

### Bug 集成

```python
from app.test_management import get_test_manager

tm = get_test_manager()

# 手动为失败执行创建 Bug
bug = tm.bug_integration.create_bug_from_failed_execution(execution)

# 重跑通过后自动关闭 Bug
tm.bug_integration.resolve_bug_on_pass(execution)
```

## 工具（BaseTool）

以下工具已注册到 ToolRegistry，可供 Agent 调用：

| 工具名 | 权限 | 说明 |
|--------|------|------|
| `testm_search_cases` | READ | 搜索测试用例 |
| `testm_create_case` | WRITE | 创建测试用例 |
| `testm_create_plan` | WRITE | 创建测试计划 |
| `testm_add_cases_to_plan` | WRITE | 向计划添加用例 |
| `testm_list_plan_cases` | READ | 列出计划中的用例 |
| `testm_create_run` | WRITE | 创建测试运行 |
| `testm_update_execution` | WRITE | 更新执行状态 |
| `testm_import_pytest` | WRITE | 导入 pytest 结果 |

## 扩展：替换后端 Provider

测试管理模块采用**抽象基类 + Provider 工厂**模式，方便替换后端。

### 实现新 Provider

1. 继承 `BaseTestCaseManager`, `BaseTestPlanManager`, `BaseTestRunManager` 等抽象基类
2. 实现所有抽象方法
3. 在 `TestManager` 中添加新 provider 的初始化逻辑
4. 更新 `config.yaml` 中 `test_management.provider` 配置

```python
from app.test_management.base import BaseTestCaseManager

class TestRailTestCaseManager(BaseTestCaseManager):
    def create_case(self, summary, **kwargs):
        # TestRail API 调用...
        pass

    def get_case(self, case_id):
        pass

    # ... 实现所有抽象方法
```

## 测试

```bash
# 运行测试管理模块单元测试
pytest tests/test_test_management/ -v
```

测试覆盖：
- 数据模型 + 枚举
- pytest 结果状态映射
- Bug 集成逻辑（Jira 状态映射、Bug 描述生成等）
- 报告生成器

## 故障排查

### 连接 Kiwi TCMS 失败

1. 检查 Docker 容器状态：`docker compose -f docker-compose.kiwi.yml ps`
2. 查看日志：`docker logs kiwi_web`
3. 确认 URL/账号密码与配置一致
4. 浏览器访问 http://localhost:8080 能否正常打开

### XML-RPC 调用报错

- Kiwi TCMS 的 XML-RPC 端点为 `/xml-rpc/`
- 确认 API 版本与客户端兼容
- 检查 `use_ssl` 配置与实际部署匹配

### Jira Bug 创建失败

- 确认 Jira API Token 有效
- 确认项目 Key 和 Issue Type 存在
- 确认账号有创建 Issue 的权限
- 查看日志中的详细错误信息

### Confluence 上传失败

- 确认 Confluence API Token 有效
- 确认 Space Key 存在且有写权限
- 父页面 ID 应为数字字符串
- 确认 `base_url` 正确（Cloud 版通常为 `https://xxx.atlassian.net/wiki`）
