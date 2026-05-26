from datetime import datetime
from sqlalchemy import create_engine, Column, String, Integer, Boolean, DateTime, Date, Text, ForeignKey, UniqueConstraint
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


class Journal(Base):
    __tablename__ = "journals"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(200), nullable=False)
    issn = Column(String(20), nullable=False, unique=True)
    enabled = Column(Boolean, default=True, nullable=False)
    config = Column(Text, default="{}")  # JSON, 预留扩展

    fetch_logs = relationship("FetchLog", back_populates="journal", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Journal {self.name} ({self.issn})>"


class FetchLog(Base):
    __tablename__ = "fetch_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    journal_id = Column(Integer, ForeignKey("journals.id"), nullable=False)
    from_date = Column(Date, nullable=False)
    to_date = Column(Date, nullable=False)
    fetched_at = Column(DateTime, default=datetime.now, nullable=False)
    paper_count = Column(Integer, default=0)

    journal = relationship("Journal", back_populates="fetch_logs")

    def __repr__(self):
        return f"<FetchLog journal={self.journal.name} {self.from_date}~{self.to_date}>"


class Paper(Base):
    __tablename__ = "papers"

    id = Column(Integer, primary_key=True, autoincrement=True)
    doi = Column(String(200), unique=True, nullable=False)
    title = Column(Text, nullable=False)
    abstract = Column(Text, default="")
    authors = Column(Text, default="[]")  # JSON array of strings
    journal_name = Column(String(200), default="")
    published_date = Column(Date, nullable=True)
    url = Column(String(500), default="")
    is_relevant = Column(Boolean, nullable=True)  # None=未判定
    relevance_reason = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    def __repr__(self):
        return f"<Paper {self.doi}>"
