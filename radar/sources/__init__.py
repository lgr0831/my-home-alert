"""공고 소스 공통: HTTP 세션, 인증키 처리, JSON 탐색."""
from __future__ import annotations

import os
import time
from urllib.parse import unquote

import requests

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)


class SourceError(Exception):
    pass


def session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"})
    # 국내 IP 프록시가 필요하면 RADAR_PROXY=http://host:port 로 지정
    proxy = os.environ.get("RADAR_PROXY")
    if proxy:
        s.proxies.update({"http": proxy, "https": proxy})
    return s


def data_go_kr_key() -> str:
    key = os.environ.get("DATA_GO_KR_KEY", "").strip()
    if not key:
        raise SourceError("DATA_GO_KR_KEY 시크릿이 비어 있습니다")
    # 'Encoding' 키를 넣었어도 동작하도록 디코딩 (requests가 다시 인코딩함)
    return unquote(key) if "%" in key else key


def get(s: requests.Session, url: str, *, params=None, retries=3, timeout=20, **kw) -> requests.Response:
    last = None
    for i in range(retries):
        try:
            r = s.get(url, params=params, timeout=timeout, **kw)
            if r.status_code >= 500:
                raise SourceError(f"HTTP {r.status_code}")
            return r
        except (requests.RequestException, SourceError) as e:
            last = e
            time.sleep(2 * (i + 1))
    raise SourceError(f"{url} 연결 실패: {last}")


def check_gateway_error(text: str):
    """data.go.kr 게이트웨이는 오류를 XML로 200 응답하기도 함."""
    t = text[:600]
    for code in (
        "SERVICE_KEY_IS_NOT_REGISTERED_ERROR", "SERVICE_ACCESS_DENIED_ERROR",
        "LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR", "DEADLINE_HAS_EXPIRED_ERROR",
        "SERVICE_KEY_IS_NULL", "PERMISSION_DENIED", "NO_OPENAPI_SERVICE_ERROR",
        "INVALID_REQUEST_PARAMETER_ERROR", "SERVICETIMEOUT_ERROR", "Unexpected errors",
        "API not found",
    ):
        if code in t:
            raise SourceError(f"공공데이터포털 오류: {code}")


def find_records(obj, must_have: tuple[str, ...]) -> list[dict]:
    """응답 JSON 어디에 있든 must_have 키 중 하나를 가진 dict 목록을 찾아 반환."""
    found: list[dict] = []

    def walk(o):
        if isinstance(o, list):
            if o and all(isinstance(x, dict) for x in o) and any(
                any(k in x for k in must_have) for x in o
            ):
                found.extend(o)
                return
            for x in o:
                walk(x)
        elif isinstance(o, dict):
            if any(k in o for k in must_have) and not any(isinstance(v, (list, dict)) for v in o.values()):
                found.append(o)
                return
            for v in o.values():
                walk(v)

    walk(obj)
    return found
