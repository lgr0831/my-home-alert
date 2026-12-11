"use strict";
const CFG = window.RADAR_CONFIG || {};
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const SRC = { lh: "LH", myhome: "마이홈", gh: "GH", applyhome: "청약홈" };
const GG = ["수원","성남","고양","용인","부천","안산","안양","남양주","화성","평택","의정부","시흥","파주","김포","광명","광주","군포","하남","오산","이천","안성","의왕","양주","구리","포천","여주","동두천","과천","가평","양평","연천"];
// 2026년 적용 도시근로자 월평균소득 100%: 가구원수별 1인 대비 배율
const HH_RATIO = { 1: 1, 2: 5866270 / 3813363, 3: 8168429 / 3813363, 4: 8802202 / 3813363, 5: 9326985 / 3813363, 6: 9906263 / 3813363 };

let DATA = { notices: [] };
let filter = "1";

const kstToday = () => {
  const d = new Date(Date.now() + 9 * 3600e3);
  return d.toISOString().slice(0, 10);
};
const daysBetween = (a, b) => Math.round((new Date(b) - new Date(a)) / 86400e3);
const md = (d) => (d ? `${+d.slice(5, 7)}/${+d.slice(8, 10)}` : "?");

function loadProfile() {
  try { return JSON.parse(localStorage.getItem("radar.profile") || "{}"); } catch (_) { return {}; }
}
function saveProfile(p) {
  try { localStorage.setItem("radar.profile", JSON.stringify(p)); } catch (_) { /* 저장 불가 환경 */ }
}

function isClosed(n, today) {
  if (n.apply_end) return n.apply_end < today;
  return /마감/.test(n.status || "");
}

function ddayText(n, today) {
  if (n.apply_start && n.apply_start > today) {
    const k = daysBetween(today, n.apply_start);
    return k === 1 ? "내일 접수 시작" : `접수 D-${k}`;
  }
  if (n.apply_end && n.apply_end >= today) {
    const k = daysBetween(today, n.apply_end);
    return k === 0 ? "오늘 마감" : k === 1 ? "내일 마감" : `마감 D-${k}`;
  }
  if (n.apply_end) return "마감됨";
  return "";
}

function inSoon(n, today) {
  const lim = 7;
  return [n.apply_start, n.apply_end].some((d) => d && d >= today && daysBetween(today, d) <= lim);
}

// ---------- 판정 카드 ----------
function judge(n, p, today) {
  if (!p.birthYear) return null;
  const checks = [];
  const add = (lv, text) => checks.push({ lv, text });
  const title = `${n.title} ${n.type || ""}`;

  const year = +today.slice(0, 4);
  const age = year - +p.birthYear - (p.birthdayPassed === "no" ? 1 : 0);
  if (age >= 19 && age <= 39) add("ok", `만 ${age}세 — 청년(만 19~39세) 범위`);
  else add("no", `만 ${age}세 — 청년 범위(만 19~39세) 밖`);

  if (n.tier === 3) add("no", "제목상 신혼·고령자 등 다른 계층 대상일 가능성이 높아요");

  add(p.homeless === "no" ? "no" : "ok", p.homeless === "no" ? "주택 보유 — 대부분 무주택 요건" : "무주택");

  if (p.income) {
    const hh = Math.min(Math.max(+p.household || 1, 1), 6);
    const base = (+p.base1 || 381.3) * (HH_RATIO[hh] || 1);
    const pct = Math.round((+p.income / base) * 100);
    let cap = null, capName = "";
    if (/행복주택/.test(title)) { cap = hh === 1 ? 120 : hh === 2 ? 110 : 100; capName = "행복주택"; }
    else if (/국민임대/.test(title)) { cap = hh === 1 ? 90 : hh === 2 ? 80 : 70; capName = "국민임대"; }
    const head = `월소득 ${p.income}만 원 = 도시근로자 월평균소득의 약 ${pct}%`;
    if (cap) add(pct <= cap ? "ok" : "no", `${head} · ${capName}은 보통 ${hh}인 가구 ${cap}% 이하`);
    else add("warn", `${head} · 공고문의 소득 기준과 비교하세요`);
  } else {
    add("warn", "소득 미입력 — 설정에서 넣으면 비율을 계산해요");
  }

  if (p.assets) add("warn", `자산 ${(+p.assets).toLocaleString()}만 원 — 공고문의 자산·자동차 기준 확인`);

  const mine = [p.residence, p.work].filter(Boolean).map((s) => s.replace(/(시|군|특례시)$/, ""));
  const cities = n.cities || [];
  const hit = cities.filter((c) => mine.some((m) => m.includes(c) || c.includes(m)));
  if (hit.length) {
    const why = [];
    if (p.residence && hit.some((c) => p.residence.includes(c))) why.push("거주");
    if (p.work && hit.some((c) => p.work.includes(c))) why.push("직장");
    add("ok", `${hit.join("·")} ${why.join("·")} 연고 — 해당 지역 우선순위에 들 수 있어요`);
  } else if (cities.length) {
    add("warn", `${cities.join("·")}에 거주·직장 연고 없음 — 순위가 밀릴 수 있어요`);
  }
  if (n.agency === "GH" || n.source === "gh") {
    const gg = mine.some((m) => GG.some((c) => m.includes(c)));
    add(gg ? "ok" : "warn", gg ? "경기도 거주·직장 요건 충족 가능" : "GH 공고는 경기도 거주·직장 요건이 붙는 경우가 많아요");
  }

  if (p.account) add("ok", `청약통장 ${p.account}개월 — 순위·가점 항목은 공고문 확인`);
  if (isClosed(n, today)) add("no", "접수 마감");

  const lv = checks.some((c) => c.lv === "no") ? "no" : checks.some((c) => c.lv === "warn") ? "warn" : "ok";
  return { lv, label: { ok: "조건상 가능성 높음", warn: "확인 필요", no: "어려울 수 있음" }[lv], checks };
}

const ICON = { ok: "✓", warn: "△", no: "✗" };

function card(n, p, today) {
  const closed = isClosed(n, today);
  const dd = ddayText(n, today);
  const where = (n.cities || []).join("·") || n.region || "";
  const tierTag = n.tier === 1 ? '<span class="tag t1">즉시알림</span>' : n.tier === 2 ? '<span class="tag t2">경기</span>' : n.tier === 3 ? '<span class="tag">참고</span>' : '<span class="tag">관심 밖</span>';
  const j = judge(n, p, today);
  const judgeHtml = j
    ? `<details class="judge"><summary>판정 <span class="verdict v-${j.lv}">${j.label}</span> <span class="muted small">펼치기</span></summary>
        <ul class="checks">${j.checks.map((c) => `<li><span class="v-${c.lv}">${ICON[c.lv]}</span><span>${esc(c.text)}</span></li>`).join("")}</ul>
        <p class="small muted">자동 판정은 참고용입니다. 최종 자격은 공고문 기준이에요.</p></details>`
    : `<details class="judge"><summary class="muted">판정 — 설정에서 내 조건을 넣으면 나와요</summary></details>`;
  const also = (n.also || []).map((a) => `<a href="${esc(a.url)}" target="_blank" rel="noopener">${esc(SRC[a.source] || a.source)}에서 보기</a>`).join("");
  return `<article class="card${closed ? " closed" : ""}" id="${esc(n.uid)}">
    <div class="meta">${tierTag}<span class="tag src">${esc(n.agency || SRC[n.source])}</span>
      ${n.type ? `<span class="tag">${esc(n.type)}</span>` : ""}${where ? `<span class="tag">${esc(where)}</span>` : ""}
      ${n.status ? `<span class="tag">${esc(n.status)}</span>` : ""}${n.stale ? '<span class="tag" title="최근 수집 목록에 없음">이전 수집</span>' : ""}</div>
    <h3 class="title">${esc(n.title)}</h3>
    <div class="dates">${dd ? `<span class="dday">${esc(dd)}</span>` : ""}
      <span>접수 ${md(n.apply_start)} ~ ${md(n.apply_end)}</span>${n.posted ? `<span>공고 ${md(n.posted)}</span>` : ""}</div>
    ${judgeHtml}
    <div class="links"><a href="${esc(n.url)}" target="_blank" rel="noopener">공고 원문 →</a>${also}</div>
  </article>`;
}

function render() {
  const today = kstToday();
  const p = loadProfile();
  const q = $("#q").value.trim();
  const showClosed = $("#showClosed").checked;
  const all = DATA.notices || [];
  const live = all.filter((n) => showClosed || !isClosed(n, today));
  const counts = {
    1: live.filter((n) => n.tier === 1).length,
    2: live.filter((n) => n.tier === 2).length,
    3: live.filter((n) => n.tier === 3).length,
    soon: live.filter((n) => n.tier <= 2 && inSoon(n, today)).length,
  };
  for (const k of Object.keys(counts)) { const el = $("#c" + k); if (el) el.textContent = counts[k]; }
  let rows = live.filter((n) =>
    filter === "all" ? true : filter === "soon" ? n.tier <= 2 && inSoon(n, today) : n.tier === +filter);
  if (q) {
    const words = q.split(/\s+/);
    rows = rows.filter((n) => words.every((w) => `${n.title} ${n.region} ${n.type} ${(n.cities || []).join(" ")} ${n.agency}`.includes(w)));
  }
  rows.sort((a, b) => {
    const key = (n) => (n.apply_end && n.apply_end >= today ? n.apply_end : "9999") + (n.posted || "");
    return a.tier - b.tier || key(a).localeCompare(key(b));
  });
  $("#list").innerHTML = rows.length ? rows.map((n) => card(n, p, today)).join("")
    : `<p class="empty">${filter === "1" ? "지금 진행 중인 즉시알림 지역 공고가 없어요. 새로 뜨면 알려 드릴게요." : "해당하는 공고가 없어요."}</p>`;
}

function renderHealth() {
  const h = DATA.health || {};
  const bad = Object.entries(h).filter(([, v]) => (v.fail_streak || 0) > 0);
  const box = $("#health");
  if (!bad.length) { box.hidden = true; return; }
  box.hidden = false;
  box.innerHTML = bad.map(([k, v]) => `${esc(k)} 수집 ${v.fail_streak}회 연속 실패 <span class="small">(${esc(v.last_error || "")})</span>`).join("<br>");
}

async function load() {
  try {
    const r = await fetch(`data/notices.json?t=${Date.now()}`, { cache: "no-store" });
    DATA = await r.json();
    const t = DATA.updated_at ? DATA.updated_at.replace("T", " ").slice(0, 16) : "-";
    $("#updated").textContent = `마지막 수집 ${t} · 공고 ${DATA.notices.length}건`;
    $("#tierCities").textContent = (DATA.tier1_cities || []).join(", ") || "config.yml 참고";
  } catch (e) {
    $("#updated").textContent = "데이터를 불러오지 못했어요 (첫 수집 전일 수 있어요)";
  }
  renderHealth();
  focusHash();
  render();
  focusHash(true);
}

function focusHash(scroll) {
  const id = decodeURIComponent(location.hash.slice(1));
  if (!id) return;
  const n = (DATA.notices || []).find((x) => x.uid === id || (x.also || []).some((a) => a.uid === id));
  if (!n) return;
  if (!scroll) {
    filter = "all";
    $("#showClosed").checked = true;
    document.querySelectorAll(".chip").forEach((c) => c.classList.toggle("on", c.dataset.f === "all"));
    return;
  }
  const el = document.getElementById(n.uid);
  if (el) { el.classList.add("hl"); el.querySelector("details")?.setAttribute("open", ""); el.scrollIntoView({ block: "start" }); }
}

// ---------- 설정 & 푸시 ----------
function b64ToBytes(s) {
  const pad = "=".repeat((4 - (s.length % 4)) % 4);
  const raw = atob((s + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

const isIOS = /iP(hone|ad|od)/.test(navigator.userAgent);
const standalone = window.matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;

async function renderPush() {
  const box = $("#pushBox");
  if (isIOS && !standalone) {
    box.innerHTML = `<div class="note">아이폰은 <b>사파리 공유 버튼 → '홈 화면에 추가'</b>를 한 뒤, 홈 화면의 아이콘으로 이 앱을 열어야 알림을 켤 수 있어요 (iOS 16.4 이상).</div>`;
    return;
  }
  if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
    box.innerHTML = `<div class="note">이 브라우저는 웹 푸시를 지원하지 않아요. 이메일 알림은 그대로 받습니다.</div>`;
    return;
  }
  if (!CFG.VAPID_PUBLIC_KEY || CFG.VAPID_PUBLIC_KEY.startsWith("REPLACE")) {
    box.innerHTML = `<div class="note">docs/config.js에 VAPID 공개키를 아직 넣지 않았어요. README의 '웹 푸시 키 만들기'를 먼저 해 주세요.</div>`;
    return;
  }
  const reg = await navigator.serviceWorker.ready;
  const sub = await reg.pushManager.getSubscription();
  box.innerHTML = `
    <div>상태: <b>${sub ? "이 기기 알림 켜짐" : Notification.permission === "denied" ? "알림 차단됨 (기기 설정에서 허용)" : "꺼짐"}</b></div>
    <div><button type="button" id="pushBtn" class="ghost">${sub ? "구독 정보 다시 보기" : "이 기기에서 알림 켜기"}</button></div>
    <div id="subOut"></div>`;
  $("#pushBtn").onclick = async () => {
    try {
      const perm = await Notification.requestPermission();
      if (perm !== "granted") { $("#subOut").innerHTML = '<div class="note">알림 권한이 허용되지 않았어요.</div>'; return; }
      const s = (await reg.pushManager.getSubscription()) ||
        (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(CFG.VAPID_PUBLIC_KEY) }));
      const json = JSON.stringify([s.toJSON()]);
      $("#subOut").innerHTML = `<p class="small">아래 내용을 통째로 복사해서 GitHub 저장소의 <b>Settings → Secrets and variables → Actions</b>에서 <b>PUSH_SUBSCRIPTIONS</b> 시크릿으로 저장하세요. 기기가 여러 대면 대괄호 안에 쉼표로 이어 붙이면 됩니다.</p>
        <textarea readonly id="subJson">${esc(json)}</textarea>
        <button type="button" class="ghost" id="copySub">복사</button>`;
      $("#copySub").onclick = async () => {
        try { await navigator.clipboard.writeText(json); $("#copySub").textContent = "복사됨"; }
        catch (_) { $("#subJson").select(); document.execCommand("copy"); $("#copySub").textContent = "복사됨"; }
      };
    } catch (e) {
      $("#subOut").innerHTML = `<div class="note">구독 실패: ${esc(e.message || e)}</div>`;
    }
  };
}

function openSettings() {
  const f = $("#settings form");
  const p = loadProfile();
  for (const el of f.elements) if (el.name && p[el.name] != null) el.value = p[el.name];
  if (CFG.REPO) $("#editConfig").href = `https://github.com/${CFG.REPO}/edit/main/config.yml`;
  renderPush();
  $("#settings").showModal();
}

$("#settings form").addEventListener("submit", () => {
  const f = $("#settings form");
  const p = {};
  for (const el of f.elements) if (el.name) p[el.name] = el.value.trim();
  saveProfile(p);
  render();
});

document.querySelectorAll(".chip").forEach((b) => b.addEventListener("click", () => {
  filter = b.dataset.f;
  document.querySelectorAll(".chip").forEach((c) => c.classList.toggle("on", c === b));
  render();
}));
$("#q").addEventListener("input", render);
$("#showClosed").addEventListener("change", render);
$("#openSettings").addEventListener("click", openSettings);
window.addEventListener("hashchange", () => { focusHash(); render(); focusHash(true); });

if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
load();
