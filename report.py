import json
import logging
from datetime import date, datetime

from db.models import Paper

logger = logging.getLogger(__name__)


def generate_report(papers: list[Paper], output_dir: str = "reports") -> str:
    """
    生成 Markdown 格式的文献推荐报告。

    参数:
        papers: 相关论文列表
        output_dir: 报告输出目录

    返回: 报告文件路径
    """
    import os
    os.makedirs(output_dir, exist_ok=True)

    today = date.today().isoformat()
    filename = f"report_{today}.md"
    filepath = os.path.join(output_dir, filename)

    # 按期刊分组
    by_journal: dict[str, list[Paper]] = {}
    for p in papers:
        jname = p.journal_name or "未知期刊"
        by_journal.setdefault(jname, []).append(p)

    lines = []
    lines.append(f"# 文献推送报告 — {today}")
    lines.append("")
    lines.append(f"> 本次推送共 {len(papers)} 篇相关论文，涵盖 {len(by_journal)} 个期刊。")
    lines.append("")
    lines.append("---")
    lines.append("")

    # 按期刊逐一列出
    for jname in sorted(by_journal.keys()):
        papers_in_j = by_journal[jname]
        lines.append(f"## {jname} ({len(papers_in_j)} 篇)")
        lines.append("")

        for p in papers_in_j:
            _write_paper_entry(lines, p)

    lines.append("---")
    lines.append("")
    lines.append(f"*报告生成于 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*")

    with open(filepath, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    logger.info("报告已保存: %s", filepath)
    return filepath


def _write_paper_entry(lines: list[str], p: Paper):
    """写入单篇论文条目。"""
    # 标题（链接到 DOI）
    link = p.url or f"https://doi.org/{p.doi}"
    lines.append(f"### [{p.title}]({link})")
    lines.append("")

    # 作者
    try:
        authors = json.loads(p.authors) if isinstance(p.authors, str) else p.authors
    except (json.JSONDecodeError, TypeError):
        authors = []
    if authors:
        display_authors = ", ".join(authors[:5])
        if len(authors) > 5:
            display_authors += f" 等 ({len(authors)} 人)"
        lines.append(f"**作者**: {display_authors}")
    lines.append("")

    # 摘要
    if p.abstract:
        abstract = p.abstract[:500].strip()
        if len(p.abstract) > 500:
            abstract += "..."
        lines.append(f"**摘要**: {abstract}")
        lines.append("")

    # 相关性
    if p.relevance_reason:
        lines.append(f"> 🏷 {p.relevance_reason}")
        lines.append("")

    # DOI
    lines.append(f"DOI: `{p.doi}`")
    lines.append("")
    lines.append("---")
    lines.append("")
