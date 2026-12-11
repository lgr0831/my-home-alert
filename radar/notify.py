"""알림 발송: 웹 푸시(아이폰 PWA) + 이메일 백업."""
from __future__ import annotations

import json
import os
import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.header import Header
from email.utils import formataddr
from html import escape

DRY_RUN = False
SENT_LOG: list[dict] = []  # 테스트·드라이런 확인용


def _subscriptions() -> list[dict]:
    raw = os.environ.get("PUSH_SUBSCRIPTIONS", "").strip()
    if not raw:
        return []
    data = json.loads(raw)
    return data if isinstance(data, list) else [data]


def send_push(title: str, body: str, url: str, tag: str = "") -> list[str]:
    """반환: 문제 목록(빈 리스트면 정상)."""
    subs = _subscriptions()
    key = os.environ.get("VAPID_PRIVATE_KEY", "").strip()
    if not subs or not key:
        return ["웹 푸시 미설정(PUSH_SUBSCRIPTIONS / VAPID_PRIVATE_KEY)"]
    from pywebpush import WebPushException, webpush

    payload = json.dumps({"title": title, "body": body, "url": url, "tag": tag}, ensure_ascii=False)
    problems = []
    for sub in subs:
        try:
            webpush(
                subscription_info=sub,
                data=payload,
                vapid_private_key=key,
                vapid_claims={"sub": os.environ.get("VAPID_SUBJECT", "mailto:radar@example.com")},
                ttl=60 * 60 * 24,
                headers={"Urgency": "high"},
            )
        except WebPushException as e:
            code = getattr(e.response, "status_code", None)
            if code in (404, 410):
                problems.append("푸시 구독이 만료됨 — 웹 설정 화면에서 알림을 다시 켜고 PUSH_SUBSCRIPTIONS를 갱신하세요")
            else:
                problems.append(f"웹 푸시 실패: {code or e}")
    return problems


def send_email(subject: str, text: str, html: str | None = None) -> list[str]:
    user = os.environ.get("SMTP_USER", "").strip()
    pw = os.environ.get("SMTP_PASSWORD", "").strip()
    to = os.environ.get("MAIL_TO", "").strip() or user
    if not user or not pw:
        return ["이메일 미설정(SMTP_USER / SMTP_PASSWORD)"]
    host = os.environ.get("SMTP_HOST", "smtp.gmail.com")
    port = int(os.environ.get("SMTP_PORT", "465"))
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = formataddr((str(Header("공고 레이더", "utf-8")), user))
    msg["To"] = to
    msg.attach(MIMEText(text, "plain", "utf-8"))
    if html:
        msg.attach(MIMEText(html, "html", "utf-8"))
    try:
        with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=30) as s:
            s.login(user, pw)
            s.sendmail(user, [a.strip() for a in to.split(",")], msg.as_string())
    except Exception as e:  # noqa: BLE001
        return [f"이메일 실패: {e}"]
    return []


def send(title: str, body: str, url: str, *, email_subject: str | None = None,
         email_text: str | None = None, email_html: str | None = None, tag: str = "") -> list[str]:
    """푸시와 이메일을 모두 보냄. 둘 다 실패하면 문제 목록 반환."""
    SENT_LOG.append({"title": title, "body": body, "url": url,
                     "email_subject": email_subject or title, "email_text": email_text or body})
    if DRY_RUN:
        print(f"\n[DRY-RUN 알림] {title}\n{body}\n→ {url}")
        if email_text:
            print("--- 이메일 본문 ---\n" + email_text)
        return []
    problems = send_push(title, body, url, tag)
    problems += send_email(email_subject or title, email_text or f"{body}\n\n{url}", email_html)
    for p in problems:
        print("[알림 경고]", p)
    return problems


# ---------- 메시지 포맷 ----------

def fmt_period(n: dict) -> str:
    s, e = n.get("apply_start"), n.get("apply_end")
    def short(d):
        return f"{int(d[5:7])}/{int(d[8:10])}" if d else "?"
    if s or e:
        return f"접수 {short(s)}~{short(e)}"
    if n.get("posted"):
        return f"공고 {short(n['posted'])}"
    return "일정은 공고문 확인"


def fmt_line(n: dict) -> str:
    where = "·".join(n.get("cities") or []) or (n.get("region") or "")
    agency = n.get("agency") or n.get("source", "").upper()
    return f"[{agency}] {n['title']} ({where}) — {fmt_period(n)}"


def html_list(title: str, items: list[dict], site: str) -> str:
    if not items:
        return ""
    lis = "".join(
        f'<li style="margin:6px 0"><a href="{escape(n["url"])}">{escape(n["title"])}</a>'
        f'<br><span style="color:#666;font-size:13px">{escape(n.get("agency") or "")} · '
        f'{escape("·".join(n.get("cities") or []) or n.get("region") or "")} · {escape(fmt_period(n))}'
        f' · <a href="{escape(site)}#{escape(n["uid"])}">판정 보기</a></span></li>'
        for n in items
    )
    return f'<h3 style="margin:18px 0 6px">{escape(title)}</h3><ul style="padding-left:18px">{lis}</ul>'
