"""任务拆解引擎 —— 需求 → Story → Sub-task。

功能：
1. 从需求文档（文本/Confluence 页面）中分析出功能模块
2. 拆解为 Story（每个功能模块一个 Story）
3. 每个 Story 进一步拆解为 Sub-task（开发、测试、文档等）
4. 批量创建到 Jira 或禅道
5. 支持 HITL（人审节点）：拆解结果可人工确认后再创建

设计原则：
- 默认采用 LLM 驱动的智能拆解
- 提供规则引擎 fallback（无 LLM 时按模板拆解）
- 拆解结果结构化（TaskDecomposition 模型），可序列化/反序列化
- 支持 dry-run：只生成拆解方案，不实际创建 Issue
- 多后端支持：Jira / 禅道
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from app.config import get_settings
from app.integrations.jira_client import JiraClient, JiraError
from app.integrations.zentao_client import ZentaoClient, ZentaoError
from app.logging_config import get_logger

logger = get_logger(__name__)


# ============================================================
#  数据模型
# ============================================================

@dataclass
class SubTaskSpec:
    """子任务规格。"""
    summary: str
    description: str = ""
    priority: str = "Medium"
    labels: list[str] = field(default_factory=list)
    assignee: str = ""  # accountId


@dataclass
class StorySpec:
    """Story 规格。"""
    summary: str
    description: str = ""
    priority: str = "Medium"
    labels: list[str] = field(default_factory=list)
    assignee: str = ""
    subtasks: list[SubTaskSpec] = field(default_factory=list)
    story_points: int = 0
    component: str = ""


@dataclass
class TaskDecomposition:
    """任务拆解结果。"""
    requirement_title: str = ""
    requirement_summary: str = ""
    stories: list[StorySpec] = field(default_factory=list)
    epics: list[dict[str, Any]] = field(default_factory=list)
    raw_output: str = ""  # LLM 原始输出（便于调试）

    def to_dict(self) -> dict[str, Any]:
        return {
            "requirement_title": self.requirement_title,
            "requirement_summary": self.requirement_summary,
            "stories": [
                {
                    "summary": s.summary,
                    "description": s.description,
                    "priority": s.priority,
                    "labels": s.labels,
                    "story_points": s.story_points,
                    "component": s.component,
                    "subtasks": [
                        {"summary": st.summary, "description": st.description, "priority": st.priority, "labels": st.labels}
                        for st in s.subtasks
                    ],
                }
                for s in self.stories
            ],
        }


# ============================================================
#  拆解引擎
# ============================================================

class TaskDecomposer:
    """任务拆解引擎。

    将需求文档拆解为 Jira Story + Sub-task。

    使用方式：
        decomposer = TaskDecomposer()
        result = decomposer.decompose(requirement_text)
        # 确认后创建到 Jira
        created = decomposer.create_in_jira(result)
    """

    def __init__(
        self,
        *,
        jira_client: JiraClient | None = None,
        zentao_client: ZentaoClient | None = None,
        project_key: str = "",
        use_llm: bool = True,
        subtask_templates: list[dict[str, str]] | None = None,
    ) -> None:
        settings = get_settings()

        self._project_key = project_key or settings.integrations.jira.default_project

        # ---- Jira ----
        self._jira = jira_client
        if self._jira is None:
            cfg = settings.integrations.jira
            if cfg.base_url and cfg.username and cfg.api_token:
                self._jira = JiraClient(
                    base_url=cfg.base_url,
                    username=cfg.username,
                    api_token=cfg.api_token,
                    timeout=cfg.timeout,
                    verify_ssl=getattr(cfg, 'verify_ssl', True),
                    max_retries=getattr(cfg, 'max_retries', 3),
                )

        # ---- 禅道 ----
        self._zentao = zentao_client
        self._zentao_cfg = settings.integrations.zentao
        if self._zentao is None and self._zentao_cfg.enabled:
            if self._zentao_cfg.base_url and self._zentao_cfg.username and self._zentao_cfg.password:
                self._zentao = ZentaoClient(
                    base_url=self._zentao_cfg.base_url,
                    username=self._zentao_cfg.username,
                    password=self._zentao_cfg.password,
                    timeout=self._zentao_cfg.timeout,
                )

        self._use_llm = use_llm
        # LLM client 懒加载
        self._llm = None

        # Sub-task 模板（从配置读取，可覆盖）
        self._subtask_templates = (
            subtask_templates
            if subtask_templates is not None
            else settings.workflow.default_subtask_templates
        )
        self._decomposition_temperature = settings.workflow.decomposition_temperature

    # ---- 属性 ----

    @property
    def jira_enabled(self) -> bool:
        return self._jira is not None and bool(self._project_key)

    @property
    def zentao_enabled(self) -> bool:
        return self._zentao is not None and self._zentao_cfg.enabled

    @property
    def _llm_client(self):
        """懒加载 LLM 客户端。"""
        if self._llm is None and self._use_llm:
            try:
                from app.llm.client import get_llm_client
                client = get_llm_client()
                # 未配置 key 时不发起无效请求，直接回退规则引擎
                if not (client._config.api_key and client._config.base_url):
                    raise RuntimeError("LLM_API_KEY / LLM_BASE_URL 未配置")
                self._llm = client
            except Exception as e:
                logger.warning(f"加载 LLM 客户端失败，将使用规则引擎: {e}")
                self._use_llm = False
        return self._llm

    # ---- 主入口 ----

    def decompose(
        self,
        requirement: str,
        *,
        title: str = "",
        extra_context: str = "",
        project_key: str = "",
        num_stories: int = 0,
        with_subtasks: bool = True,
        subtask_templates: list[dict[str, str]] | None = None,
    ) -> TaskDecomposition:
        """拆解需求为 Story + Sub-task。

        Args:
            requirement: 需求文本（完整描述）
            title: 需求标题
            extra_context: 额外上下文（技术栈、约束等）
            project_key: Jira 项目 Key（默认用配置）
            num_stories: 期望的 Story 数量（0 = 自动）
            with_subtasks: 是否生成 Sub-task
            subtask_templates: 自定义 Sub-task 模板

        Returns:
            TaskDecomposition 拆解结果
        """
        proj_key = project_key or self._project_key

        if self._use_llm and self._llm_client is not None:
            try:
                return self._decompose_with_llm(
                    requirement,
                    title=title,
                    extra_context=extra_context,
                    num_stories=num_stories,
                    with_subtasks=with_subtasks,
                    subtask_templates=subtask_templates or self._subtask_templates,
                )
            except Exception as e:
                logger.warning(f"LLM 拆解失败，回退到规则引擎: {e}")

        # 规则引擎 fallback
        return self._decompose_rule_based(
            requirement,
            title=title,
            with_subtasks=with_subtasks,
            subtask_templates=subtask_templates or self._subtask_templates,
        )

    # ---- LLM 拆解 ----

    def _decompose_with_llm(
        self,
        requirement: str,
        *,
        title: str,
        extra_context: str,
        num_stories: int,
        with_subtasks: bool,
        subtask_templates: list[dict[str, str]],
    ) -> TaskDecomposition:
        """使用 LLM 智能拆解需求。"""
        subtask_template_str = "\n".join(
            f"- {t['summary']} (标签: {t.get('label', '')})" for t in subtask_templates
        )

        prompt = f"""你是一名资深的软件项目拆解专家。请根据以下需求文档，将其拆解为 Jira 用户故事 (Story) 和子任务 (Sub-task)。

## 需求标题
{title or '（未提供）'}

## 需求描述
{requirement}

## 额外上下文
{extra_context or '（无）'}

## 拆解要求
1. 将需求拆解为 {num_stories or '合理数量的'} 个 Story，每个 Story 代表一个独立可交付的功能模块
2. 每个 Story 必须包含：标题(summary)、描述(description)、优先级(priority: High/Medium/Low)、标签(labels)、故事点(story_points)
3. 每个 Story 下拆解若干 Sub-task，包括但不限于：
{subtask_template_str}
4. Story 标题格式清晰，能一眼看出功能内容（不超过 80 字）
5. **Story 描述必须详尽**，至少 300 字，包含以下结构化内容：
   - 🎯 功能目标：该 Story 要达成的业务目标和价值
   - 📝 功能描述：详细说明功能逻辑、交互流程、边界情况
   - ✅ 验收标准：列出 5-8 条具体可验证的验收标准（Given/When/Then 格式）
   - 🔧 技术要点：涉及的技术栈、接口、数据结构、性能要求等
   - ⚠️ 依赖与风险：外部依赖、已知风险、注意事项
6. **Sub-task 描述必须具体**，至少 100 字，说明：
   - 具体要做什么（开发内容 / 设计要点）
   - 技术方案或实现思路
   - 完成标准（什么算做完了）

## 输出格式
严格输出 JSON 格式，不要包含任何其他文字：
```json
{{
  "requirement_summary": "一句话总结需求",
  "stories": [
    {{
      "summary": "Story 标题（不超过80字）",
      "description": "🎯 功能目标：...\\n\\n📝 功能描述：...\\n\\n✅ 验收标准：\\n1. ...\\n2. ...\\n\\n🔧 技术要点：...\\n\\n⚠️ 依赖与风险：...",
      "priority": "Medium",
      "labels": ["feature", "模块名"],
      "story_points": 3,
      "component": "组件名",
      "subtasks": [
        {{
          "summary": "子任务标题",
          "description": "【任务目标】...\\n【实现思路】...\\n【完成标准】...",
          "priority": "Medium",
          "labels": ["design"]
        }}
      ]
    }}
  ]
}}
```
"""

        # 调用 LLM（client.call 返回字符串）
        raw_output = self._llm_client.call(prompt, system="你是资深项目拆解专家，只输出 JSON，不要解释。")

        # 解析 JSON
        parsed = self._extract_json(raw_output)

        result = TaskDecomposition(
            requirement_title=title,
            requirement_summary=parsed.get("requirement_summary", ""),
            raw_output=raw_output,
        )

        for story_data in parsed.get("stories", []):
            story = StorySpec(
                summary=story_data.get("summary", ""),
                description=story_data.get("description", ""),
                priority=story_data.get("priority", "Medium"),
                labels=story_data.get("labels", []),
                story_points=story_data.get("story_points", 0),
                component=story_data.get("component", ""),
            )
            if with_subtasks:
                for st_data in story_data.get("subtasks", []):
                    story.subtasks.append(SubTaskSpec(
                        summary=st_data.get("summary", ""),
                        description=st_data.get("description", ""),
                        priority=st_data.get("priority", "Medium"),
                        labels=st_data.get("labels", []),
                    ))
            result.stories.append(story)

        return result

    @staticmethod
    def _extract_json(text: str) -> dict[str, Any]:
        """从 LLM 输出中提取 JSON。"""
        # 尝试直接解析
        text = text.strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # 尝试提取 ```json ... ``` 块
        import re
        match = re.search(r"```(?:json)?\s*(.*?)\s*```", text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(1).strip())
            except json.JSONDecodeError:
                pass

        # 尝试提取最外层的 {...}
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            try:
                return json.loads(text[start:end + 1])
            except json.JSONDecodeError:
                pass

        raise ValueError(f"无法从 LLM 输出中解析 JSON: {text[:200]}")

    # ---- 规则引擎拆解 ----

    def _decompose_rule_based(
        self,
        requirement: str,
        *,
        title: str,
        with_subtasks: bool,
        subtask_templates: list[dict[str, str]],
    ) -> TaskDecomposition:
        """基于规则的简单拆解（无 LLM 时使用）。

        按段落/章节粗略拆分，每个主要段落一个 Story。
        """
        # 简单摘要
        first_line = requirement.strip().split("\n")[0][:100]
        summary_text = title or first_line

        result = TaskDecomposition(
            requirement_title=title,
            requirement_summary=first_line,
        )

        # 按 Markdown 二级标题拆分
        import re
        sections = re.split(r"\n##\s+", requirement)

        if len(sections) > 1:
            # 有二级标题，每个标题一个 Story
            for i, section in enumerate(sections[1:], 1):
                lines = section.strip().split("\n")
                sec_title = lines[0].strip()[:80]
                sec_body = "\n".join(lines[1:]).strip()[:500]

                story = StorySpec(
                    summary=f"{sec_title}",
                    description=f"## 背景\n{summary_text}\n\n## 功能描述\n{sec_body}\n\n## 验收标准\n- 功能正常运行\n- 无明显 Bug",
                    priority="Medium",
                    labels=["feature"],
                    story_points=3,
                )

                if with_subtasks:
                    for tpl in subtask_templates:
                        story.subtasks.append(SubTaskSpec(
                            summary=tpl["summary"],
                            description=f"对应 Story: {sec_title}",
                            priority="Medium",
                            labels=[tpl.get("label", "")] if tpl.get("label") else [],
                        ))

                result.stories.append(story)
        else:
            # 没有标题结构，整个需求作为一个 Story
            story = StorySpec(
                summary=summary_text[:80],
                description=requirement[:1000],
                priority="Medium",
                labels=["feature"],
                story_points=5,
            )

            if with_subtasks:
                for tpl in subtask_templates:
                    story.subtasks.append(SubTaskSpec(
                        summary=tpl["summary"],
                        description=f"对应 Story: {summary_text}",
                        priority="Medium",
                        labels=[tpl.get("label", "")] if tpl.get("label") else [],
                    ))

            result.stories.append(story)

        return result

    # ---- 描述增强 ----

    @staticmethod
    def _enrich_story_description(
        story_spec: StorySpec,
        *,
        idx: int = 1,
        total: int = 1,
        requirement_title: str = "",
        requirement_summary: str = "",
        extra_labels: list[str] | None = None,
    ) -> str:
        """丰富 Story 描述，添加结构化元信息。

        将原始描述包装成更完整的 Jira Story 描述，包含：
        - 所属需求上下文
        - 故事点/优先级等元数据
        - 结构化的章节（如果原始描述里还没有）
        """
        original = story_spec.description.strip()

        # 如果原始描述已经很详细（>500字），只加头部信息
        is_detailed = len(original) > 500

        parts = []

        # 头部：需求上下文
        parts.append(f"*📌 所属需求：* {requirement_title or '未命名需求'}")
        if requirement_summary:
            parts.append(f"*📝 需求摘要：* {requirement_summary[:200]}")
        parts.append(f"*🎯 Story {idx}/{total} | 故事点：{story_spec.story_points or '-'} | 优先级：{story_spec.priority or 'Medium'}*")
        if story_spec.component:
            parts.append(f"*🧩 组件：* {story_spec.component}")
        parts.append("")
        parts.append("---")
        parts.append("")

        # 主体：原始描述（或增强版本）
        if is_detailed:
            parts.append(original)
        else:
            # 自动补全结构化章节
            has_target = any(k in original for k in ["目标", "功能", "背景"])
            has_ac = any(k in original for k in ["验收", "Acceptance", "AC"])
            has_tech = any(k in original for k in ["技术", "实现", "方案"])

            body_parts = []

            if has_target:
                body_parts.append(original)
            else:
                body_parts.append(f"h3. 功能目标")
                body_parts.append(story_spec.description or f"实现 {story_spec.summary} 相关功能。")
                body_parts.append("")

            if not has_ac:
                body_parts.append("h3. 验收标准")
                body_parts.append("# 功能符合需求描述，逻辑正确")
                body_parts.append("# 边界条件和异常场景处理正确")
                body_parts.append("# 单元测试覆盖核心逻辑（覆盖率 >= 80%）")
                body_parts.append("# 代码通过 Code Review")
                body_parts.append("# 无明显性能问题（接口响应 < 500ms）")
                body_parts.append("")

            if not has_tech:
                body_parts.append("h3. 技术要点")
                body_parts.append(f"* 模块：{story_spec.component or '待确定'}")
                body_parts.append("* 遵循项目代码规范和架构模式")
                body_parts.append("* 需编写单元测试和集成测试")
                body_parts.append("")

            body_parts.append("h3. 依赖与风险")
            body_parts.append("* 无外部依赖（如有请补充）")
            body_parts.append("* 风险：低")

            parts.extend(body_parts)

        # 底部：子任务概览
        if story_spec.subtasks:
            parts.append("")
            parts.append("---")
            parts.append("")
            parts.append(f"h3. 子任务清单（{len(story_spec.subtasks)} 个）")
            for i, st in enumerate(story_spec.subtasks, 1):
                parts.append(f"# {st.summary} [{st.priority or 'Medium'}]")

        # 标签提示
        all_labels = list(set(story_spec.labels + (extra_labels or [])))
        if all_labels:
            parts.append("")
            parts.append(f"*🏷️ 标签：* {', '.join(all_labels)}")

        return "\n".join(parts)

    @staticmethod
    def _enrich_subtask_description(
        subtask_spec: SubTaskSpec,
        *,
        story_summary: str = "",
        subtask_idx: int = 1,
        total_subtasks: int = 1,
    ) -> str:
        """丰富 Sub-task 描述，添加上下文和结构化内容。"""
        original = subtask_spec.description.strip()

        parts = []

        # 头部
        parts.append(f"*📌 所属 Story：* {story_summary or '未指定'}")
        parts.append(f"*📋 子任务 {subtask_idx}/{total_subtasks} | 优先级：{subtask_spec.priority or 'Medium'}*")
        if subtask_spec.labels:
            parts.append(f"*🏷️ 分类：* {', '.join(subtask_spec.labels)}")
        parts.append("")
        parts.append("---")
        parts.append("")

        # 主体
        if len(original) > 100:
            parts.append(original)
        else:
            parts.append("h3. 任务目标")
            parts.append(subtask_spec.description or f"完成 {subtask_spec.summary} 的开发工作。")
            parts.append("")

            parts.append("h3. 工作内容")
            parts.append(f"# 完成 {subtask_spec.summary} 的代码实现")
            parts.append("# 编写对应的单元测试")
            parts.append("# 进行代码自检，确保符合规范")
            parts.append("")

            parts.append("h3. 完成标准")
            parts.append("# 功能代码实现完成，编译通过")
            parts.append("# 单元测试覆盖核心路径，全部通过")
            parts.append("# 代码无 lint 错误，符合项目规范")
            parts.append("# 完成自测并通过")

        return "\n".join(parts)

    # ---- 创建到 Jira ----

    def create_in_jira(
        self,
        decomposition: TaskDecomposition,
        *,
        project_key: str = "",
        epic_key: str = "",
        labels: list[str] | None = None,
    ) -> dict[str, Any]:
        """将拆解结果批量创建到 Jira。

        Args:
            decomposition: 拆解结果
            project_key: Jira 项目 Key
            epic_key: 关联的 Epic Key（可选）
            labels: 全局附加标签

        Returns:
            {
                "stories": [{"key": "...", "summary": "...", "subtasks": [...]}],
                "total_stories": N,
                "total_subtasks": M,
            }
        """
        if not self.jira_enabled:
            raise JiraError("Jira 未配置，无法创建 Issue")

        proj_key = project_key or self._project_key
        global_labels = labels or []

        created_stories = []
        total_subtasks = 0

        jira_cfg = get_settings().integrations.jira
        for idx, story_spec in enumerate(decomposition.stories, 1):
            # 丰富 Story 描述
            story_desc = self._enrich_story_description(
                story_spec,
                idx=idx,
                total=len(decomposition.stories),
                requirement_title=decomposition.requirement_title,
                requirement_summary=decomposition.requirement_summary,
                extra_labels=global_labels,
            )

            # 创建 Story
            story_labels = list(set(story_spec.labels + global_labels))
            story_data = self._jira.create_issue(
                project_key=proj_key,
                summary=story_spec.summary,
                description=story_desc,
                issue_type=jira_cfg.story_issue_type,
                priority=story_spec.priority or jira_cfg.default_story_priority,
                labels=story_labels if story_labels else None,
            )
            story_key = story_data.get("key", "")
            story_id = story_data.get("id", "")

            # 如果有 Epic，添加到 Epic
            if epic_key:
                try:
                    self._jira.add_to_epic(epic_key, [story_key])
                except Exception as e:
                    logger.warning(f"添加 Story {story_key} 到 Epic {epic_key} 失败: {e}")

            # 流转 Story 到初始状态（如"待评审"或"进行中"）
            init_status = getattr(jira_cfg, 'story_initial_status', '') or ''
            if init_status:
                try:
                    self._jira.transition_issue(story_key, init_status)
                except Exception as e:
                    logger.warning(f"流转 Story {story_key} 到 '{init_status}' 失败: {e}")

            # 创建 Sub-task
            created_subtasks = []
            for st_idx, st_spec in enumerate(story_spec.subtasks, 1):
                # 丰富 Sub-task 描述
                st_desc = self._enrich_subtask_description(
                    st_spec,
                    story_summary=story_spec.summary,
                    subtask_idx=st_idx,
                    total_subtasks=len(story_spec.subtasks),
                )

                st_labels = list(set(st_spec.labels + global_labels))
                st_data = self._jira.create_subtask(
                    project_key=proj_key,
                    parent_key=story_key,
                    summary=st_spec.summary,
                    description=st_desc,
                    priority=st_spec.priority,
                    labels=st_labels if st_labels else None,
                )
                st_key = st_data.get("key", "")

                # 流转 Sub-task 到初始状态
                st_init_status = getattr(jira_cfg, 'subtask_initial_status', '') or init_status
                if st_init_status:
                    try:
                        self._jira.transition_issue(st_key, st_init_status)
                    except Exception as e:
                        logger.warning(f"流转 Sub-task {st_key} 到 '{st_init_status}' 失败: {e}")

                created_subtasks.append({
                    "key": st_key,
                    "summary": st_spec.summary,
                    "status": st_init_status or "Created",
                })
                total_subtasks += 1

            created_stories.append({
                "key": story_key,
                "id": story_id,
                "summary": story_spec.summary,
                "url": f"{self._jira.base_url}/browse/{story_key}",
                "subtasks": created_subtasks,
            })

            logger.info(f"已创建 Story: {story_key} ({len(story_spec.subtasks)} 个子任务)")

        result = {
            "project_key": proj_key,
            "epic_key": epic_key,
            "stories": created_stories,
            "total_stories": len(created_stories),
            "total_subtasks": total_subtasks,
        }

        logger.info(
            f"Jira 批量创建完成: {result['total_stories']} 个 Story, "
            f"{result['total_subtasks']} 个子任务"
        )

        return result

    # ---- 创建到禅道 ----

    def create_in_zentao(
        self,
        decomposition: TaskDecomposition,
        *,
        product_id: int | str | None = None,
        execution_id: int | str | None = None,
        keywords: list[str] | None = None,
    ) -> dict[str, Any]:
        """将拆解结果批量创建到禅道。

        Story 对应禅道的「需求」，Sub-task 对应禅道的「任务」。
        需求创建在产品下，任务创建在执行（迭代/Sprint）下并关联到需求。

        Args:
            decomposition: 拆解结果
            product_id: 产品 ID（默认用配置 default_product）
            execution_id: 执行/迭代 ID（默认用配置 default_execution）
            keywords: 全局附加关键词

        Returns:
            {
                "product_id": ...,
                "execution_id": ...,
                "stories": [{"id": ..., "title": ..., "tasks": [...]}],
                "total_stories": N,
                "total_tasks": M,
            }
        """
        if not self.zentao_enabled:
            raise ZentaoError("禅道未启用，无法创建需求/任务")

        # 解析产品 ID（支持名称或数字 ID）
        prod_id = product_id or self._zentao_cfg.default_product
        if not prod_id:
            raise ZentaoError("未指定产品（product_id），无法创建需求")
        prod_id = self._resolve_zentao_product(prod_id)

        # 解析执行 ID
        exec_id = execution_id or self._zentao_cfg.default_execution
        if not exec_id:
            logger.warning("未指定执行（execution_id），将只创建需求不创建任务")
        else:
            exec_id = self._resolve_zentao_execution(exec_id)

        global_keywords = ",".join(keywords) if keywords else ""

        created_stories = []
        total_tasks = 0

        for story_spec in decomposition.stories:
            # 优先级映射：Jira 的 High/Medium/Low → 禅道 1/2/3/4
            pri = self._map_priority_to_zentao(story_spec.priority, self._zentao_cfg.default_story_pri)

            # 创建需求（Story → 禅道需求）
            story_keywords = ",".join(story_spec.labels) if story_spec.labels else ""
            all_keywords = ",".join(filter(None, [global_keywords, story_keywords]))

            story_data = self._zentao.create_story(
                product_id=prod_id,
                title=story_spec.summary,
                spec=story_spec.description,
                verify="功能正常运行，无明显Bug",
                pri=pri,
                category=self._zentao_cfg.default_story_category,
                estimate=float(story_spec.story_points) if story_spec.story_points else 0.0,
                keywords=all_keywords,
            )
            story_id = story_data.get("id", "")
            story_title = story_data.get("title", story_spec.summary)

            # 创建任务（Sub-task → 禅道任务）
            created_tasks = []
            if exec_id and story_spec.subtasks:
                for st_spec in story_spec.subtasks:
                    task_pri = self._map_priority_to_zentao(st_spec.priority, self._zentao_cfg.default_task_pri)
                    task_type = self._map_label_to_task_type(st_spec.labels)

                    task_data = self._zentao.create_task(
                        execution_id=exec_id,
                        name=st_spec.summary,
                        task_type=task_type,
                        pri=task_pri,
                        desc=st_spec.description,
                        story_id=story_id,
                    )
                    created_tasks.append({
                        "id": task_data.get("id", ""),
                        "name": st_spec.summary,
                        "type": task_type,
                    })
                    total_tasks += 1

            created_stories.append({
                "id": story_id,
                "title": story_title,
                "url": f"{self._zentao._base_url}/story-view-{story_id}.html",
                "tasks": created_tasks,
            })

            logger.info(f"已创建禅道需求 #{story_id}: {story_title} ({len(created_tasks)} 个任务)")

        result = {
            "product_id": prod_id,
            "execution_id": exec_id,
            "stories": created_stories,
            "total_stories": len(created_stories),
            "total_tasks": total_tasks,
        }

        logger.info(
            f"禅道批量创建完成: {result['total_stories']} 个需求, "
            f"{result['total_tasks']} 个任务"
        )

        return result

    # ---- 禅道辅助方法 ----

    @staticmethod
    def _map_priority_to_zentao(priority: str, default: int = 3) -> int:
        """将 Jira 风格优先级字符串映射为禅道数字优先级。"""
        mapping = {
            "highest": 1, "urgent": 1, "critical": 1, "blocker": 1,
            "high": 2, "major": 2,
            "medium": 3, "normal": 3,
            "low": 4, "minor": 4, "trivial": 4,
            "lowest": 4,
        }
        return mapping.get(priority.lower().strip(), default)

    @staticmethod
    def _map_label_to_task_type(labels: list[str]) -> str:
        """根据标签推断禅道任务类型。"""
        type_map = {
            "design": "design",
            "devel": "devel", "dev": "devel", "development": "devel",
            "test": "test", "testing": "test", "qa": "test",
            "doc": "doc", "document": "doc", "documentation": "doc",
            "ui": "ui", "ux": "ui",
            "research": "research",
            "discuss": "discuss",
            "bug": "bug",
            "others": "others",
        }
        for label in labels:
            lt = label.lower().strip()
            if lt in type_map:
                return type_map[lt]
        return "devel"

    def _resolve_zentao_product(self, product: int | str) -> int:
        """解析产品标识（支持 ID 或名称）。"""
        if isinstance(product, int) or (isinstance(product, str) and product.isdigit()):
            return int(product)
        # 按名称查找
        products = self._zentao.list_products()
        for p in products:
            if p.get("name") == product:
                return int(p["id"])
        raise ZentaoError(f"未找到产品: {product}")

    def _resolve_zentao_execution(self, execution: int | str) -> int:
        """解析执行标识（支持 ID 或名称）。"""
        if isinstance(execution, int) or (isinstance(execution, str) and execution.isdigit()):
            return int(execution)
        # 按名称查找（需要先找到项目，这里简单遍历所有项目）
        projects = self._zentao.list_projects()
        for proj in projects:
            try:
                execs = self._zentao.list_executions(proj["id"])
                for e in execs:
                    if e.get("name") == execution:
                        return int(e["id"])
            except Exception:
                continue
        raise ZentaoError(f"未找到执行/迭代: {execution}")

    # ---- 辅助 ----

    def dry_run_report(self, decomposition: TaskDecomposition) -> str:
        """生成拆解结果的可读报告（用于 HITL 确认）。"""
        lines = [
            f"📋 需求: {decomposition.requirement_title}",
            f"📝 摘要: {decomposition.requirement_summary}",
            f"📊 共 {len(decomposition.stories)} 个 Story",
            "",
        ]

        for i, story in enumerate(decomposition.stories, 1):
            lines.append(f"  Story {i}: {story.summary}")
            lines.append(f"    优先级: {story.priority} | 故事点: {story.story_points}")
            lines.append(f"    标签: {', '.join(story.labels) if story.labels else '无'}")
            if story.subtasks:
                lines.append(f"    子任务 ({len(story.subtasks)}):")
                for j, st in enumerate(story.subtasks, 1):
                    lines.append(f"      {j}. {st.summary} [{st.priority}]")
            lines.append("")

        return "\n".join(lines)


# 全局单例
_decomposer: TaskDecomposer | None = None


def get_task_decomposer() -> TaskDecomposer:
    """获取全局 TaskDecomposer 单例。"""
    global _decomposer
    if _decomposer is None:
        _decomposer = TaskDecomposer()
    return _decomposer
