#!/usr/bin/env python3
"""文献推送器 GUI — 基于 Streamlit 的交互式文献管理界面。"""

import json
import logging
import os
import sys
import time
from datetime import date, timedelta

import streamlit as st
import yaml

# 将项目根目录添加到 path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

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
from db.models import Journal, Paper, FetchLog
from db.operations import get_session
from fetchers.crossref import CrossrefFetcher
from filter import filter_papers, _build_system_prompt
from report import generate_report

setup_logging(level=logging.WARNING)

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.yaml")

# ---- 页面配置 ----
st.set_page_config(
    page_title="文献推送器",
    page_icon="📚",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---- 数据库初始化 ----
@st.cache_resource
def get_db():
    init_db()

def load_config():
    if not os.path.exists(CONFIG_PATH):
        return {"journals": [], "deepseek": {}, "fetch": {"lookback_days": 14}}
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)

def save_config(config: dict):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        yaml.safe_dump(config, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
    st.cache_data.clear()

def sync_journals():
    config = load_config()
    init_db()
    sync_journals_from_config(config.get("journals", []))

# ---- 侧边栏 ----
def render_sidebar():
    st.sidebar.title("📚 文献推送器")
    st.sidebar.caption("表面物理 · PLD 薄膜 · 强关联电子体系")

    config = load_config()

    # API Key
    with st.sidebar.expander("🔑 DeepSeek API", expanded=False):
        current_key = config.get("deepseek", {}).get("api_key", "")
        env_key = os.environ.get("DEEPSEEK_API_KEY", "")
        if env_key:
            st.success("已从环境变量读取")
        api_key = st.text_input(
            "API Key",
            value="" if env_key else current_key,
            type="password",
            placeholder="sk-...",
            help="留空则使用环境变量 DEEPSEEK_API_KEY",
        )
        if api_key and api_key != current_key:
            config.setdefault("deepseek", {})["api_key"] = api_key
            save_config(config)

    st.sidebar.divider()

    # 抓取参数
    st.sidebar.subheader("📥 抓取设置")
    lookback = config.get("fetch", {}).get("lookback_days", 14)
    days = st.sidebar.slider("回溯天数", 1, 90, lookback, help="从今天往回查多少天")

    # 期刊选择
    journals_config = config.get("journals", [])
    enabled_names = [j["name"] for j in journals_config if j.get("enabled", True)]

    all_selected = st.sidebar.checkbox("全选期刊", value=True)
    if all_selected:
        selected_journals = enabled_names
    else:
        selected_journals = st.sidebar.multiselect(
            "选择期刊", enabled_names, default=enabled_names[:3] if enabled_names else []
        )

    # 抓取按钮
    fetch_col1, fetch_col2 = st.sidebar.columns(2)
    with fetch_col1:
        do_fetch = st.button("🔍 抓取论文", type="primary", use_container_width=True)
    with fetch_col2:
        no_filter = st.checkbox("跳过 AI", help="仅抓取，不调用 DeepSeek 判定")

    if do_fetch:
        run_fetch(selected_journals, days, no_filter, config)

    st.sidebar.divider()

    # 研究兴趣配置
    with st.sidebar.expander("🎯 研究兴趣", expanded=False):
        interests = config.get("research_interests", {})
        changed = False

        new_field = st.text_input(
            "核心领域",
            value=interests.get("field", ""),
            placeholder="例如: 表面物理与凝聚态物理",
            key="ri_field",
        )
        if new_field != interests.get("field", ""):
            interests["field"] = new_field
            changed = True

        st.caption("技术方法（一行一个）")
        tech_text = "\n".join(interests.get("techniques", []))
        new_tech = st.text_area(
            "技术方法",
            value=tech_text,
            height=100,
            placeholder="脉冲激光沉积 (PLD)\n单晶薄膜生长\n...",
            label_visibility="collapsed",
            key="ri_tech",
        )
        new_techniques = [t.strip() for t in new_tech.split("\n") if t.strip()]
        if new_techniques != interests.get("techniques", []):
            interests["techniques"] = new_techniques
            changed = True

        st.caption("物理现象（一行一个）")
        phen_text = "\n".join(interests.get("phenomena", []))
        new_phen = st.text_area(
            "物理现象",
            value=phen_text,
            height=100,
            placeholder="磁性/自旋电子学\n超导\n...",
            label_visibility="collapsed",
            key="ri_phen",
        )
        new_phenomena = [p.strip() for p in new_phen.split("\n") if p.strip()]
        if new_phenomena != interests.get("phenomena", []):
            interests["phenomena"] = new_phenomena
            changed = True

        st.caption("附加包含条件（判定时也会标记相关）")
        inc_text = "\n".join(interests.get("inclusions", []))
        new_inc = st.text_area(
            "包含条件",
            value=inc_text,
            height=80,
            placeholder="涉及氧化物薄膜...也标记为相关",
            label_visibility="collapsed",
            key="ri_inc",
        )
        new_inclusions = [t.strip() for t in new_inc.split("\n") if t.strip()]
        if new_inclusions != interests.get("inclusions", []):
            interests["inclusions"] = new_inclusions
            changed = True

        st.caption("排除条件（通常不相关）")
        exc_text = "\n".join(interests.get("exclusions", []))
        new_exc = st.text_area(
            "排除条件",
            value=exc_text,
            height=80,
            placeholder="纯粹有机材料...通常不相关",
            label_visibility="collapsed",
            key="ri_exc",
        )
        new_exclusions = [t.strip() for t in new_exc.split("\n") if t.strip()]
        if new_exclusions != interests.get("exclusions", []):
            interests["exclusions"] = new_exclusions
            changed = True

        if changed:
            config["research_interests"] = interests
            save_config(config)
            st.success("已保存 ✓")

        st.caption(f"提示词预览: {len(_build_system_prompt(interests))} 字符")

    st.sidebar.divider()

    # 统计
    stats = get_paper_stats()
    st.sidebar.metric("总论文", stats["total"])
    cols = st.sidebar.columns(3)
    cols[0].metric("相关", stats["relevant"], delta=None)
    cols[1].metric("不相关", stats["irrelevant"], delta=None)
    cols[2].metric("待判定", stats["unjudged"], delta=None)

    return config


def run_fetch(selected_journals: list[str], days: int, no_filter: bool, config: dict):
    """执行抓取和过滤流程，带进度条。"""
    init_db()
    sync_journals_from_config(config.get("journals", []))

    to_date = date.today()
    from_date = to_date - timedelta(days=days)
    journals = get_enabled_journals()

    # 筛选
    if selected_journals:
        journals = [j for j in journals if j.name in selected_journals]

    if not journals:
        st.warning("没有选中的期刊")
        return

    # 抓取
    fetcher = CrossrefFetcher()
    max_papers = config.get("fetch", {}).get("max_papers_per_journal", 50)
    total_new = 0

    progress = st.progress(0, "正在抓取...")
    status = st.empty()

    for i, journal in enumerate(journals):
        status.text(f"抓取 {journal.name} ({journal.issn})...")
        last = get_last_fetch_date(journal)
        eff_from = last + timedelta(days=1) if last else from_date
        if eff_from > to_date:
            continue

        papers_data = fetcher.fetch(journal.issn, eff_from, to_date, max_papers)
        new_count = 0
        for pd_data in papers_data:
            paper = upsert_paper(pd_data)
            if paper:
                new_count += 1
        log_fetch(journal, eff_from, to_date, new_count)
        total_new += new_count
        progress.progress((i + 1) / len(journals))

    status.text(f"抓取完成，共新增 {total_new} 篇论文")
    time.sleep(1)
    status.empty()
    progress.empty()

    # AI 过滤
    if not no_filter:
        unjudged = get_unjudged_papers()
        if unjudged:
            progress = st.progress(0, f"DeepSeek 正在判定 {len(unjudged)} 篇...")
            try:
                results = filter_papers(unjudged, config.get("deepseek", {}), config.get("research_interests"))
                for paper_id, (is_relevant, reason) in results.items():
                    update_relevance(paper_id, is_relevant, reason)
                progress.progress(1.0, "判定完成 ✓")
            except ValueError as e:
                st.error(str(e))
            time.sleep(1)
            progress.empty()

    # 生成报告
    relevant = get_relevant_papers()
    if relevant:
        generate_report(relevant)

    st.rerun()


# ---- 标签页1: 推荐报告 ----
def render_report_tab():
    st.header("📄 推荐报告")

    relevant = get_relevant_papers()
    if not relevant:
        st.info("暂无相关论文推荐。请先在侧边栏执行「抓取论文」。")
        return

    # 顶部统计
    journals_in_report = list(set(p.journal_name for p in relevant if p.journal_name))
    st.write(f"共 **{len(relevant)}** 篇相关论文，来自 **{len(journals_in_report)}** 个期刊")

    # 期刊过滤
    all_journals = ["全部"] + sorted(journals_in_report)
    selected_journal = st.selectbox("按期刊筛选", all_journals)

    papers = relevant
    if selected_journal != "全部":
        papers = [p for p in papers if p.journal_name == selected_journal]

    # 逐篇渲染
    for p in papers:
        with st.container(border=True):
            link = p.url or f"https://doi.org/{p.doi}"
            st.markdown(f"### [{p.title}]({link})")

            # 作者
            authors = []
            if isinstance(p.authors, str):
                try:
                    authors = json.loads(p.authors)
                except (json.JSONDecodeError, TypeError):
                    pass
            if authors:
                st.caption("**作者**: " + ", ".join(authors[:6]) + ("..." if len(authors) > 6 else ""))

            # 摘要
            if p.abstract:
                with st.expander("摘要"):
                    st.write(p.abstract[:600])

            # 元信息行
            col1, col2, col3 = st.columns([2, 1, 1])
            with col1:
                if p.relevance_reason:
                    st.caption(f"🏷 {p.relevance_reason}")
            with col2:
                st.caption(f"📰 {p.journal_name}")
            with col3:
                st.caption(f"DOI: `{p.doi}`")


# ---- 标签页2: 论文数据库 ----
def render_database_tab():
    st.header("📚 论文数据库")

    session = get_session()

    # 过滤栏
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        search = st.text_input("🔍 标题/DOI 搜索", placeholder="输入关键词...")
    with col2:
        relevance_filter = st.selectbox("相关性", ["全部", "相关", "不相关", "未判定"])
    with col3:
        journal_names = [""] + sorted(
            [r[0] for r in session.query(Paper.journal_name).distinct().all() if r[0]]
        )
        journal_filter = st.selectbox("期刊", journal_names, format_func=lambda x: x or "全部")
    with col4:
        sort_by = st.selectbox("排序", ["新增时间↓", "发表日期↓", "标题"])

    # 构建查询
    q = session.query(Paper)
    if search:
        q = q.filter(
            (Paper.title.contains(search)) | (Paper.doi.contains(search))
        )
    if relevance_filter == "相关":
        q = q.filter_by(is_relevant=True)
    elif relevance_filter == "不相关":
        q = q.filter_by(is_relevant=False)
    elif relevance_filter == "未判定":
        q = q.filter(Paper.is_relevant.is_(None))
    if journal_filter:
        q = q.filter_by(journal_name=journal_filter)

    # 排序
    if sort_by == "新增时间↓":
        q = q.order_by(Paper.created_at.desc())
    elif sort_by == "发表日期↓":
        q = q.order_by(Paper.published_date.desc().nullslast())
    else:
        q = q.order_by(Paper.title)

    total = q.count()
    st.caption(f"共 {total} 篇")

    # 分页
    page_size = 20
    page = st.number_input("页码", 1, max(1, (total + page_size - 1) // page_size), 1, label_visibility="collapsed")
    papers = q.offset((page - 1) * page_size).limit(page_size).all()

    # 表格
    rows = []
    for p in papers:
        rel_icon = {"True": "✅", "False": "❌", "None": "❓"}.get(str(p.is_relevant), "❓")
        title_short = (p.title or "")[:80] + ("..." if len(p.title or "") > 80 else "")
        rows.append({
            "": rel_icon,
            "标题": title_short,
            "期刊": p.journal_name or "",
            "DOI": p.doi or "",
            "判定": p.relevance_reason or "",
        })

    if rows:
        import pandas as pd
        df = pd.DataFrame(rows)

        # 可点击选择
        event = st.dataframe(
            df,
            use_container_width=True,
            hide_index=True,
            column_config={
                "": st.column_config.Column(width="small"),
                "标题": st.column_config.Column(width="large"),
                "期刊": st.column_config.Column(width="medium"),
                "DOI": st.column_config.Column(width="small"),
                "判定": st.column_config.Column(width="medium"),
            },
        )

        # 展开查看详情
        selected_doi = st.selectbox(
            "点击 DOI 查看详情",
            [""] + [p.doi for p in papers],
            format_func=lambda d: d or "— 选择一篇论文 —",
            label_visibility="collapsed",
        )
        if selected_doi:
            paper = session.query(Paper).filter_by(doi=selected_doi).first()
            if paper:
                with st.container(border=True):
                    st.markdown(f"### {paper.title}")
                    try:
                        authors = json.loads(paper.authors)
                    except (json.JSONDecodeError, TypeError):
                        authors = []
                    st.caption("**作者**: " + ", ".join(authors))
                    st.caption(f"**期刊**: {paper.journal_name} | **DOI**: `{paper.doi}`")
                    if paper.abstract:
                        st.markdown("**摘要**")
                        st.write(paper.abstract)
                    if paper.relevance_reason:
                        st.info(f"🏷 {paper.relevance_reason}")
                    st.markdown(f"[查看原文]({paper.url or 'https://doi.org/' + paper.doi})")

    session.close()


# ---- 标签页3: 期刊管理 ----
def render_journals_tab():
    st.header("📰 期刊管理")

    session = get_session()
    journals = session.query(Journal).order_by(Journal.name).all()

    st.caption(f"共 {len(journals)} 个期刊")

    # 现有期刊表格
    for j in journals:
        col1, col2, col3, col4, col5 = st.columns([2, 1, 1, 1, 1])
        with col1:
            st.write(f"**{j.name}**")
            st.caption(f"ISSN: {j.issn}")
        with col2:
            st.caption(f"ID: {j.id}")
        with col3:
            enabled = st.checkbox("启用", j.enabled, key=f"en_{j.id}")
            if enabled != j.enabled:
                j.enabled = enabled
                session.commit()
                # 同步回 config.yaml
                config = load_config()
                for jc in config.get("journals", []):
                    if jc["issn"] == j.issn:
                        jc["enabled"] = enabled
                        break
                save_config(config)
        with col4:
            fetch_count = session.query(FetchLog).filter_by(journal_id=j.id).count()
            st.caption(f"抓取 {fetch_count} 次")
        with col5:
            if st.button("🗑 删除", key=f"del_{j.id}"):
                # 从 config 中删除
                config = load_config()
                config["journals"] = [jc for jc in config.get("journals", []) if jc["issn"] != j.issn]
                save_config(config)
                # 从数据库中删除
                session.delete(j)
                session.commit()
                st.rerun()

    st.divider()

    # 添加新期刊
    st.subheader("➕ 添加期刊")
    with st.form("add_journal"):
        col1, col2 = st.columns(2)
        with col1:
            new_name = st.text_input("期刊名称", placeholder="例如: Nature Electronics")
        with col2:
            new_issn = st.text_input("ISSN", placeholder="例如: 2520-1131")
        submitted = st.form_submit_button("添加", type="primary")
        if submitted and new_name and new_issn:
            # 检查 ISSN 格式 (NNNN-NNNN)
            import re as _re
            if not _re.match(r"^\d{4}-\d{3}[\dX]$", new_issn):
                st.error("ISSN 格式应为 NNNN-NNNN，例如 0028-0836")
            else:
                existing = session.query(Journal).filter_by(issn=new_issn).first()
                if existing:
                    st.error(f"ISSN {new_issn} 已存在 ({existing.name})")
                else:
                    # 保存到数据库
                    journal = Journal(name=new_name, issn=new_issn, enabled=True)
                    session.add(journal)
                    session.commit()
                    # 保存到 config
                    config = load_config()
                    config.setdefault("journals", []).append({
                        "name": new_name, "issn": new_issn, "enabled": True
                    })
                    save_config(config)
                    st.success(f"已添加 {new_name}")
                    st.rerun()

    session.close()


# ---- 主入口 ----
def main():
    get_db()
    sync_journals()

    config = render_sidebar()

    tab1, tab2, tab3 = st.tabs(["📄 推荐报告", "📚 论文数据库", "📰 期刊管理"])

    with tab1:
        render_report_tab()
    with tab2:
        render_database_tab()
    with tab3:
        render_journals_tab()


if __name__ == "__main__":
    main()
