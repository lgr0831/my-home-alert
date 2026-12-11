"""GH 청약센터(apply.gh.or.kr) 공고 목록 크롤러.

GH는 공식 API가 없어서 목록 페이지 표를 읽습니다. 표 구조가 바뀌어도
최대한 버티도록 '머리글 이름'으로 칸을 찾고, 못 찾으면 행 안의 날짜를 순서대로 씁니다.
한 건도 못 읽으면 실패로 처리해 '수집 실패' 알림이 가게 합니다.
"""
from __future__ import annotations

import re
import time

from bs4 import BeautifulSoup

from ..model import Notice, find_dates, parse_date, stable_id
from . import SourceError, get, session

BASE = "https://apply.gh.or.kr"


def _parser() -> str:
    try:
        import html5lib  # noqa: F401  (닫는 </td>가 빠진 표도 제대로 읽음)
        return "html5lib"
    except ImportError:
        return "html.parser"


def fetch(cfg: dict) -> list[Notice]:
    gcfg = cfg.get("gh", {})
    s = session()
    s.headers["Referer"] = BASE + "/"
    out: dict[str, Notice] = {}
    errors = []
    for lst in gcfg.get("list_urls", []):
        for page in range(1, int(gcfg.get("pages", 2)) + 1):
            try:
                r = get(s, lst["url"], params={"pageIndex": page})
                if r.status_code != 200:
                    raise SourceError(f"HTTP {r.status_code}")
                r.encoding = r.apparent_encoding or "utf-8"
                rows = parse_list(r.text, lst["url"], lst.get("name", ""))
            except SourceError as e:
                errors.append(f"{lst.get('name')}: {e}")
                break
            for n in rows:
                out[n.uid] = n
            if not rows:
                break
            time.sleep(1.5)
    if not out:
        raise SourceError("GH 목록에서 공고를 한 건도 읽지 못함 " + "; ".join(errors))
    return list(out.values())


HEADER_MAP = {
    "title": ("공고명", "제목", "공고 명"),
    "posted": ("공고일", "게시일", "등록일", "공고게시일"),
    "period": ("접수기간", "신청기간", "청약기간", "접수 기간"),
    "end": ("마감", "접수마감"),
    "status": ("상태", "진행", "진행상태"),
    "type": ("유형", "구분", "공급유형"),
    "region": ("지역", "시군", "소재지"),
}


def _col_index(headers: list[str]) -> dict[str, int]:
    idx = {}
    for key, names in HEADER_MAP.items():
        for i, h in enumerate(headers):
            if any(nm in h for nm in names):
                idx.setdefault(key, i)
    return idx


_ID_RE = re.compile(r"['\"]?(\d{6,})['\"]?")


def parse_list(html: str, list_url: str, list_name: str = "") -> list[Notice]:
    soup = BeautifulSoup(html, _parser())
    out = []
    for table in soup.find_all("table"):
        headers = [th.get_text(" ", strip=True) for th in table.find_all("th")]
        idx = _col_index(headers)
        body = table.find("tbody") or table
        for tr in body.find_all("tr"):
            tds = tr.find_all("td")
            if len(tds) < 3:
                continue
            cells = [td.get_text(" ", strip=True) for td in tds]
            row_text = " ".join(cells)
            if "없습니다" in row_text and len(cells) <= 2:
                continue
            a = tr.find("a")
            if "title" in idx and idx["title"] < len(cells):
                title = cells[idx["title"]]
            elif a and a.get_text(strip=True):
                title = a.get_text(" ", strip=True)
            else:
                title = max(cells, key=len)
            title = re.sub(r"\s+", " ", title).strip()
            if len(title) < 6:
                continue

            # 공고번호(pbancNo) 추출: onclick/href/data-* 속성 안의 긴 숫자
            attrs = " ".join(
                str(v) for el in [tr, *tr.find_all(True)] for k, v in el.attrs.items()
                if k in ("onclick", "href") or k.startswith("data-")
            )
            m = _ID_RE.search(attrs)
            pbanc_no = m.group(1) if m else None

            posted = start = end = None
            if "posted" in idx and idx["posted"] < len(cells):
                posted = parse_date(cells[idx["posted"]])
            if "period" in idx and idx["period"] < len(cells):
                ds = find_dates(cells[idx["period"]])
                if ds:
                    start, end = ds[0], ds[-1] if len(ds) > 1 else None
            if "end" in idx and idx["end"] < len(cells) and not end:
                end = parse_date(cells[idx["end"]])
            if not (posted or start or end):
                ds = find_dates(row_text)
                if len(ds) >= 3:
                    posted, start, end = ds[0], ds[1], ds[2]
                elif len(ds) == 2:
                    start, end = ds
                elif len(ds) == 1:
                    posted = ds[0]

            status = cells[idx["status"]] if "status" in idx and idx["status"] < len(cells) else ""
            if not status:
                for word in ("접수중", "공고중", "접수예정", "접수마감", "마감", "모집중"):
                    if word in row_text:
                        status = word
                        break

            href = a.get("href") if a else None
            if href and href.startswith("/"):
                url = BASE + href
            elif href and href.startswith("http"):
                url = href
            else:
                url = list_url  # 상세는 POST 전용이라 목록으로 연결

            out.append(Notice(
                source="gh",
                source_id=pbanc_no or stable_id(title, posted or ""),
                title=title,
                url=url,
                agency="GH",
                type=(cells[idx["type"]] if "type" in idx and idx["type"] < len(cells) else list_name),
                region=(cells[idx["region"]] if "region" in idx and idx["region"] < len(cells) else "경기"),
                status=status,
                posted=posted,
                apply_start=start,
                apply_end=end,
                extra={"list": list_name},
            ))
    return out
