"""LH 분양임대공고문 조회 (공공데이터포털 15058530)."""
from __future__ import annotations

from datetime import timedelta

from ..model import Notice, parse_date, pick, today_kst
from . import SourceError, check_gateway_error, data_go_kr_key, find_records, get, session

URL = "https://apis.data.go.kr/B552555/lhLeaseNoticeInfo1/lhLeaseNoticeInfo1"
# 06=임대주택, 13=주거복지(매입임대·전세임대 등)
TYPE_CODES = ["06", "13"]


def fetch(cfg: dict) -> list[Notice]:
    key = data_go_kr_key()
    s = session()
    t = today_kst()
    out: dict[str, Notice] = {}
    for code in TYPE_CODES:
        for page in range(1, 11):
            params = {
                "serviceKey": key,
                "PG_SZ": 100,
                "PAGE": page,
                "UPP_AIS_TP_CD": code,
                "PAN_NT_ST_DT": (t - timedelta(days=90)).strftime("%Y.%m.%d"),
                "CLSG_DT": (t + timedelta(days=730)).strftime("%Y.%m.%d"),
            }
            r = get(s, URL, params=params)
            check_gateway_error(r.text)
            try:
                data = r.json()
            except ValueError:
                raise SourceError(f"LH 응답이 JSON이 아님: {r.text[:120]!r}")
            rows = find_records(data, ("PAN_NM", "PAN_ID"))
            rows = [x for x in rows if x.get("PAN_NM")]
            for x in rows:
                n = _to_notice(x)
                out[n.uid] = n
            total = int(pick(rows[0], "ALL_CNT", default=0) or 0) if rows else 0
            if not rows or page * 100 >= total:
                break
    return list(out.values())


def _to_notice(x: dict) -> Notice:
    pan_id = str(pick(x, "PAN_ID", default="")) or str(pick(x, "RNUM"))
    return Notice(
        source="lh",
        source_id=pan_id,
        title=str(x.get("PAN_NM", "")).strip(),
        url=pick(x, "DTL_URL", "DTL_URL_MOB", default="https://apply.lh.or.kr/"),
        agency="LH",
        type=pick(x, "AIS_TP_CD_NM", "UPP_AIS_TP_NM", default=""),
        region=pick(x, "CNP_CD_NM", default=""),
        status=pick(x, "PAN_SS", default=""),
        posted=parse_date(pick(x, "PAN_NT_ST_DT", "PAN_DT")),
        apply_start=parse_date(pick(x, "SBSC_ACP_ST_DT", "ACP_ST_DT")),
        apply_end=parse_date(pick(x, "CLSG_DT", "SBSC_ACP_CLSG_DT")),
        extra={"upp_type": pick(x, "UPP_AIS_TP_NM", default="")},
    )
