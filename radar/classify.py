"""지역·청년 여부·등급 분류와 소스 간 중복 병합."""
from __future__ import annotations

from difflib import SequenceMatcher

from .model import Notice, norm_title

GYEONGGI_CITIES = [
    "수원", "성남", "고양", "용인", "부천", "안산", "안양", "남양주", "화성", "평택",
    "의정부", "시흥", "파주", "김포", "광명", "광주", "군포", "하남", "오산", "이천",
    "안성", "의왕", "양주", "구리", "포천", "여주", "동두천", "과천", "가평", "양평", "연천",
]
OTHER_PROVINCES = [
    "서울", "인천", "부산", "대구", "대전", "울산", "세종", "강원", "충북", "충남", "충청",
    "전북", "전남", "전라", "경북", "경남", "경상", "제주",
]

# 1 = 즉시 알림, 2 = 아침 요약, 3 = 웹에서만(청년 신청 어려움), 4 = 관심 지역 밖/제외
TIER_LABEL = {1: "즉시", 2: "요약", 3: "참고", 4: "제외"}


def _text(n: Notice) -> str:
    return " ".join([n.title, n.region, str(n.extra.get("address", ""))])


def detect_cities(text: str) -> list[str]:
    found = []
    for c in GYEONGGI_CITIES:
        if c in text:
            if c == "광주" and "경기" not in text:
                continue  # 광주광역시와 구분
            found.append(c)
    return found


def classify(n: Notice, cfg: dict) -> Notice:
    text = _text(n)
    title_type = f"{n.title} {n.type}"
    title_ns = n.title.replace(" ", "")  # '경기 북부' / '경기북부' 둘 다 잡기
    n.cities = detect_cities(text)
    tags = []

    # '[서울지역본부]'처럼 제목에 다른 시·도가 있으면 지역 칸이 '전국'이어도 전국 공고가 아님
    title_other = [p for p in OTHER_PROVINCES if p in n.title]
    nationwide = "전국" in text and not title_other
    in_province = bool(n.cities) or any(p in text for p in cfg.get("watch_provinces", ["경기"]))
    other = [p for p in OTHER_PROVINCES if p in text]
    if n.source == "gh":
        in_province = True

    excluded = any(k in title_type for k in cfg.get("exclude_keywords", [])) or any(
        k == n.type or k == n.extra.get("upp_type") for k in cfg.get("exclude_types", [])
    )

    has_youth_word = "청년" in title_type
    non_youth = any(k in title_type for k in cfg.get("non_youth_keywords", []))
    # 신혼·고령자 전용 등이 아니면 청년도 신청 가능한 것으로 봄 (놓치지 않는 쪽으로)
    n.youth = has_youth_word or not non_youth
    if has_youth_word:
        tags.append("청년")

    def title_has(key):
        return any(k.replace(" ", "") in title_ns for k in cfg.get(key, []))

    tier1_cities = set(cfg.get("tier1_cities", []))
    if excluded:
        n.tier = 4
        tags.append("임대 외")
    elif not (in_province or nationwide) or (other and not in_province and not nationwide):
        n.tier = 4
        tags.append("관심지역 밖")
    elif not n.youth:
        n.tier = 3
        tags.append("청년 대상 아님")
    elif tier1_cities.intersection(n.cities):
        n.tier = 1
    elif title_has("tier2_title_keywords"):
        n.tier = 2  # 예: [경기북부] → 수원과 먼 권역
    elif title_has("tier1_title_keywords"):
        n.tier = 1  # 예: [경기남부] → 수원·용인·화성 등 관할
    elif nationwide and cfg.get("nationwide_youth_is_tier1", True):
        n.tier = 1
        tags.append("전국")
    elif has_youth_word and not n.cities and in_province:
        # 'OO시 외 14개 지역'처럼 제목에 지역이 없는 경기 청년 공고는 수원 포함 가능성이 있어 즉시 알림
        n.tier = 1
        tags.append("지역 여러 곳")
    else:
        n.tier = 2
    n.tags = tags
    return n


PRIORITY = {"gh": 0, "lh": 1, "myhome": 2, "applyhome": 3}
FILL_FIELDS = ("type", "region", "status", "posted", "apply_start", "apply_end")


def canon_agency(name: str) -> str:
    s = (name or "").replace(" ", "")
    if "LH" in s.upper() or "토지주택" in s:
        return "LH"
    if s.upper().startswith("GH") or "경기주택" in s:
        return "GH"
    if s.upper().startswith("SH") or "서울주택" in s:
        return "SH"
    return s


def _same(a: Notice, b: Notice) -> bool:
    if a.source == b.source:
        return False
    ca, cb = canon_agency(a.agency), canon_agency(b.agency)
    if ca and cb and ca != cb:
        return False
    ta, tb = norm_title(a.title), norm_title(b.title)
    if not ta or not tb:
        return False
    if ta in tb or tb in ta:
        ratio = 1.0 if min(len(ta), len(tb)) >= 8 else 0
    else:
        ratio = SequenceMatcher(None, ta, tb).ratio()
    if ratio < 0.86:
        return False
    if a.posted and b.posted:
        from datetime import date
        da, db = date.fromisoformat(a.posted), date.fromisoformat(b.posted)
        if abs((da - db).days) > 14:
            return False
    return True


def merge(notices: list[Notice]) -> list[dict]:
    """같은 공고가 여러 소스에 있으면 하나로 합침. 반환: dict(공고 + also=[다른 소스 uid·url])."""
    notices = sorted(notices, key=lambda n: PRIORITY.get(n.source, 9))
    groups: list[list[Notice]] = []
    for n in notices:
        for g in groups:
            if any(_same(n, m) for m in g):
                g.append(n)
                break
        else:
            groups.append([n])
    out = []
    for g in groups:
        main = g[0]
        for other in g[1:]:
            # 접수 시작·마감은 한 소스에서 짝으로 가져와야 일정이 섞이지 않음
            if not main.apply_start and other.apply_start and other.apply_end:
                main.apply_start, main.apply_end = other.apply_start, other.apply_end
            for f in FILL_FIELDS:
                if not getattr(main, f) and getattr(other, f):
                    setattr(main, f, getattr(other, f))
            for k, v in other.extra.items():
                main.extra.setdefault(k, v)
        d = main.to_dict()
        d["also"] = [{"uid": o.uid, "source": o.source, "url": o.url} for o in g[1:]]
        out.append(d)
    return out
