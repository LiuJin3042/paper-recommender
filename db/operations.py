import json
import logging
from datetime import date, datetime
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from .models import Base, Journal, FetchLog, Paper

logger = logging.getLogger(__name__)

_engine = None


def init_db(db_path="papers.db"):
    global _engine
    _engine = create_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(_engine)
    logger.info(f"数据库初始化完成: {db_path}")
    return _engine


def get_session() -> Session:
    if _engine is None:
        raise RuntimeError("数据库未初始化, 请先调用 init_db()")
    return Session(_engine)


def sync_journals_from_config(journals_config: list) -> dict[str, Journal]:
    """根据配置同步期刊表，返回 issn -> Journal 的映射。"""
    session = get_session()
    mapping = {}
    for jc in journals_config:
        existing = session.query(Journal).filter_by(issn=jc["issn"]).first()
        if existing:
            existing.name = jc["name"]
            existing.enabled = jc.get("enabled", True)
        else:
            existing = Journal(
                name=jc["name"],
                issn=jc["issn"],
                enabled=jc.get("enabled", True),
                config=json.dumps(jc.get("config", {})),
            )
            session.add(existing)
        mapping[jc["issn"]] = existing
    session.commit()
    return mapping


def get_enabled_journals() -> list[Journal]:
    session = get_session()
    return session.query(Journal).filter_by(enabled=True).all()


def upsert_paper(data: dict) -> Paper | None:
    """插入或跳过论文（按 DOI 去重）。返回 Paper 或 None。"""
    session = get_session()
    doi = data.get("doi", "").strip()
    if not doi:
        return None

    existing = session.query(Paper).filter_by(doi=doi).first()
    if existing:
        return None

    paper = Paper(
        doi=doi,
        title=data.get("title", ""),
        abstract=data.get("abstract", ""),
        authors=json.dumps(data.get("authors", []), ensure_ascii=False),
        journal_name=data.get("journal_name", ""),
        published_date=data.get("published_date"),
        url=data.get("url", f"https://doi.org/{doi}"),
    )
    session.add(paper)
    session.commit()
    return paper


def log_fetch(journal: Journal, from_date: date, to_date: date, paper_count: int):
    session = get_session()
    log = FetchLog(
        journal_id=journal.id,
        from_date=from_date,
        to_date=to_date,
        paper_count=paper_count,
    )
    session.add(log)
    session.commit()


def get_last_fetch_date(journal: Journal) -> date | None:
    session = get_session()
    log = (
        session.query(FetchLog)
        .filter_by(journal_id=journal.id)
        .order_by(FetchLog.to_date.desc())
        .first()
    )
    return log.to_date if log else None


def get_unjudged_papers() -> list[Paper]:
    """获取尚未经 DeepSeek 判定相关性的论文。"""
    session = get_session()
    return session.query(Paper).filter(Paper.is_relevant.is_(None)).all()


def update_relevance(paper_id: int, is_relevant: bool, reason: str = ""):
    session = get_session()
    paper = session.query(Paper).filter_by(id=paper_id).first()
    if paper:
        paper.is_relevant = is_relevant
        paper.relevance_reason = reason
        session.commit()


def get_relevant_papers(days: int | None = None) -> list[Paper]:
    session = get_session()
    q = session.query(Paper).filter_by(is_relevant=True)
    if days:
        cutoff = datetime.now().date()
        q = q.filter(Paper.created_at >= cutoff)
    return q.order_by(Paper.created_at.desc()).all()


def get_paper_stats() -> dict:
    session = get_session()
    total = session.query(Paper).count()
    relevant = session.query(Paper).filter_by(is_relevant=True).count()
    irrelevant = session.query(Paper).filter_by(is_relevant=False).count()
    unjudged = session.query(Paper).filter(Paper.is_relevant.is_(None)).count()
    return {"total": total, "relevant": relevant, "irrelevant": irrelevant, "unjudged": unjudged}
