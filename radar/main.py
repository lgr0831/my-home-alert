"""공고 레이더 실행 진입점.

    python -m radar.main run            # 수집 → 새 공고 알림 → (때가 되면) 아침 요약
    python -m radar.main run --dry-run  # 알림을 보내지 않고 화면에만 출력
    python -m radar.main digest --force # 아침 요약을 지금 바로 발송
    python -m radar.main test-notify    # 푸시·이메일 설정 확인용 테스트 알림
"""
from __future__ import annotations

import argparse
import json
import sys
import traceback
from datetime import date, timedelta
from pathlib import Path

import yaml

from . import notify
from .classify import TIER_LABEL, classify, merge
from .model import Notice, now_kst, today_kst
from .sources import SourceError
from .sources import applyhome, gh, lh, myhome

ROOT = Path(__file__).resolve().parent.parent
NOTICES_PATH = ROOT / "docs" / "data" / "notices.json"
STATE_PATH = ROOT / "data" / "state.json"
SOURCES = {"lh": lh.fetch, "myhome": myhome.fetch, "gh": gh.fetch, "applyhome": applyhome.fetch}
SOURCE_LABEL = {"lh": "LH", "myhome": "마이홈", "gh": "GH", "applyhome": "청약홈(민간임대)"}


def load_json(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(p: Path, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def load_cfg() -> dict:
    return yaml.safe_load((ROOT / "config.yml").read_text(encoding="utf-8"))


# ---------------- 수집 ----------------

def collect(cfg: dict, state: dict, fixtures: Path | None = None) -> tuple[list[Notice], set[str]]:
    """반환: (수집된 공고, 이번에 실패한 소스 집합)"""
    health = state.setdefault("health", {})
    got: list[Notice] = []
    failed: set[str] = set()
    for name, fn in SOURCES.items():
        if not cfg.get("sources", {}).get(name, True):
            continue
        h = health.setdefault(name, {"fail_streak": 0})
        try:
            if fixtures:
                f = fixtures / f"{name}.json"
                if not f.exists():
                    raise SourceError("fixture 없음")
                items = [Notice.from_dict(x) for x in json.loads(f.read_text(encoding="utf-8"))]
            else:
                items = fn(cfg)
            got.extend(items)
            h.update(fail_streak=0, last_ok=now_kst().isoformat(timespec="minutes"),
                     last_count=len(items), last_error=None, alerted=False)
            print(f"[수집] {SOURCE_LABEL[name]}: {len(items)}건")
        except Exception as e:  # noqa: BLE001 — 한 소스가 죽어도 나머지는 계속
            failed.add(name)
            h["fail_streak"] = h.get("fail_streak", 0) + 1
            h["last_error"] = f"{type(e).__name__}: {e}"[:300]
            h["last_fail"] = now_kst().isoformat(timespec="minutes")
            print(f"[수집 실패] {SOURCE_LABEL[name]}: {e}", file=sys.stderr)
            if not isinstance(e, SourceError):
                traceback.print_exc()
    return got, failed


def is_alive(n: dict, today: date) -> bool:
    """수집 목록에서 빠진 이전 공고를 계속 보여줄지."""
    end = n.get("apply_end")
    if end:
        return date.fromisoformat(end) >= today - timedelta(days=7)
    posted = n.get("posted") or (n.get("first_seen") or "")[:10]
    return bool(posted) and date.fromisoformat(posted) >= today - timedelta(days=60)


def build_notices(cfg, fresh: list[Notice], failed: set[str], prev: list[dict]) -> list[dict]:
    for n in fresh:
        classify(n, cfg)
    merged = merge(fresh)
    present = {u for d in merged for u in [d["uid"], *[a["uid"] for a in d["also"]]]}
    today = today_kst()
    prev_by_uid = {d["uid"]: d for d in prev}
    for d in merged:  # 최초 발견 시각 유지
        d["stale"] = False
        for u in [d["uid"], *[a["uid"] for a in d["also"]]]:
            if u in prev_by_uid and prev_by_uid[u].get("first_seen"):
                d["first_seen"] = prev_by_uid[u]["first_seen"]
                break
    for d in prev:
        if d["uid"] in present or any(a["uid"] in present for a in d.get("also", [])):
            continue
        if d.get("source") in failed or is_alive(d, today):
            n = classify(Notice.from_dict(d), cfg)  # 설정 변경 반영
            nd = {**d, **n.to_dict(), "also": d.get("also", []), "first_seen": d.get("first_seen")}
            nd["stale"] = True  # 이번 수집 목록엔 없었지만 아직 유효해 보이는 공고
            merged.append(nd)
    return merged


# ---------------- 알림 ----------------

def group_uids(d: dict) -> list[str]:
    return [d["uid"], *[a["uid"] for a in d.get("also", [])]]


def site_link(cfg, d=None) -> str:
    base = cfg.get("site_url", "").rstrip("/") + "/"
    return base + (f"#{d['uid']}" if d else "")


def is_open_or_upcoming(d: dict, today: date) -> bool:
    end = d.get("apply_end")
    if end:
        return date.fromisoformat(end) >= today
    return "마감" not in (d.get("status") or "")


def notify_new(cfg, state, notices: list[dict], baseline: bool):
    seen: dict = state.setdefault("seen", {})
    pending: list = state.setdefault("pending_digest", [])
    now = now_kst().isoformat(timespec="minutes")
    new = []
    for d in notices:
        uids = group_uids(d)
        if any(u in seen for u in uids):
            for u in uids:
                seen.setdefault(u, now)
            continue
        for u in uids:
            seen[u] = now
        d["first_seen"] = d.get("first_seen") or now
        new.append(d)

    if baseline:
        today = today_kst()
        live1 = [d for d in notices if d["tier"] == 1 and is_open_or_upcoming(d, today)]
        live2 = [d for d in notices if d["tier"] == 2 and is_open_or_upcoming(d, today)]
        lines = [notify.fmt_line(d) for d in live1[:15]]
        notify.send(
            "공고 레이더 시작",
            f"지금 진행 중인 공고: 즉시알림 지역 {len(live1)}건, 경기 {len(live2)}건. 앞으로 새 공고가 뜨면 알려 드립니다.",
            site_link(cfg),
            email_subject=f"[공고 레이더] 설정 완료 — 진행 중 {len(live1) + len(live2)}건",
            email_text="즉시알림 지역의 진행 중 공고\n" + ("\n".join(lines) or "(없음)") + f"\n\n전체 보기: {site_link(cfg)}",
            email_html=notify.html_list("즉시알림 지역 — 진행 중", live1, site_link(cfg))
            + notify.html_list("경기 — 진행 중", live2, site_link(cfg)),
            tag="baseline",
        )
        return

    t1 = [d for d in new if d["tier"] == 1]
    t2 = [d for d in new if d["tier"] == 2]
    pending.extend(d["uid"] for d in t2 if d["uid"] not in pending)
    if not t1:
        return
    if len(t1) == 1:
        d = t1[0]
        where = "·".join(d.get("cities") or []) or d.get("region", "")
        title = f"[새 공고] {d.get('agency') or ''} · {where}".strip()
        body = f"{d['title']}\n{notify.fmt_period(d)}"
        url = site_link(cfg, d)
    else:
        title = f"[새 공고] {len(t1)}건"
        body = "\n".join(f"· {x['title']}" for x in t1[:4])
        url = site_link(cfg)
    notify.send(
        title, body, url,
        email_subject=f"[공고 레이더] {title}",
        email_text="\n".join(notify.fmt_line(x) + f"\n  {x['url']}" for x in t1) + f"\n\n판정 보기: {site_link(cfg)}",
        email_html=notify.html_list("새 공고 (즉시알림 지역)", t1, site_link(cfg)),
        tag="new",
    )


def digest_due(cfg, state) -> bool:
    now = now_kst()
    hh, mm = map(int, str(cfg.get("digest_time", "06:30")).split(":"))
    return state.get("last_digest") != now.date().isoformat() and (now.hour, now.minute) >= (hh, mm)


def send_digest(cfg, state, notices: list[dict], health_warnings: list[str]):
    today = today_kst()
    tomorrow = (today + timedelta(days=1)).isoformat()
    tstr = today.isoformat()
    by_uid = {d["uid"]: d for d in notices}
    sent = state.setdefault("reminded", {})

    new2 = [by_uid[u] for u in state.get("pending_digest", []) if u in by_uid]
    watch = [d for d in notices if d["tier"] in (1, 2)]

    def once(key, lst):
        out = []
        for d in lst:
            k = f"{d['uid']}:{key}"
            if k not in sent:
                sent[k] = tstr
                out.append(d)
        return out

    start_tmr = once("start-1", [d for d in watch if d.get("apply_start") == tomorrow])
    end_tmr = once("end-1", [d for d in watch if d.get("apply_end") == tomorrow])
    end_today = once("end-0", [d for d in watch if d["tier"] == 1 and d.get("apply_end") == tstr])

    state["last_digest"] = tstr
    state["pending_digest"] = []
    # 오래된 리마인더 기록 정리
    cutoff = (today - timedelta(days=60)).isoformat()
    state["reminded"] = {k: v for k, v in sent.items() if v >= cutoff}

    sections = [
        ("오늘 마감", end_today), ("내일 마감", end_tmr),
        ("내일 접수 시작", start_tmr), ("새 공고 (경기)", new2),
    ]
    if not any(lst for _, lst in sections) and not health_warnings:
        print("[요약] 보낼 내용 없음")
        return
    parts = [f"{name} {len(lst)}" for name, lst in sections if lst]
    if health_warnings:
        parts.append("수집 경고")
    text = []
    for name, lst in sections:
        if lst:
            text.append(f"■ {name}\n" + "\n".join(notify.fmt_line(d) + f"\n  {d['url']}" for d in lst))
    if health_warnings:
        text.append("■ 수집 상태\n" + "\n".join(health_warnings))
    html = "".join(notify.html_list(name, lst, site_link(cfg)) for name, lst in sections)
    if health_warnings:
        html += "<h3>수집 상태</h3><p>" + "<br>".join(health_warnings) + "</p>"
    body_lines = list(dict.fromkeys(f"· {d['title']}" for _, lst in sections for d in lst))[:4]
    notify.send(
        "아침 요약 · " + " · ".join(parts),
        "\n".join(body_lines) or "\n".join(health_warnings),
        site_link(cfg),
        email_subject=f"[공고 레이더] {today.month}/{today.day} 아침 요약 — " + ", ".join(parts),
        email_text="\n\n".join(text) + f"\n\n전체 보기: {site_link(cfg)}",
        email_html=html,
        tag="digest",
    )


def check_health(cfg, state) -> list[str]:
    """연속 실패 소스 경고 목록. 처음 임계치를 넘을 때는 즉시 알림."""
    th = int(cfg.get("fail_alert_threshold", 3))
    warns, fresh = [], []
    for name, h in state.get("health", {}).items():
        if h.get("fail_streak", 0) >= th:
            msg = f"{SOURCE_LABEL.get(name, name)} 수집 {h['fail_streak']}회 연속 실패: {h.get('last_error')}"
            warns.append(msg)
            if not h.get("alerted"):
                h["alerted"] = True
                fresh.append(msg)
    if fresh:
        notify.send(
            "[수집 실패] 공고 레이더 확인 필요",
            "\n".join(fresh),
            cfg.get("site_url", ""),
            email_text="\n".join(fresh)
            + "\n\n대처: 해외 IP 차단이 의심되면 README의 '국내 실행기로 전환'을 따라 주세요."
              "\n인증키 오류면 공공데이터포털 활용신청 상태를 확인하세요.",
            tag="health",
        )
    return warns


# ---------------- 실행 ----------------

def run(args):
    cfg = load_cfg()
    state = load_json(STATE_PATH, {})
    prev = load_json(NOTICES_PATH, {}).get("notices", [])
    baseline = not state.get("initialized")

    fresh, failed = collect(cfg, state, Path(args.fixtures) if args.fixtures else None)
    enabled = [k for k, v in cfg.get("sources", {}).items() if v]
    if fresh or prev:
        notices = build_notices(cfg, fresh, failed, prev)
    else:
        notices = []
    if baseline and len(failed) == len(enabled):
        print("모든 소스가 실패해서 기준점을 잡지 않습니다.")
    else:
        notify_new(cfg, state, notices, baseline)
        state["initialized"] = True

    warns = check_health(cfg, state)
    if (args.cmd == "digest" and args.force) or (args.cmd == "run" and not baseline and digest_due(cfg, state)):
        send_digest(cfg, state, notices, warns)

    notices.sort(key=lambda d: (d["tier"], -(int((d.get("posted") or d.get("first_seen") or "0000-00-00")[:10].replace("-", "")))))
    save_json(NOTICES_PATH, {
        "updated_at": now_kst().isoformat(timespec="minutes"),
        "tiers": TIER_LABEL,
        "tier1_cities": cfg.get("tier1_cities", []),
        "health": {SOURCE_LABEL.get(k, k): {kk: vv for kk, vv in v.items() if kk != "alerted"}
                   for k, v in state.get("health", {}).items()},
        "notices": notices,
    })
    # seen 정리: 1년 지난 기록 삭제
    cutoff = (now_kst() - timedelta(days=365)).isoformat()
    state["seen"] = {k: v for k, v in state.get("seen", {}).items() if v >= cutoff}
    state["last_run"] = now_kst().isoformat(timespec="minutes")
    save_json(STATE_PATH, state)
    print(f"[완료] 공고 {len(notices)}건 (1등급 {sum(d['tier'] == 1 for d in notices)}건)")


def test_notify(_args):
    cfg = load_cfg()
    problems = notify.send(
        "공고 레이더 테스트 알림", "이 알림이 보이면 설정이 끝난 것입니다.", cfg.get("site_url", ""),
        email_subject="[공고 레이더] 테스트 메일",
    )
    print("문제:", problems or "없음")
    sys.exit(1 if len(problems) >= 2 else 0)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["run", "digest", "test-notify"])
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--force", action="store_true")
    p.add_argument("--fixtures", help="테스트용: 소스 대신 이 폴더의 <소스>.json 사용")
    args = p.parse_args()
    notify.DRY_RUN = args.dry_run
    if args.cmd == "test-notify":
        test_notify(args)
    else:
        run(args)


if __name__ == "__main__":
    main()
