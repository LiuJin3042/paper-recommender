#!/usr/bin/env python3
"""文献推送器 — 从各大期刊获取最新论文，通过 DeepSeek 判断相关性，生成推荐报告。"""

import argparse
import json
import logging
import os
import sys
from datetime import date, timedelta

import yaml

from utils import setup_logging
from db.operations import (
    init_db,
    sync_journals_from_config,
    get_enabled_journals,
    upsert_paper,
    log_fetch,
    get_last_fetch_date,
    get_unjudged_papers,
    update_relevance,
    get_relevant_papers,
    get_paper_stats,
)
from fetchers.crossref import CrossrefFetcher
from filter import filter_papers
from report import generate_report

logger = logging.getLogger(__name__)

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.yaml")


def load_config(path: str = CONFIG_PATH) -> dict:
    if not os.path.exists(path):
        raise FileNotFoundError(f"配置文件不存在: {path}")
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def cmd_list_journals(config: dict):
    """列出所有配置的期刊。"""
    print("\n已配置的期刊：")
    print("-" * 50)
    for j in config.get("journals", []):
        status = "✓" if j.get("enabled", True) else "✗"
        print(f"  [{status}] {j['name']:<35s}  ISSN: {j['issn']}")
    print("-" * 50)
    print(f"共 {len(config.get('journals', []))} 个期刊\n")


def cmd_fetch(config: dict, journal_filter: str | None, days: int | None, no_filter: bool = False):
    """抓取论文并完成过滤和报告生成。"""
    init_db()
    sync_journals_from_config(config.get("journals", []))

    lookback = days or config.get("fetch", {}).get("lookback_days", 14)
    to_date = date.today()
    from_date = to_date - timedelta(days=lookback)

    journals = get_enabled_journals()
    if journal_filter:
        requested = set(j.strip().lower() for j in journal_filter.split(","))
        journals = [j for j in journals if j.name.lower() in requested]
        if not journals:
            logger.error("未找到匹配的期刊: %s", journal_filter)
            sys.exit(1)

    logger.info("准备抓取 %d 个期刊, 日期范围: %s ~ %s", len(journals), from_date, to_date)

    fetcher = CrossrefFetcher()
    max_papers = config.get("fetch", {}).get("max_papers_per_journal", 50)
    total_new = 0

    for journal in journals:
        last = get_last_fetch_date(journal)
        eff_from = last + timedelta(days=1) if last else from_date
        if eff_from > to_date:
            logger.info("%s 已是最新，跳过", journal.name)
            continue

        logger.info("抓取 %s (%s)...", journal.name, journal.issn)
        papers_data = fetcher.fetch(journal.issn, eff_from, to_date, max_papers)

        new_count = 0
        for pd_data in papers_data:
            paper = upsert_paper(pd_data)
            if paper:
                new_count += 1

        log_fetch(journal, eff_from, to_date, new_count)
        logger.info("  -> %s: 获取 %d 篇, 新增 %d 篇", journal.name, len(papers_data), new_count)
        total_new += new_count

    logger.info("共新增 %d 篇论文", total_new)

    if no_filter:
        logger.info("已跳过 AI 判定（--no-filter）")

    if not no_filter:
        unjudged = get_unjudged_papers()
        if unjudged:
            logger.info("等待 DeepSeek 判定 %d 篇新论文...", len(unjudged))
            try:
                results = filter_papers(unjudged, config.get("deepseek", {}), config.get("research_interests"))
                for paper_id, (is_relevant, reason) in results.items():
                    update_relevance(paper_id, is_relevant, reason)
                logger.info("判定完成: %d 篇", len(results))
            except ValueError as e:
                logger.error(str(e))
                return
        else:
            logger.info("没有需要判定的新论文")

    relevant = get_relevant_papers()
    if relevant:
        filepath = generate_report(relevant)
        print(f"\n报告已生成: {filepath}")
        print(f"   相关论文: {len(relevant)} 篇\n")
    else:
        print("\n本次没有发现新的相关论文\n")

    stats = get_paper_stats()
    print(f"数据库统计 | 总计: {stats['total']} | 相关: {stats['relevant']} | 不相关: {stats['irrelevant']} | 待判定: {stats['unjudged']}")


def cmd_add_journal(config: dict):
    """交互式添加期刊。"""
    name = input("期刊名称: ").strip()
    issn = input("ISSN: ").strip()
    if not name or not issn:
        print("取消添加")
        return

    config.setdefault("journals", []).append({
        "name": name,
        "issn": issn,
        "enabled": True,
    })

    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        yaml.safe_dump(config, f, allow_unicode=True, default_flow_style=False, sort_keys=False)

    print(f"已添加: {name} (ISSN: {issn})")
    print("下次运行时将自动抓取该期刊的论文。")


def main():
    parser = argparse.ArgumentParser(
        description="文献推送器 — 从顶级期刊获取最新论文并用 AI 判断相关性",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python main.py                           # 抓取所有期刊，过滤，生成报告
  python main.py --journals "Nature,Science"  # 仅抓取指定期刊
  python main.py --days 7                   # 仅查看最近 7 天
  python main.py --list-journals             # 列出所有配置的期刊
  python main.py --add-journal               # 交互式添加新期刊
  python main.py --no-filter                 # 仅抓取，不用 AI 判定
        """,
    )
    parser.add_argument("--journals", "-j", type=str, help="指定期刊名称（逗号分隔）")
    parser.add_argument("--days", "-d", type=int, help="回溯天数（默认从 config 读取）")
    parser.add_argument("--list-journals", action="store_true", help="列出已配置的期刊")
    parser.add_argument("--add-journal", action="store_true", help="交互式添加新期刊")
    parser.add_argument("--no-filter", action="store_true", help="仅抓取，不调用 DeepSeek 判定")
    parser.add_argument("--verbose", "-v", action="store_true", help="详细日志")
    args = parser.parse_args()

    setup_logging(level=logging.DEBUG if args.verbose else logging.INFO)

    config = load_config()

    if args.list_journals:
        cmd_list_journals(config)
    elif args.add_journal:
        cmd_add_journal(config)
    else:
        cmd_fetch(config, args.journals, args.days, no_filter=args.no_filter)


if __name__ == "__main__":
    main()
