"""공고 공통 모델과 날짜/문자열 유틸."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field, asdict
from datetime import date, datetime, timedelta, timezone
from typing import Optional

KST = timezone(timedelta(hours=9))


def now_kst() -> datetime:
    return datetime.now(KST)


def today_kst() -> date:
    return now_kst().date()


_DATE_RE = re.compile(r"(20\d{2})[.\-/년\s]*(\d{1,2})[.\-/월\s]*(\d{1,2})")


def parse_date(value) -> Optional[str]:
    """'2026.01.05', '20260105', '2026-01-05 10:00', '2026년 1월 5일' → '2026-01-05'."""
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    if re.fullmatch(r"\d{8}(\d{6})?", s):
        s = f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    m = _DATE_RE.search(s)
    if not m:
        return None
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        return None


def find_dates(text: str) -> list[str]:
    out = []
    for m in _DATE_RE.finditer(text or ""):
        try:
            out.append(date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat())
        except ValueError:
            pass
    return out


def norm_title(title: str) -> str:
    """중복 판정용 제목 정규화: 괄호 속 부가설명·공백·기호 제거."""
    t = title or ""
    t = re.sub(r"\[[^\]]*\]", "", t)
    t = re.sub(r"[\s\-_·,.()（）「」『』<>〈〉\"'’‘“”]", "", t)
    t = t.replace("모집공고", "").replace("공고", "")
    return t.lower()


def pick(d: dict, *keys, default=None):
    """여러 후보 키 중 처음으로 값이 있는 것 반환 (API 필드명이 바뀌어도 버티도록)."""
    for k in keys:
        if k in d and d[k] not in (None, "", " "):
            return d[k]
    lower = {str(k).lower(): v for k, v in d.items()}
    for k in keys:
        v = lower.get(k.lower())
        if v not in (None, "", " "):
            return v
    return default


@dataclass
class Notice:
    source: str                 # lh | myhome | gh | applyhome
    source_id: str              # 소스 내 고유 ID
    title: str
    url: str
    agency: str = ""            # LH, GH, SH, 민간 등
    type: str = ""              # 행복주택, 매입임대 ...
    region: str = ""            # '경기도 수원시' 등 자유 텍스트
    status: str = ""            # 공고중/접수중/접수마감 ...
    posted: Optional[str] = None      # 공고일 YYYY-MM-DD
    apply_start: Optional[str] = None # 접수 시작
    apply_end: Optional[str] = None   # 접수 마감
    extra: dict = field(default_factory=dict)

    # 분류 결과 (classify.py가 채움)
    tier: int = 3
    cities: list = field(default_factory=list)
    youth: bool = False
    tags: list = field(default_factory=list)

    @property
    def uid(self) -> str:
        return f"{self.source}:{self.source_id}"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["uid"] = self.uid
        return d

    @staticmethod
    def from_dict(d: dict) -> "Notice":
        d = dict(d)
        d.pop("uid", None)
        d.pop("also", None)
        d.pop("first_seen", None)
        return Notice(**{k: v for k, v in d.items() if k in Notice.__dataclass_fields__})


def stable_id(*parts) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:16]
