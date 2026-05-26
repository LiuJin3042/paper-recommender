import logging
import re
import time
from datetime import date
from urllib.parse import urlencode, urljoin

import requests

from .base import BaseFetcher

logger = logging.getLogger(__name__)

BASE_URL = "https://api.crossref.org/works"


class CrossrefFetcher(BaseFetcher):
    """通过 CrossRef API 按 ISSN 和日期范围获取论文信息。"""

    def __init__(self, polite_delay: float = 0.3):
        self.polite_delay = polite_delay

    def fetch(self, issn: str, from_date: date, to_date: date, max_papers: int = 50) -> list[dict]:
        papers = []
        cursor = "*"
        rows_per_page = min(max_papers, 100)

        params = {
            "filter": f"issn:{issn},from-pub-date:{from_date.isoformat()},until-pub-date:{to_date.isoformat()}",
            "sort": "published",
            "order": "desc",
            "rows": rows_per_page,
        }

        while len(papers) < max_papers:
            params["cursor"] = cursor
            url = f"{BASE_URL}?{urlencode(params)}"
            logger.debug("CrossRef 请求: %s", url)

            try:
                resp = requests.get(url, timeout=30)
                resp.raise_for_status()
                data = resp.json()
            except requests.RequestException as e:
                logger.error("CrossRef API 请求失败: %s", e)
                break

            items = data.get("message", {}).get("items", [])
            if not items:
                break

            for item in items:
                paper = self._parse_item(item, issn)
                if paper.get("doi"):
                    papers.append(paper)
                    if len(papers) >= max_papers:
                        break

            cursor = data.get("message", {}).get("next-cursor")
            if not cursor:
                break

            time.sleep(self.polite_delay)

        logger.info("CrossRef 从 %s 获取 %d 篇论文", issn, len(papers))
        return papers

    @staticmethod
    def _html_to_markdown(text: str) -> str:
        """将 HTML 标签转换为 Markdown 格式。"""
        if not text:
            return ""
        # HTML entities
        text = text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
        text = re.sub(r"&[a-z]+;", "", text)
        # <br> → newline
        text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
        # <i>/<em> → *italic*
        text = re.sub(r"</?(?:i|em)\b[^>]*>", "*", text)
        # <b>/<strong> → **bold**
        text = re.sub(r"</?(?:b|strong)\b[^>]*>", "**", text)
        # <sub> → ~subscript~
        text = re.sub(r"</?sub\b[^>]*>", "~", text)
        # <sup> → ^superscript^
        text = re.sub(r"</?sup\b[^>]*>", "^", text)
        # Remove any remaining XML/HTML tags
        text = re.sub(r"<[^>]+>", "", text)
        # Collapse whitespace around markdown inline formatting
        text = re.sub(r"(\S)\s+([~*^])", r"\1\2", text)
        text = re.sub(r"([~*^])\s+(\S)", r"\1\2", text)
        text = re.sub(r"\s+", " ", text)
        return text.strip()

    def _parse_item(self, item: dict, _issn: str) -> dict:
        title = ""
        titles = item.get("title") or []
        if titles:
            title = self._html_to_markdown(titles[0])

        abstract = self._html_to_markdown(item.get("abstract") or "")

        authors = []
        for a in item.get("author") or []:
            given = a.get("given", "")
            family = a.get("family", "")
            if given or family:
                authors.append(f"{family} {given}".strip())
            else:
                name = a.get("name", "")
                if name:
                    authors.append(name)

        pub_date = None
        date_parts = item.get("published-print", {}).get("date-parts")
        if not date_parts:
            date_parts = item.get("published-online", {}).get("date-parts")
        if not date_parts:
            date_parts = item.get("created", {}).get("date-parts")
        if date_parts and date_parts[0]:
            parts = date_parts[0]
            try:
                pub_date = date(parts[0], parts[1] if len(parts) > 1 else 1, parts[2] if len(parts) > 2 else 1)
            except (ValueError, TypeError):
                pass

        journal_name = ""
        containers = item.get("container-title") or []
        if containers:
            journal_name = containers[0]

        doi = item.get("DOI", "")

        return {
            "doi": doi,
            "title": title,
            "abstract": abstract,
            "authors": authors,
            "journal_name": journal_name,
            "published_date": pub_date,
            "url": f"https://doi.org/{doi}" if doi else "",
        }
