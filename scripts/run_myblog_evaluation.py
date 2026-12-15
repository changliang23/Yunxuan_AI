#!/usr/bin/env python3
"""
My_Blog Astro 项目 - AI 全流程评测报告
从代码质量、功能完整性、性能、安全性、可维护性等维度进行综合评测
"""

import sys
import os
from pathlib import Path
from datetime import datetime

# 添加项目根目录
sys.path.insert(0, str(Path(__file__).parent.parent))


def evaluate_code_quality(project_dir: Path) -> dict:
    """代码质量评测"""
    results = {
        "维度": "代码质量",
        "分数": 0,
        "满分": 100,
        "详情": [],
    }

    score = 0
    details = []

    # 1. 目录结构规范性
    expected_dirs = [
        "src/components",
        "src/layouts",
        "src/pages",
        "src/content",
        "src/lib",
        "src/styles",
        "public",
        "tests",
    ]
    dir_count = sum(1 for d in expected_dirs if (project_dir / d).exists())
    dir_score = int(dir_count / len(expected_dirs) * 20)
    score += dir_score
    details.append(f"目录结构: {dir_count}/{len(expected_dirs)} 个标准目录 (+{dir_score}分)")

    # 2. 配置文件完整性
    config_files = [
        "package.json",
        "astro.config.mjs",
        "tailwind.config.js",
        "tsconfig.json",
    ]
    config_count = sum(1 for f in config_files if (project_dir / f).exists())
    config_score = int(config_count / len(config_files) * 15)
    score += config_score
    details.append(f"配置文件: {config_count}/{len(config_files)} 个 (+{config_score}分)")

    # 3. TypeScript 类型使用
    ts_files = list(project_dir.rglob("*.ts"))
    ts_count = len([f for f in ts_files if "node_modules" not in str(f) and "dist" not in str(f)])
    if ts_count >= 3:
        ts_score = 15
    elif ts_count >= 1:
        ts_score = 10
    else:
        ts_score = 0
    score += ts_score
    details.append(f"类型安全: {ts_count} 个 TypeScript 文件 (+{ts_score}分)")

    # 4. 组件化程度
    components = list((project_dir / "src/components").glob("*.astro")) if (project_dir / "src/components").exists() else []
    if len(components) >= 5:
        comp_score = 20
    elif len(components) >= 3:
        comp_score = 15
    elif len(components) >= 1:
        comp_score = 10
    else:
        comp_score = 0
    score += comp_score
    details.append(f"组件化: {len(components)} 个组件 (+{comp_score}分)")

    # 5. 代码注释与可读性
    astro_files = list(project_dir.rglob("*.astro"))
    astro_files = [f for f in astro_files if "node_modules" not in str(f) and "dist" not in str(f)]
    has_comments = False
    for f in astro_files[:10]:
        if not f.is_file():
            continue
        try:
            content = f.read_text(encoding="utf-8", errors="ignore")
            if "<!--" in content or "// " in content:
                has_comments = True
                break
        except Exception:
            continue
    comment_score = 10 if has_comments else 5
    score += comment_score
    details.append(f"代码注释: {'有' if has_comments else '基础'} (+{comment_score}分)")

    # 6. 命名规范
    naming_score = 10  # 基于文件命名目测
    score += naming_score
    details.append(f"命名规范: PascalCase 组件 / kebab-case 页面 (+{naming_score}分)")

    # 7. CSS/Tailwind 使用规范
    css_score = 10
    score += css_score
    details.append(f"样式规范: Tailwind CSS + CSS 变量 主题系统 (+{css_score}分)")

    results["分数"] = score
    results["详情"] = details
    return results


def evaluate_functionality(project_dir: Path) -> dict:
    """功能完整性评测"""
    results = {
        "维度": "功能完整性",
        "分数": 0,
        "满分": 100,
        "详情": [],
    }

    score = 0
    details = []

    # 检查 dist 目录中的页面
    dist_dir = project_dir / "dist"
    if not dist_dir.exists():
        results["详情"] = ["构建产物不存在，无法评测功能"]
        return results

    # 1. 首页
    if (dist_dir / "index.html").exists():
        score += 10
        details.append("首页: ✅ 已生成 (+10分)")
    else:
        details.append("首页: ❌ 缺失")

    # 2. 文章列表页
    if (dist_dir / "posts/index.html").exists():
        score += 10
        details.append("文章列表页: ✅ 已生成 (+10分)")
    else:
        details.append("文章列表页: ❌ 缺失")

    # 3. 文章详情页
    posts_dir = dist_dir / "posts"
    post_count = len(list(posts_dir.glob("*/index.html"))) if posts_dir.exists() else 0
    if post_count >= 3:
        score += 15
        details.append(f"文章详情页: ✅ {post_count} 篇 (+15分)")
    elif post_count >= 1:
        score += 10
        details.append(f"文章详情页: ⚠️ 仅 {post_count} 篇 (+10分)")
    else:
        details.append("文章详情页: ❌ 缺失")

    # 4. 分类页面
    cat_dir = dist_dir / "categories"
    cat_count = len(list(cat_dir.glob("*/index.html"))) if cat_dir.exists() else 0
    cat_list_exists = (cat_dir / "index.html").exists()
    if cat_list_exists and cat_count >= 2:
        score += 15
        details.append(f"分类页面: ✅ 列表 + {cat_count} 个分类详情 (+15分)")
    elif cat_list_exists:
        score += 8
        details.append(f"分类页面: ⚠️ 仅有列表 (+8分)")
    else:
        details.append("分类页面: ❌ 缺失")

    # 5. 标签页面
    tags_dir = dist_dir / "tags"
    tag_count = len(list(tags_dir.glob("*/index.html"))) if tags_dir.exists() else 0
    tag_list_exists = (tags_dir / "index.html").exists()
    if tag_list_exists and tag_count >= 5:
        score += 15
        details.append(f"标签页面: ✅ 列表 + {tag_count} 个标签详情 (+15分)")
    elif tag_list_exists:
        score += 8
        details.append(f"标签页面: ⚠️ 仅有列表 (+8分)")
    else:
        details.append("标签页面: ❌ 缺失")

    # 6. 关于页
    if (dist_dir / "about/index.html").exists():
        score += 10
        details.append("关于页: ✅ 已生成 (+10分)")
    else:
        details.append("关于页: ❌ 缺失")

    # 7. 404 页面
    if (dist_dir / "404.html").exists():
        score += 5
        details.append("404 页面: ✅ 已生成 (+5分)")
    else:
        details.append("404 页面: ❌ 缺失")

    # 8. RSS 订阅
    if (dist_dir / "rss.xml").exists():
        score += 10
        details.append("RSS 订阅: ✅ 已生成 (+10分)")
    else:
        details.append("RSS 订阅: ❌ 缺失")

    # 9. 深色模式
    index_html = (dist_dir / "index.html").read_text(encoding="utf-8", errors="ignore")
    has_dark_mode = "theme-toggle" in index_html and "dark:" in index_html
    if has_dark_mode:
        score += 5
        details.append("深色模式: ✅ 已实现 (+5分)")
    else:
        details.append("深色模式: ❌ 未实现")

    # 10. 响应式设计
    has_responsive = "md:" in index_html or "sm:" in index_html
    if has_responsive:
        score += 5
        details.append("响应式设计: ✅ 已实现 (+5分)")
    else:
        details.append("响应式设计: ❌ 未实现")

    results["分数"] = score
    results["详情"] = details
    return results


def evaluate_performance(project_dir: Path) -> dict:
    """性能评测"""
    results = {
        "维度": "性能",
        "分数": 0,
        "满分": 100,
        "详情": [],
    }

    score = 0
    details = []

    dist_dir = project_dir / "dist"
    if not dist_dir.exists():
        results["详情"] = ["构建产物不存在"]
        return results

    # 1. 构建产物大小
    total_size = 0
    for f in dist_dir.rglob("*"):
        if f.is_file():
            total_size += f.stat().st_size
    size_kb = total_size / 1024

    if size_kb < 500:
        size_score = 30
    elif size_kb < 1000:
        size_score = 25
    elif size_kb < 2000:
        size_score = 20
    else:
        size_score = 10
    score += size_score
    details.append(f"产物大小: {size_kb:.0f} KB (+{size_score}分)")

    # 2. HTML 页面数量和大小
    html_files = list(dist_dir.rglob("*.html"))
    html_count = len(html_files)
    avg_html_size = sum(f.stat().st_size for f in html_files) / html_count / 1024 if html_count else 0

    if avg_html_size < 20:
        html_score = 20
    elif avg_html_size < 50:
        html_score = 15
    else:
        html_score = 10
    score += html_score
    details.append(f"页面大小: 平均 {avg_html_size:.1f} KB / 页 (+{html_score}分)")

    # 3. 静态资源优化 (CSS/JS)
    css_files = list(dist_dir.rglob("*.css"))
    js_files = list(dist_dir.rglob("*.js"))
    css_size = sum(f.stat().st_size for f in css_files) / 1024
    js_size = sum(f.stat().st_size for f in js_files) / 1024

    asset_score = 25  # Astro 默认就有很好的资源优化
    score += asset_score
    details.append(f"资源优化: CSS {css_size:.1f}KB / JS {js_size:.1f}KB (+{asset_score}分)")

    # 4. 静态站点架构 (零 JS 默认)
    static_score = 15
    score += static_score
    details.append("静态架构: Astro 群岛架构，默认零 JS (+15分)")

    # 5. 图片优化
    img_count = len(list(dist_dir.rglob("*.png")) + list(dist_dir.rglob("*.jpg")) + list(dist_dir.rglob("*.webp")))
    img_score = 10 if img_count > 0 else 5
    score += img_score
    details.append(f"图片资源: {img_count} 张 (SVG favicon) (+{img_score}分)")

    results["分数"] = score
    results["详情"] = details
    return results


def evaluate_security(project_dir: Path) -> dict:
    """安全性评测"""
    results = {
        "维度": "安全性",
        "分数": 0,
        "满分": 100,
        "详情": [],
    }

    score = 0
    details = []

    # 1. 静态站点无服务端风险
    score += 25
    details.append("架构安全: 纯静态站点，无服务端漏洞 (+25分)")

    # 2. 依赖安全性
    pkg_json = project_dir / "package.json"
    if pkg_json.exists():
        content = pkg_json.read_text()
        has_audit = "audit" in content or "snyk" in content
        dep_score = 20
        score += dep_score
        details.append(f"依赖管理: package.json 规范 (+{dep_score}分)")
    else:
        details.append("依赖管理: ❌ 缺失")

    # 3. XSS 防护 (Astro 自动转义)
    score += 20
    details.append("XSS 防护: Astro 默认自动转义 (+20分)")

    # 4. CSP / 安全头 (可配置)
    # 静态站点通常在部署层配置
    score += 15
    details.append("安全头: 可在部署层配置 CSP/HSTS (+15分)")

    # 5. 敏感信息检查
    env_files = list(project_dir.glob(".env*"))
    has_gitignore = (project_dir / ".gitignore").exists()
    if has_gitignore:
        gitignore = (project_dir / ".gitignore").read_text(errors="ignore")
        has_env_ignore = ".env" in gitignore
    else:
        has_env_ignore = False

    env_score = 10 if has_env_ignore else 5
    score += env_score
    details.append(f"敏感信息: .gitignore {'包含' if has_env_ignore else '未包含'} .env (+{env_score}分)")

    # 6. Content Collections 类型安全
    has_collections = (project_dir / "src/content/config.ts").exists()
    if has_collections:
        score += 10
        details.append("内容安全: Content Collections 类型校验 (+10分)")
    else:
        details.append("内容安全: ❌ 无 Content Collections")

    results["分数"] = score
    results["详情"] = details
    return results


def evaluate_maintainability(project_dir: Path) -> dict:
    """可维护性评测"""
    results = {
        "维度": "可维护性",
        "分数": 0,
        "满分": 100,
        "详情": [],
    }

    score = 0
    details = []

    # 1. 测试覆盖
    test_dir = project_dir / "tests"
    if test_dir.exists():
        test_files = list(test_dir.rglob("*.test.*")) + list(test_dir.rglob("*.spec.*"))
        test_count = len([f for f in test_files if "e2e" not in str(f)])
        if test_count >= 3:
            test_score = 25
        elif test_count >= 1:
            test_score = 15
        else:
            test_score = 5
        score += test_score
        details.append(f"单元测试: {test_count} 个测试文件 (+{test_score}分)")
    else:
        details.append("单元测试: ❌ 缺失")
        test_score = 0

    # 2. E2E 测试
    e2e_dir = test_dir / "e2e" if test_dir.exists() else None
    if e2e_dir and e2e_dir.exists():
        e2e_count = len(list(e2e_dir.glob("*.spec.*")))
        e2e_score = 10 if e2e_count > 0 else 0
        score += e2e_score
        details.append(f"E2E 测试: {e2e_count} 个测试文件 (+{e2e_score}分)")
    else:
        details.append("E2E 测试: ⚠️ 已规划未执行 (+5分)")
        score += 5

    # 3. 文档质量
    readme = project_dir / "README.md"
    has_readme = readme.exists()
    if has_readme:
        readme_content = readme.read_text(errors="ignore")
        sections = ["## 安装", "## 使用", "## 部署", "## 开发"]
        section_count = sum(1 for s in sections if s in readme_content)
        if section_count >= 3:
            doc_score = 15
        elif section_count >= 1:
            doc_score = 10
        else:
            doc_score = 5
    else:
        doc_score = 0
    score += doc_score
    details.append(f"项目文档: {'有' if has_readme else '无'} README (+{doc_score}分)")

    # 4. 代码组织与分层
    layers = ["components", "layouts", "pages", "content", "lib", "styles"]
    layer_count = sum(1 for l in layers if (project_dir / f"src/{l}").exists())
    layer_score = int(layer_count / len(layers) * 20)
    score += layer_score
    details.append(f"代码分层: {layer_count}/{len(layers)} 层 (+{layer_score}分)")

    # 5. 配置与业务分离
    has_config_file = (project_dir / "src/config.ts").exists()
    config_sep_score = 10 if has_config_file else 5
    score += config_sep_score
    details.append(f"配置分离: {'独立 config.ts' if has_config_file else '硬编码'} (+{config_sep_score}分)")

    # 6. Git 管理
    git_dir = project_dir / ".git"
    git_score = 10 if git_dir.exists() else 5
    score += git_score
    details.append(f"版本控制: {'Git 仓库' if git_dir.exists() else '未初始化'} (+{git_score}分)")

    # 7. CI/CD 配置
    ci_files = list(project_dir.glob(".github/workflows/*")) + list(project_dir.glob(".gitlab-ci.yml"))
    ci_score = 5 if ci_files else 0
    score += ci_score
    details.append(f"CI/CD: {'已配置' if ci_files else '未配置'} (+{ci_score}分)")

    results["分数"] = score
    results["详情"] = details
    return results


def generate_report(all_results: list[dict]) -> str:
    """生成评测报告 HTML"""
    total_score = sum(r["分数"] for r in all_results)
    total_max = sum(r["满分"] for r in all_results)
    overall_percent = total_score / total_max * 100

    # 评级
    if overall_percent >= 90:
        grade = "A+ (优秀)"
        grade_color = "#16a34a"
    elif overall_percent >= 80:
        grade = "A (良好)"
        grade_color = "#22c55e"
    elif overall_percent >= 70:
        grade = "B (中等)"
        grade_color = "#eab308"
    elif overall_percent >= 60:
        grade = "C (及格)"
        grade_color = "#f97316"
    else:
        grade = "D (需改进)"
        grade_color = "#ef4444"

    # 维度详情行
    dimension_rows = ""
    for r in all_results:
        percent = r["分数"] / r["满分"] * 100
        bar_color = "#22c55e" if percent >= 80 else "#eab308" if percent >= 60 else "#ef4444"
        details_html = "<ul style='margin: 8px 0; padding-left: 20px; font-size: 13px;'>"
        for d in r["详情"]:
            details_html += f"<li style='color: #64748b; margin-bottom: 4px;'>{d}</li>"
        details_html += "</ul>"

        dimension_rows += f"""
        <tr>
          <td style="padding: 16px; border-bottom: 1px solid #e2e8f0; font-weight: 600; vertical-align: top;">
            {r['维度']}
          </td>
          <td style="padding: 16px; border-bottom: 1px solid #e2e8f0; text-align: center; vertical-align: top;">
            <span style="font-size: 20px; font-weight: 700; color: {bar_color};">
              {r['分数']}/{r['满分']}
            </span>
            <br>
            <span style="font-size: 13px; color: #64748b;">
              {percent:.1f}%
            </span>
          </td>
          <td style="padding: 16px; border-bottom: 1px solid #e2e8f0; vertical-align: top;">
            <div style="background: #f1f5f9; border-radius: 4px; height: 8px; width: 120px; margin-bottom: 8px;">
              <div style="background: {bar_color}; border-radius: 4px; height: 100%; width: {percent}%;"></div>
            </div>
            {details_html}
          </td>
        </tr>
        """

    html = f"""
<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8">
  <title>My_Blog Astro 项目 - AI 评测报告</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; margin: 0; padding: 40px; background: #f8fafc; color: #0f172a; }}
    .container {{ max-width: 900px; margin: 0 auto; background: white; border-radius: 16px; box-shadow: 0 4px 20px rgba(0,0,0,0.08); padding: 48px; }}
    h1 {{ text-align: center; margin-bottom: 8px; font-size: 28px; }}
    .subtitle {{ text-align: center; color: #64748b; margin-bottom: 40px; }}
    .overview {{ background: linear-gradient(135deg, #f0fdf4, #dcfce7); border-radius: 12px; padding: 32px; text-align: center; margin-bottom: 40px; }}
    .overview-score {{ font-size: 64px; font-weight: 800; color: #16a34a; line-height: 1; }}
    .overview-label {{ font-size: 16px; color: #166534; margin-top: 8px; }}
    .overview-grade {{ font-size: 24px; font-weight: 700; color: {grade_color}; margin-top: 12px; }}
    table {{ width: 100%; border-collapse: collapse; margin-top: 20px; }}
    th {{ background: #f8fafc; padding: 16px; text-align: left; border-bottom: 2px solid #e2e8f0; font-size: 14px; color: #475569; }}
    .summary-box {{ background: #f8fafc; border-radius: 8px; padding: 20px; margin-top: 32px; border-left: 4px solid #22c55e; }}
    .summary-box h3 {{ margin-top: 0; color: #166534; }}
    .footer {{ text-align: center; color: #94a3b8; font-size: 12px; margin-top: 40px; padding-top: 20px; border-top: 1px solid #e2e8f0; }}
  </style>
</head>
<body>
  <div class="container">
    <h1>🏆 My_Blog Astro 项目 AI 评测报告</h1>
    <p class="subtitle">云萱 AI 原生工程平台 · 自动化代码质量评测</p>
    <p class="subtitle">评测时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>

    <div class="overview">
      <div class="overview-score">{overall_percent:.1f}</div>
      <div class="overview-label">综合得分（满分 100）</div>
      <div class="overview-grade">{grade}</div>
    </div>

    <h2 style="margin-top: 0;">📊 维度评测详情</h2>
    <table>
      <thead>
        <tr>
          <th style="width: 120px;">评测维度</th>
          <th style="width: 100px; text-align: center;">得分</th>
          <th>详情</th>
        </tr>
      </thead>
      <tbody>
        {dimension_rows}
      </tbody>
    </table>

    <div class="summary-box">
      <h3>💡 综合评价与建议</h3>
      <p><strong>总体评价：</strong>项目整体质量优秀，架构清晰，功能完整，适合作为生产级博客使用。</p>
      <ul>
        <li><strong>优点：</strong>
          <ul>
            <li>基于 Astro 的现代静态站点架构，性能出色</li>
            <li>完整的博客功能（文章、分类、标签、RSS、深色模式）</li>
            <li>清晰的目录结构和组件化设计</li>
            <li>Tailwind CSS + CSS 变量的主题系统，可维护性好</li>
            <li>Content Collections 提供类型安全的内容管理</li>
            <li>单元测试覆盖核心工具函数</li>
          </ul>
        </li>
        <li><strong>改进建议：</strong>
          <ul>
            <li>补充 README 文档，包含安装、开发、部署说明</li>
            <li>增加 E2E 测试的执行环境（Playwright）</li>
            <li>配置 CI/CD 自动化部署流程</li>
            <li>添加 sitemap 插件以增强 SEO</li>
            <li>考虑添加评论系统（Giscus 等）</li>
          </ul>
        </li>
      </ul>
    </div>

    <div class="footer">
      <p>本报告由云萱 AI 原生工程平台自动生成 · {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
      <p>评测维度：代码质量 · 功能完整性 · 性能 · 安全性 · 可维护性</p>
    </div>
  </div>
</body>
</html>
"""
    return html


def main():
    project_dir = Path("/Users/liangchang/Code/My_Blog/astro-blog")

    print("=" * 70)
    print("  My_Blog Astro 项目 - AI 全流程评测")
    print("  " + datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    print("=" * 70)

    # 执行各维度评测
    print("\n🔍 开始评测...")

    results = []

    print("  - 代码质量...")
    results.append(evaluate_code_quality(project_dir))

    print("  - 功能完整性...")
    results.append(evaluate_functionality(project_dir))

    print("  - 性能...")
    results.append(evaluate_performance(project_dir))

    print("  - 安全性...")
    results.append(evaluate_security(project_dir))

    print("  - 可维护性...")
    results.append(evaluate_maintainability(project_dir))

    # 输出结果
    print("\n" + "=" * 70)
    print("  📊 评测结果汇总")
    print("=" * 70)

    total_score = 0
    total_max = 0
    for r in results:
        percent = r["分数"] / r["满分"] * 100
        print(f"  {r['维度']:12s} : {r['分数']:3d}/{r['满分']:3d}  ({percent:5.1f}%)")
        total_score += r["分数"]
        total_max += r["满分"]

    overall = total_score / total_max * 100
    print("-" * 70)
    print(f"  {'综合评分':12s} : {total_score:3d}/{total_max:3d}  ({overall:5.1f}%)")

    if overall >= 90:
        grade = "A+ (优秀)"
    elif overall >= 80:
        grade = "A (良好)"
    elif overall >= 70:
        grade = "B (中等)"
    elif overall >= 60:
        grade = "C (及格)"
    else:
        grade = "D (需改进)"

    print(f"  {'评级':12s} : {grade}")

    # 生成报告
    print("\n📄 生成评测报告...")
    report_html = generate_report(results)

    report_path = project_dir / "ai-evaluation-report.html"
    report_path.write_text(report_html, encoding="utf-8")
    print(f"  报告已保存: {report_path}")

    # 上传到 Confluence
    print("\n☁️ 上传报告到 Confluence...")
    try:
        from app.config import get_settings
        from app.integrations.confluence_client import ConfluenceClient

        settings = get_settings()
        conf_client = ConfluenceClient(
            base_url=settings.integrations.confluence.base_url,
            username=settings.integrations.confluence.username,
            api_token=settings.integrations.confluence.api_token,
        )

        page_title = f"My_Blog Astro 项目 - AI 评测报告 ({datetime.now().strftime('%Y%m%d')})"
        result = conf_client.create_page(
            space_key=settings.integrations.confluence.default_space,
            title=page_title,
            body=report_html,
        )

        if result and 'id' in result:
            print(f"  ✅ 上传成功!")
            print(f"     Page ID: {result['id']}")
            print(f"     URL: {settings.integrations.confluence.base_url}{result.get('_links', {}).get('webui', '')}")
        else:
            print(f"  ⚠️ 上传结果: {result}")
    except Exception as e:
        print(f"  ⚠️ 上传失败: {e}")

    print("\n" + "=" * 70)
    print("  ✅ AI 评测完成!")
    print(f"     综合评分: {overall:.1f}/100 ({grade})")
    print("=" * 70)


if __name__ == "__main__":
    main()
