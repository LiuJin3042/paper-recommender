from abc import ABC, abstractmethod
from datetime import date


class BaseFetcher(ABC):
    """论文抓取器基类，便于扩展 RSS、ArXiv 等其他来源。"""

    @abstractmethod
    def fetch(self, issn: str, from_date: date, to_date: date, max_papers: int = 50) -> list[dict]:
        """
        抓取指定 ISSN 期刊在日期范围内的论文。

        返回: [{"doi": "...", "title": "...", "abstract": "...", "authors": [...],
                "journal_name": "...", "published_date": date, "url": "..."}, ...]
        """
        ...
