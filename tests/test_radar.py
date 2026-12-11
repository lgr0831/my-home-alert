"""오프라인 테스트: python -m pytest -q tests  (또는 python tests/test_radar.py)"""
import base64
import json
import os
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import yaml  # noqa: E402

from radar import notify  # noqa: E402
from radar.classify import classify, merge  # noqa: E402
from radar.model import Notice, parse_date  # noqa: E402
from radar.sources import find_records  # noqa: E402
from radar.sources.gh import parse_list  # noqa: E402
from radar.sources.lh import _to_notice as lh_notice  # noqa: E402
from radar.sources.myhome import _to_notice as mh_notice  # noqa: E402

CFG = yaml.safe_load((Path(__file__).resolve().parent.parent / "config.yml").read_text(encoding="utf-8"))


def N(**kw):
    base = dict(source="lh", source_id="1", title="", url="u", agency="LH")
    base.update(kw)
    return classify(Notice(**base), CFG)


def test_parse_date():
    assert parse_date("2026.01.05") == "2026-01-05"
    assert parse_date("20260105") == "2026-01-05"
    assert parse_date("2026년 1월 5일 10:00") == "2026-01-05"
    assert parse_date("") is None


def test_tiers():
    assert N(title="수원 행복주택 청년 모집", region="경기도").tier == 1
    assert N(title="청년 전세임대 모집", region="전국").tier == 1
    assert N(title="파주운정 행복주택 모집", region="경기도").tier == 2
    assert N(title="고양 신혼희망타운 모집", region="경기도").tier == 3
    assert N(title="서울 행복주택 모집", region="서울특별시").tier == 4
    assert N(title="화성 단지내 상가 입찰", region="경기도").tier == 4
    assert N(title="광주 첨단 행복주택", region="광주광역시").tier == 4
    assert N(title="경기 광주 행복주택 청년", region="경기도").tier == 2


def test_merge_lh_myhome():
    a = Notice("lh", "1", "수원당수 A1블록 행복주택 입주자 모집공고", "u1", agency="LH", posted="2026-12-01", apply_end="2026-12-20")
    b = Notice("myhome", "M", "수원당수 A-1블록 행복주택 입주자모집공고", "u2", agency="한국토지주택공사",
               posted="2026-12-01", apply_start="2026-12-15", apply_end="2026-12-18")
    c = Notice("gh", "G", "수원 다른 단지 행복주택 모집", "u3", agency="GH")
    out = merge([a, b, c])
    assert len(out) == 2
    m = [d for d in out if d["source"] == "lh"][0]
    assert m["apply_start"] == "2026-12-15" and m["apply_end"] == "2026-12-18"
    assert m["also"][0]["source"] == "myhome"


GH_HTML = """
<table><thead><tr><th>번호</th><th>유형</th><th>공고명</th><th>공고일</th><th>접수기간</th><th>상태</th></tr></thead>
<tbody>
<tr><td>12<td>매입임대<td><a href="#none" onclick="fnDetail('2026120345','03');">26년 3차 청년 매입임대주택 예비입주자 모집공고</a>
<td>2026.12.10<td>2026.12.22 ~ 2026.12.26<td>공고중</tr>
<tr><td>11<td>행복주택<td><a href="javascript:void(0)" onclick="goView(2026110222)">용인 기흥 경기행복주택 입주자 모집</a>
<td>2026.11.20<td>2026.12.01 ~ 2026.12.05<td>접수마감</tr>
</tbody></table>"""


def test_gh_parser():
    rows = parse_list(GH_HTML, "https://apply.gh.or.kr/list", "임대")
    assert len(rows) == 2
    r = rows[0]
    assert r.source_id == "2026120345"
    assert r.type == "매입임대"
    assert (r.posted, r.apply_start, r.apply_end) == ("2026-12-10", "2026-12-22", "2026-12-26")
    assert r.status == "공고중"
    assert rows[1].source_id == "2026110222" and rows[1].status == "접수마감"


def test_lh_json_shape():
    resp = [{"dsSch": [{"PAGE": "1"}]}, {"resHeader": [{"SS_CODE": "Y"}], "dsList": [
        {"PAN_ID": "0000059133", "PAN_NM": "수원 행복주택", "AIS_TP_CD_NM": "행복주택", "CNP_CD_NM": "경기도",
         "PAN_SS": "공고중", "PAN_NT_ST_DT": "2026.12.01", "CLSG_DT": "2026.12.20", "DTL_URL": "https://x", "ALL_CNT": "1"}]}]
    rows = [x for x in find_records(resp, ("PAN_NM", "PAN_ID")) if x.get("PAN_NM")]
    n = lh_notice(rows[0])
    assert n.uid == "lh:0000059133" and n.apply_end == "2026-12-20" and n.posted == "2026-12-01"


def test_myhome_json_shape():
    resp = {"response": {"header": {"resultCode": "00"}, "body": {"totalCount": 1, "item": [
        {"pblancId": "17000", "pblancNm": "안산 통합공공임대", "sttusNm": "공고중", "rcritPblancDe": "20261201",
         "beginDe": "20261210", "endDe": "20261212", "brtcNm": "경기도", "signguNm": "안산시", "pcUrl": "https://m"}]}}}
    rows = find_records(resp, ("pblancNm",))
    n = mh_notice(rows[0])
    assert n.region == "경기도 안산시" and n.apply_start == "2026-12-10" and n.source_id == "17000"


def test_webpush_payload_encrypts():
    """실제 VAPID 키·구독 키로 암호화까지 수행하고 HTTP 전송만 가로챔."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()  # noqa: E731
    vk = ec.generate_private_key(ec.SECP256R1())
    ck = ec.generate_private_key(ec.SECP256R1())
    sub = {"endpoint": "https://web.push.apple.com/QQ123",
           "keys": {"p256dh": b64(ck.public_key().public_bytes(serialization.Encoding.X962,
                                                               serialization.PublicFormat.UncompressedPoint)),
                    "auth": b64(os.urandom(16))}}
    env = {"PUSH_SUBSCRIPTIONS": json.dumps([sub]),
           "VAPID_PRIVATE_KEY": b64(vk.private_numbers().private_value.to_bytes(32, "big")),
           "VAPID_SUBJECT": "mailto:test@example.com"}
    calls = []

    class R:
        status_code = 201
        text = ""
        headers = {}

    def fake_post(url, data=None, headers=None, timeout=None, **kw):
        calls.append((url, headers, data))
        return R()

    with mock.patch.dict(os.environ, env), mock.patch("requests.post", fake_post):
        problems = notify.send_push("제목", "본문", "https://site")
    assert problems == []
    url, headers, data = calls[0]
    assert url == sub["endpoint"]
    assert headers["content-encoding"] == "aes128gcm"
    assert headers["authorization"].startswith("vapid t=")
    assert len(data) > 50


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("PASS", name)
