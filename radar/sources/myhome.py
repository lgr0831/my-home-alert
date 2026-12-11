"""국토교통부 마이홈포털 공공임대주택 모집공고 조회 (공공데이터포털 15108420)."""
from __future__ import annotations

from ..model import Notice, parse_date, pick, stable_id
from . import SourceError, check_gateway_error, data_go_kr_key, find_records, get, session

URL = "https://apis.data.go.kr/1613000/HWSPR02/rsdtRcritNtcList"
TITLE_KEYS = ("pblancNm", "PBLANC_NM", "rcritPblancNm", "hsmpNm")


def fetch(cfg: dict) -> list[Notice]:
    key = data_go_kr_key()
    s = session()
    out: dict[str, Notice] = {}
    for page in range(1, 11):
        params = {"serviceKey": key, "pageNo": page, "numOfRows": 100, "_type": "json"}
        r = get(s, URL, params=params)
        check_gateway_error(r.text)
        try:
            data = r.json()
        except ValueError:
            raise SourceError(f"마이홈 응답이 JSON이 아님: {r.text[:120]!r}")
        rows = [x for x in find_records(data, TITLE_KEYS) if pick(x, *TITLE_KEYS)]
        for x in rows:
            n = _to_notice(x)
            out[n.uid] = n
        total = _total(data)
        if not rows or (total and page * 100 >= total):
            break
    return list(out.values())


def _total(data) -> int:
    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k.lower() == "totalcount":
                    try:
                        return int(v)
                    except (TypeError, ValueError):
                        return 0
                got = walk(v)
                if got:
                    return got
        elif isinstance(o, list):
            for v in o:
                got = walk(v)
                if got:
                    return got
        return 0
    return walk(data)


def _to_notice(x: dict) -> Notice:
    title = str(pick(x, *TITLE_KEYS)).strip()
    region = " ".join(
        str(v) for v in (pick(x, "brtcNm"), pick(x, "signguNm")) if v
    ) or str(pick(x, "fullAdres", "hsmpAdres", "adres", default=""))
    pid = pick(x, "pblancId", "PBLANC_ID", "pblancNo")
    return Notice(
        source="myhome",
        source_id=str(pid) if pid else stable_id(title, pick(x, "rcritPblancDe", default="")),
        title=title,
        url=pick(x, "pcUrl", "url", "mobileUrl", "detailUrl",
                 default="https://www.myhome.go.kr/hws/portal/sch/selectRsdtRcritNtcView.do"),
        agency=str(pick(x, "suplyInsttNm", "insttNm", default="")),
        type=str(pick(x, "suplyTyNm", "houseTyNm", "rentSecdNm", default="")),
        region=region,
        status=str(pick(x, "sttusNm", "pblancSttusNm", default="")),
        posted=parse_date(pick(x, "rcritPblancDe", "pblancDe")),
        apply_start=parse_date(pick(x, "beginDe", "rceptBgnde", "subscrptRceptBgnde")),
        apply_end=parse_date(pick(x, "endDe", "rceptEndde", "subscrptRceptEndde")),
        extra={
            "address": pick(x, "fullAdres", "hsmpAdres", default=""),
            "house_type": pick(x, "houseTyNm", default=""),
            "deposit": pick(x, "bassRentGtn", "rentGtn", default=""),
            "rent": pick(x, "bassMtRntchrg", "mtRntchrg", default=""),
        },
    )
