"""청약홈 공공지원 민간임대 분양정보 (한국부동산원 청약홈 분양정보 조회 서비스, odcloud).

같은 공공데이터포털 인증키를 쓰고, 이 서비스도 '활용신청'이 따로 필요합니다.
"""
from __future__ import annotations

from datetime import timedelta

from ..model import Notice, parse_date, pick, stable_id, today_kst
from . import SourceError, data_go_kr_key, get, session

URL = "https://api.odcloud.kr/api/ApplyhomeInfoDetailSvc/v1/getPblPvtRentLttotPblancDetail"


def fetch(cfg: dict) -> list[Notice]:
    key = data_go_kr_key()
    s = session()
    since = (today_kst() - timedelta(days=90)).isoformat()
    out = []
    for page in range(1, 6):
        params = {
            "serviceKey": key, "page": page, "perPage": 100,
            "cond[RCRIT_PBLANC_DE::GTE]": since,
        }
        r = get(s, URL, params=params)
        if r.status_code in (401, 403):
            raise SourceError(f"청약홈 API 권한 없음(HTTP {r.status_code}) — 활용신청 확인")
        if r.status_code != 200:
            raise SourceError(f"청약홈 API HTTP {r.status_code}")
        data = r.json()
        rows = data.get("data") or []
        for x in rows:
            title = str(pick(x, "HOUSE_NM", default="")).strip()
            if not title:
                continue
            pid = pick(x, "PBLANC_NO", "HOUSE_MANAGE_NO")
            out.append(Notice(
                source="applyhome",
                source_id=str(pid) if pid else stable_id(title),
                title=f"[공공지원민간임대] {title}",
                url=pick(x, "PBLANC_URL", "HMPG_ADRES",
                         default="https://www.applyhome.co.kr/ai/aia/selectPRMOLttotPblancListView.do"),
                agency=str(pick(x, "BSNS_MBY_NM", default="민간")),
                type="공공지원민간임대",
                region=str(pick(x, "HSSPLY_ADRES", "SUBSCRPT_AREA_CODE_NM", default="")),
                status="",
                posted=parse_date(pick(x, "RCRIT_PBLANC_DE")),
                apply_start=parse_date(pick(x, "SUBSCRPT_RCEPT_BGNDE", "GNRL_RCEPT_BGNDE",
                                            "RCEPT_BGNDE", "SPSPLY_RCEPT_BGNDE")),
                apply_end=parse_date(pick(x, "SUBSCRPT_RCEPT_ENDDE", "GNRL_RCEPT_ENDDE",
                                          "RCEPT_ENDDE", "SPSPLY_RCEPT_ENDDE")),
                extra={"address": pick(x, "HSSPLY_ADRES", default=""),
                       "units": pick(x, "TOT_SUPLY_HSHLDCO", default="")},
            ))
        total = int(data.get("totalCount") or data.get("matchCount") or 0)
        if not rows or page * 100 >= total:
            break
    return out
