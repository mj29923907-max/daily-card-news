#!/usr/bin/env python3
"""매일 아침 연합뉴스 주요 뉴스 12개를 카드뉴스 HTML로 만든다.

표준 라이브러리만 사용. 결과: docs/index.html (+ docs/archive/YYYY-MM-DD.html).
선정 방식: Google 뉴스 '주요 뉴스'에 오른 연합뉴스 기사를 먼저 고르고,
모자라면 연합뉴스 분야별 RSS의 최신 기사로 분야를 고르게 채운다.
"""
import datetime as dt
import email.utils
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

KST = dt.timezone(dt.timedelta(hours=9))
TOTAL = 12
SOURCE_NAME = "연합뉴스"
YNA = "https://www.yna.co.kr/rss/{}.xml"
GN_TOP = "https://news.google.com/rss?hl=ko&gl=KR&ceid=KR:ko"
GN_TOPIC = "https://news.google.com/rss/headlines/section/topic/{}?hl=ko&gl=KR&ceid=KR:ko"
GN_SEARCH = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
    {"q": "site:yna.co.kr when:1d", "hl": "ko", "gl": "KR", "ceid": "KR:ko"})

# (분야, 연합뉴스 RSS, 같은 분야의 Google 뉴스 토픽)
CATEGORIES = [
    ("정치", "politics", None),
    ("경제", "economy", "BUSINESS"),
    ("사회", "society", "NATION"),
    ("국제", "international", "WORLD"),
    ("산업·IT", "industry", "TECHNOLOGY"),
    ("문화", "culture", "ENTERTAINMENT"),
    ("스포츠", "sports", "SPORTS"),
]
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs")
LOG = {}
# 날씨·부고·인사·포토 같은 단신은 주요 뉴스에서 제외
SKIP = re.compile(r"흐려|맑아|날씨|기온|최고 \d|비 소식|눈 소식|\[부고\]|\[인사\]|\[게시판\]|\[포토\]|\[그래픽\]|\[표\]|\[오늘의|연합뉴스")


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (daily-card-news)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def clean(text):
    text = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def parse(xml_bytes):
    root = ET.fromstring(xml_bytes)
    items = []
    for it in root.iter("item"):
        title = clean(it.findtext("title"))
        source = clean(it.findtext("source"))
        if source and title.endswith(" - " + source):
            title = title[: -len(" - " + source)].strip()
        elif not source and re.search(r" - \S+$", title):
            title, source = title.rsplit(" - ", 1)
        desc = clean(it.findtext("description"))
        desc = re.sub(r"^\([^)]{1,20}=연합뉴스\)\s*(?:[^=]{0,30}(?:기자|특파원)\s*=\s*)?", "", desc)
        desc = re.sub(r"\s*(?:\.\.\.|…)$", "…", desc)
        if len(desc) < 15:
            desc = ""
        if desc.startswith(title[:15]) or "news.google.com" in (it.findtext("link") or ""):
            desc = ""  # Google 뉴스 설명은 제목 반복이라 버림
        pub = it.findtext("pubDate")
        when = None
        if pub:
            try:
                when = email.utils.parsedate_to_datetime(pub).astimezone(KST)
            except (TypeError, ValueError):
                pass
        link = (it.findtext("link") or "").strip()
        if title and link.startswith("http"):
            items.append({"title": title, "source": source, "link": link, "when": when, "desc": desc})
    return items


def safe(fetcher, url, name):
    try:
        items = parse(fetcher(url))
    except Exception as e:  # 하나 실패해도 계속
        print(f"[warn] {name}: {e}", file=sys.stderr)
        items = []
    LOG[name] = len(items)
    return items


def is_yna(it):
    return "yna.co.kr" in it["link"] or it["source"] in ("연합뉴스", "Yonhap News Agency")


def key_of(title):
    return re.sub(r"\W", "", split_title(title)[1])[:30]


def collect(fetcher=fetch, now=None):
    now = now or dt.datetime.now(KST)
    fresh = lambda it: not it["when"] or now - it["when"] < dt.timedelta(hours=30)
    seen, picked = set(), []

    def take(it, cat):
        k = key_of(it["title"])
        if k in seen or not fresh(it) or len(k) < 10 or SKIP.search(it["title"]) or it.get("desc", "").startswith(("▲", "[")) or len(picked) >= TOTAL:
            return False
        seen.add(k)
        picked.append(dict(it, cat=cat, source=SOURCE_NAME))
        return True

    # 1) Google 뉴스 주요 뉴스 / 분야 헤드라인에 오른 연합뉴스 기사 (= 오늘 주요 뉴스)
    major = [it for it in safe(fetcher, GN_TOP, "gn:top") if is_yna(it)]
    topic_major = {}
    for cat, _, topic in CATEGORIES:
        topic_major[cat] = [it for it in safe(fetcher, GN_TOPIC.format(topic), f"gn:{topic}") if is_yna(it)] if topic else []
    # 연합뉴스 분야별 RSS
    yna = {cat: safe(fetcher, YNA.format(slug), f"yna:{slug}") for cat, slug, _ in CATEGORIES}
    sample = next((x for v in yna.values() for x in v), None)
    LOG["yna_desc_sample"] = (sample or {}).get("desc", "")[:80]

    def guess_cat(it):
        k = key_of(it["title"])
        for cat in yna:
            if any(key_of(x["title"]) == k for x in yna[cat] + topic_major[cat]):
                return cat
        return "종합"

    for it in major[:6]:
        take(it, guess_cat(it))
    # 2) 분야별로 돌아가며 채움: 분야 헤드라인 연합 기사 → 연합뉴스 RSS 최신 기사
    pools = {cat: topic_major[cat] + yna[cat] for cat, _, _ in CATEGORIES}
    while len(picked) < TOTAL and any(pools.values()):
        for cat, _, _ in CATEGORIES:
            while pools[cat]:
                if take(pools[cat].pop(0), cat):
                    break
    # 3) 그래도 모자라면 Google 뉴스 연합뉴스 검색
    if len(picked) < TOTAL:
        for it in safe(fetcher, GN_SEARCH, "gn:search"):
            if is_yna(it):
                take(it, guess_cat(it))
    # Google 뉴스에서 온 기사는 연합뉴스 RSS의 같은 기사로 요약·원문 링크를 채움
    by_key = {key_of(x["title"]): x for v in yna.values() for x in v}
    for it in picked:
        m = by_key.get(key_of(it["title"]))
        if m:
            it["desc"] = it.get("desc") or m["desc"]
            it["link"] = m["link"]
    return picked


def ago(when, now):
    if not when:
        return ""
    m = int((now - when).total_seconds() // 60)
    if m < 1:
        return "방금 전"
    if m < 60:
        return f"{m}분 전"
    if m < 60 * 24:
        return f"{m // 60}시간 전"
    return when.strftime("%m.%d")


WEEKDAYS = "월화수목금토일"
BRAND = "@오늘의카드뉴스"


def split_title(title):
    """Pull a leading [속보]-style label out, return (label, rest)."""
    m = re.match(r"^\s*[\[【<]([^\]】>]{1,8})[\]】>]\s*(.+)$", title)
    label, rest = (m.group(1), m.group(2)) if m else ("", title)
    rest = re.sub(r"\s*[\[【][^\]】]{1,10}[\]】]\s*$", "", rest)  # trailing [리얼미터]
    rest = re.sub(r"\s*\((?:종합|[0-9]+보|속보|상보)[^)]{0,6}\)\s*$", "", rest)  # (종합2보)
    return label, rest


def highlight(title):
    """Return escaped HTML of the title with one key phrase wrapped in <mark>."""
    esc = html.escape
    # 1) quoted phrase
    m = re.search(r"([\"“‘'][^\"”’']{2,40}[\"”’'])", title)
    # 2) phrase with a number (e.g. "지지율 33.2%", "10월 14일부터")
    if not m:
        m = re.search(r"(\S*\d[\d.,]*\s?[%％조억만원달러명건개배년월일시분위대]+\S*(?:\s\S*\d\S*)?)", title)
    # 3) first clause before a separator
    if not m:
        m = re.search(r"^(.{4,18}?)(?=[,…·:]|\s[-–]\s)", title)
    # 4) first two words
    if not m:
        m = re.search(r"^(\S+\s\S+)", title)
    if not m:
        return esc(title)
    s, e = mark_span(title, m)
    return esc(title[:s]) + "<mark>" + esc(title[s:e]) + "</mark>" + esc(title[e:])


def mark_span(title, m):
    s, e = m.span(1)
    while e > s + 1 and title[e - 1] in ",.…·:;":
        e -= 1
    return s, e


def find_mark(title):
    for pat in (r"([\"“‘'][^\"”’']{2,40}[\"”’'])",
                r"(\S*\d[\d.,]*\s?[%％조억만원달러명건개배년월일시분위대]+\S*(?:\s\S*\d\S*)?)",
                r"^(.{4,18}?)(?=[,…·:]|\s[-–]\s)", r"^(\S+\s\S+)"):
        m = re.search(pat, title)
        if m:
            return mark_span(title, m)
    return None


def em_width(text):
    """Rough rendered width in em (Pretendard, letter-spacing -0.045em)."""
    w = 0.0
    for ch in text:
        if ch == " ":
            w += 0.26
        elif ord(ch) < 0x2000:
            w += 0.58 if not ch.isupper() else 0.68
        else:
            w += 0.96
    return w


def split_two(title):
    """Pick the break index that best balances two lines, preferring punctuation."""
    best, best_cost = None, None
    total = em_width(title)
    for i, ch in enumerate(title):
        if i < 2 or i > len(title) - 2:
            continue
        if ch == " ":
            cut, nxt = i, i + 1
        elif title[i - 1] == "…":
            cut, nxt = i, i
        else:
            continue
        a, b = title[:cut].rstrip(), title[nxt:].lstrip()
        cost = max(em_width(a), em_width(b)) - total / 2
        if title[i - 1] in "…,·":
            cost -= 0.8  # 문장부호 뒤에서 끊는 쪽을 선호
        if best_cost is None or cost < best_cost:
            best, best_cost = (cut, nxt), cost
    return best


def two_line_title(title):
    """Return (html, font-size in cqi) for a title rendered on exactly two lines."""
    esc = html.escape
    br = split_two(title)
    if not br:
        return highlight(title), 10.5
    cut, nxt = br
    lines = [(0, cut), (nxt, len(title))]
    span = find_mark(title)
    out = []
    for a, b in lines:
        seg = title[a:b].strip()
        a2 = a + (len(title[a:b]) - len(title[a:b].lstrip()))
        b2 = a2 + len(seg)
        if span and span[0] < b2 and span[1] > a2:
            s, e = max(span[0], a2), min(span[1], b2)
            out.append(esc(title[a2:s]) + "<mark>" + esc(title[s:e]) + "</mark>" + esc(title[e:b2]))
        else:
            out.append(esc(seg))
    widest = max(em_width(title[a:b].strip()) for a, b in lines)
    size = max(5.6, min(11.5, 83 / max(widest, 1)))
    return '<span class="ln">' + '</span><span class="ln">'.join(out) + "</span>", round(size, 2)


def title_size(text):
    n = len(text)
    if n <= 22:
        return "xl"
    if n <= 38:
        return "l"
    if n <= 56:
        return "m"
    return "s"



def short(text, n):
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


STEMS, BRANCHES = "甲乙丙丁戊己庚辛壬癸", "子丑寅卯辰巳午未申酉戌亥"
CLOUD = ('<svg class="cloud {cls}" viewBox="0 0 120 52" aria-hidden="true">'
         '<path d="M12 44Q3 44 3 37Q3 28 14 28Q13 15 28 15Q34 5 48 9Q58 1 71 9Q85 5 89 17Q103 15 105 28Q117 28 117 37Q117 44 108 44Z"/>'
         '<path class="s" d="M38 33q0-9 9-9q9 0 9 8q0 6-6 6q-5 0-5-5"/><path class="s" d="M70 33q0-8 8-8q8 0 8 7q0 5-5 5"/></svg>')


SHEEP = '<svg class="sheep" viewBox="0 0 300 300" aria-hidden="true"><defs><filter id="fz" x="-10%" y="-10%" width="120%" height="120%"><feTurbulence type="fractalNoise" baseFrequency=".75" numOctaves="2" seed="3"/><feDisplacementMap in="SourceGraphic" scale="3.5"/></filter><radialGradient id="wl" cx="40%" cy="35%" r="70%"><stop offset="0" stop-color="#fde3e3"/><stop offset=".6" stop-color="#f7c6c8"/><stop offset="1" stop-color="#eeaab0"/></radialGradient><radialGradient id="fc" cx="50%" cy="40%" r="65%"><stop offset="0" stop-color="#fff8f3"/><stop offset="1" stop-color="#fbe4dc"/></radialGradient><linearGradient id="hn" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#a54a3c"/><stop offset="1" stop-color="#6e2a22"/></linearGradient><linearGradient id="pc" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#6a3430"/><stop offset="1" stop-color="#3f1d1a"/></linearGradient></defs><ellipse cx="150" cy="292" rx="88" ry="7" fill="#7a3a30" opacity=".12"/><g filter="url(#fz)" fill="url(#wl)"><circle cx="150" cy="222" r="70"/><circle cx="96" cy="236" r="40"/><circle cx="204" cy="236" r="40"/><circle cx="120" cy="270" r="26"/><circle cx="180" cy="270" r="26"/></g><g filter="url(#fz)" fill="url(#wl)"><circle cx="150" cy="78" r="44"/><circle cx="104" cy="96" r="36"/><circle cx="196" cy="96" r="36"/><circle cx="122" cy="58" r="28"/><circle cx="178" cy="58" r="28"/><circle cx="86" cy="134" r="30"/><circle cx="214" cy="134" r="30"/><circle cx="150" cy="112" r="40"/></g><g fill="none" stroke="url(#hn)" stroke-width="19" stroke-linecap="round"><path d="M112 86C72 64 38 92 46 128C53 158 92 160 96 134C99 116 78 112 74 126"/><path d="M188 86C228 64 262 92 254 128C247 158 208 160 204 134C201 116 222 112 226 126"/></g><g fill="none" stroke="#c0675a" stroke-width="2" stroke-linecap="round" opacity=".55"><path d="M58 106C66 96 78 92 90 94"/><path d="M242 106C234 96 222 92 210 94"/></g><ellipse cx="88" cy="168" rx="22" ry="12" transform="rotate(20 88 168)" fill="#fbe4dc"/><ellipse cx="90" cy="168" rx="13" ry="6" transform="rotate(20 90 168)" fill="#f6b6b8"/><ellipse cx="212" cy="168" rx="22" ry="12" transform="rotate(-20 212 168)" fill="#fbe4dc"/><ellipse cx="210" cy="168" rx="13" ry="6" transform="rotate(-20 210 168)" fill="#f6b6b8"/><ellipse cx="150" cy="160" rx="54" ry="46" fill="url(#fc)"/><g filter="url(#fz)" fill="url(#wl)"><circle cx="128" cy="118" r="16"/><circle cx="150" cy="112" r="18"/><circle cx="172" cy="118" r="16"/></g><ellipse cx="128" cy="157" rx="7.5" ry="8.5" fill="#1f1514"/><ellipse cx="172" cy="157" rx="7.5" ry="8.5" fill="#1f1514"/><circle cx="130.5" cy="154" r="2.6" fill="#fff"/><circle cx="174.5" cy="154" r="2.6" fill="#fff"/><ellipse cx="114" cy="176" rx="11" ry="6.5" fill="#f59aa3" opacity=".55"/><ellipse cx="186" cy="176" rx="11" ry="6.5" fill="#f59aa3" opacity=".55"/><path d="M144 174q6 3 6 -3q0 6 6 3" fill="none" stroke="#d9535e" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/><path d="M150 168v3" stroke="#d9535e" stroke-width="2.4" stroke-linecap="round"/><path d="M114 222C104 262 124 284 150 284C176 284 196 262 186 222C178 210 164 206 150 207C136 206 122 210 114 222Z" fill="url(#pc)"/><path d="M118 214C130 200 142 212 150 204C158 212 170 200 182 214C170 222 130 222 118 214Z" fill="#7d3d37"/><path d="M124 216C140 224 160 224 176 216" fill="none" stroke="#e48a92" stroke-width="5" stroke-linecap="round"/><path d="M150 218c-14-12-26-4-16 4c6 4 12 0 16-4zM150 218c14-12 26-4 16 4c-6 4-12 0-16-4z" fill="#ef9aa2"/><circle cx="150" cy="218" r="4.5" fill="#d9707b"/><path d="M146 222L132 250M154 222L168 250" stroke="#ef9aa2" stroke-width="3" stroke-linecap="round"/><path d="M126 250h12l2 16h-16z" fill="#ef9aa2"/><path d="M162 250h12l2 16h-16z" fill="#ef9aa2"/><path d="M150 236c5-6 13-3 11 4c7 2 6 11-1 11c1 7-7 10-10 4c-3 6-11 3-10-4c-7 0-8-9-1-11c-2-7 6-10 11-4z" fill="none" stroke="#ef9aa2" stroke-width="2.4"/><g filter="url(#fz)" fill="url(#wl)"><circle cx="112" cy="238" r="20"/><circle cx="188" cy="238" r="20"/></g></svg>'


def ganji(year):
    return STEMS[(year - 4) % 10] + BRANCHES[(year - 4) % 12] + "年"


def deco():
    return ('<div class="art">' + CLOUD.format(cls="c1") + CLOUD.format(cls="c2")
            + '<div class="hills"><i></i><i></i></div>' + SHEEP + '</div>')


def render(items, now):
    esc = html.escape
    date_label = f"{now.year}년 {now.month}월 {now.day}일 ({WEEKDAYS[now.weekday()]})"
    eyebrow = f"{now.month:02d}.{now.day:02d} {'MON TUE WED THU FRI SAT SUN'.split()[now.weekday()]}"
    total = len(items) + 2
    nexts = [f"{it['cat']} 뉴스" for it in items] + ["오늘의 마무리"]

    def foot(right, i):
        return (f'<div class="foot"><span><b>{BRAND}</b></span>'
                f'<span class="go" data-go="{i}">{esc(right)} <i>→</i></span></div>')

    lis = "".join(
        f"<li><em>{n:02d}</em><b>{esc(it['cat'])}</b><span>{esc(split_title(it['title'])[1])}</span></li>"
        for n, it in enumerate(items[:4], 1))
    more = f'<p class="more">+ {len(items) - 4}개 더</p>' if len(items) > 4 else ""
    cards = [f'''<article class="card cover">
  {deco()}
  <div class="top"><span class="cnt">연합뉴스 주요뉴스</span><span class="cnt">1 / {total}</span></div>
  <div class="body center">
    <span class="seal">{" ".join(ganji(now.year))}</span>
    <p class="eyebrow">GOOD MORNING</p>
    <h3 class="title">{now.month}월 {now.day}일<span class="sub">오늘의 뉴스 {len(items)}</span></h3>
  </div>
  {foot("첫 번째 뉴스", 1)}
</article>''']
    for i, it in enumerate(items, 2):
        label, rest = split_title(it["title"])
        thtml, tsize = two_line_title(rest)
        pill = f"{it['cat']} · {label}" if label else it["cat"]
        desc = short(it.get("desc") or "", 130)
        when = ago(it["when"], now)
        meta = "연합뉴스" + (f" · {when}" if when else "")
        cards.append(f'''<article class="card">
  <div class="top"><span class="pill">{esc(pill)}</span><span class="cnt">{i} / {total}</span></div>
  <div class="body">
    <h3 class="two" style="font-size:{tsize}cqi">{thtml}</h3>
    {f'<div class="sum"><span>요약</span><p>{esc(desc)}</p></div>' if desc else ""}
    <div class="row"><a class="btn" href="{esc(it["link"])}" target="_blank" rel="noopener">기사 원문 보기 <i>↗</i></a><span class="meta">{esc(meta)}</span></div>
  </div>
  {foot("다음 · " + nexts[i - 1], i)}
</article>''')
    cards.append(f'''<article class="card end">
  {deco()}
  <div class="top"><span class="pill">오늘은 여기까지</span><span class="cnt">{total} / {total}</span></div>
  <div class="body center">
    <span class="seal">{" ".join(ganji(now.year))}</span>
    <p class="eyebrow">SEE YOU TOMORROW</p>
    <h3 class="title">내일 또 만나요<span class="sub">매일 아침 8시 30분</span></h3>
    <div class="ends"><span class="cta" data-go="0">처음으로 <i>↺</i></span><a class="cta ghost" href="archive/">지난 카드뉴스 <i>→</i></a></div>
  </div>
  <div class="foot"><span><b>{BRAND}</b></span><span>{esc(date_label)}</span></div>
</article>''')
    return f'''<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>오늘의 카드뉴스 · {esc(date_label)}</title>
<meta name="description" content="매일 아침 8시 30분, 연합뉴스 주요 뉴스 {len(items)}개를 카드뉴스로">
<meta name="theme-color" content="#e8e2d8">
<link rel="manifest" href="manifest.webmanifest">
<link rel="icon" type="image/png" sizes="192x192" href="icon-192.png">
<link rel="apple-touch-icon" href="apple-touch-icon.png">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="카드뉴스">
<meta property="og:title" content="오늘의 카드뉴스 · {esc(date_label)}">
<meta property="og:description" content="{esc(" / ".join(short(split_title(it["title"])[1], 30) for it in items[:3]))}">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.min.css">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Serif+KR:wght@700&text=甲乙丙丁戊己庚辛壬癸子丑寅卯辰巳午未申酉戌亥年&display=swap">
<style>
:root{{--page:#e8e2d8;--card:#f8f5ef;--ink:#3a2321;--muted:#7d6e66;--line:#d9cfc3;--red:#c8414b;--pink:#f2d3cf;--gold:#d6ad62;--hl:#f6d7d4}}
*{{box-sizing:border-box}}
html,body{{margin:0}}
body{{background:var(--page);color:var(--ink);font-family:Pretendard,-apple-system,"Apple SD Gothic Neo","Malgun Gothic",sans-serif;-webkit-font-smoothing:antialiased;min-height:100svh;display:flex;flex-direction:column}}
header{{width:min(100vw - 40px,460px);margin:0 auto;padding:28px 0 16px;display:flex;align-items:flex-end;justify-content:space-between;gap:12px}}
h1{{font-size:26px;font-weight:900;letter-spacing:-.04em;margin:0;color:var(--ink)}}
header p{{margin:4px 0 0;color:var(--muted);font-size:13px}}
.badge{{flex:none;font-size:12px;font-weight:700;color:#fff;background:var(--red);box-shadow:0 0 0 2px var(--page),0 0 0 3px var(--red);border-radius:999px;padding:5px 11px}}
main{{flex:1}}
.viewer{{position:relative;width:min(100vw - 40px,460px);margin:0 auto}}
.deck{{display:flex;overflow-x:auto;scroll-snap-type:x mandatory;scroll-behavior:smooth;scrollbar-width:none;border-radius:4px;box-shadow:0 24px 48px -26px rgba(80,30,25,.5);cursor:grab}}
.deck.drag{{cursor:grabbing;scroll-snap-type:none;scroll-behavior:auto}}
.deck::-webkit-scrollbar{{display:none}}
.card{{position:relative;overflow:hidden;flex:0 0 100%;aspect-ratio:4/5;scroll-snap-align:start;scroll-snap-stop:always;display:flex;flex-direction:column;container-type:inline-size;user-select:none;background:linear-gradient(180deg,#fbf9f5,#f6f1e9)}}
.top{{position:relative;z-index:2;display:flex;justify-content:space-between;align-items:center;padding:8cqi 8cqi 0}}
.pill{{background:var(--red);color:#fff;font-weight:700;font-size:clamp(11px,3cqi,13px);padding:.5em 1.1em;border-radius:999px;box-shadow:0 0 0 2px var(--card),0 0 0 3px #e7a3a8;max-width:70%;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.cnt{{font-size:clamp(11px,3cqi,13px);font-weight:700;color:var(--muted);font-variant-numeric:tabular-nums}}
.body{{position:relative;z-index:2;flex:1;display:flex;flex-direction:column;justify-content:center;gap:clamp(10px,3.4cqi,15px);padding:5cqi 8cqi 6cqi}}
.body.center{{align-items:center;text-align:center;justify-content:flex-start;padding-top:3cqi;gap:2.6cqi;flex:0 0 auto}}
.seal{{display:inline-block;background:var(--red);color:#fff;font-family:"Noto Serif KR","Nanum Myeongjo",serif;font-weight:700;font-size:clamp(13px,4cqi,17px);letter-spacing:.2em;padding:.35em .9em .35em 1.1em;border-radius:999px;box-shadow:0 0 0 2px var(--card),0 0 0 3.5px #e7a3a8}}
.eyebrow{{margin:0;font-size:clamp(10.5px,3.2cqi,13px);font-weight:700;letter-spacing:.22em;color:var(--red)}}
h3{{margin:0;font-weight:800;letter-spacing:-.045em;line-height:1.26;word-break:keep-all;overflow-wrap:anywhere;color:var(--ink)}}
.title{{font-weight:900;font-size:15cqi;line-height:1.05;letter-spacing:-.05em;background:linear-gradient(180deg,#6b2e2c,#2f1d1b);-webkit-background-clip:text;background-clip:text;color:transparent}}
.title .sub{{display:block;margin-top:.32em;font-size:.5em;font-weight:800;letter-spacing:-.03em}}
.two{{line-height:1.22}}
.two .ln{{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;padding-bottom:.04em}}
.t-xl{{font-size:clamp(28px,10.2cqi,41px)}}
.t-l{{font-size:clamp(25px,8.9cqi,36px)}}
.t-m{{font-size:clamp(22px,7.7cqi,31px)}}
.t-s{{font-size:clamp(19px,6.7cqi,26px)}}
mark{{color:var(--red);background:linear-gradient(transparent 60%,var(--hl) 60%,var(--hl) 94%,transparent 94%);padding:0 .05em;-webkit-box-decoration-break:clone;box-decoration-break:clone}}
.desc{{margin:0;color:var(--muted);font-size:clamp(13px,3.7cqi,16px);line-height:1.6;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}}
.meta{{margin:0;color:var(--muted);font-size:clamp(11.5px,3.2cqi,13.5px)}}
.sum{{background:rgba(255,255,255,.78);border-left:3px solid var(--red);border-radius:0 10px 10px 0;padding:3.2cqi 4cqi;box-shadow:0 4px 14px -10px rgba(120,60,30,.35)}}
.sum span{{display:block;font-size:clamp(10.5px,2.9cqi,12px);font-weight:800;letter-spacing:.08em;color:var(--red);margin-bottom:.35em}}
.sum p{{margin:0;color:#4a3833;font-size:clamp(14px,4cqi,17px);line-height:1.68;letter-spacing:-.01em;word-break:keep-all;overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:4;-webkit-box-orient:vertical;overflow:hidden}}
.row{{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-top:2px}}
.btn{{display:inline-flex;align-items:center;min-height:42px;padding:0 1.15em;border-radius:999px;background:var(--red);color:#fff;font-weight:800;font-size:clamp(13.5px,3.7cqi,15.5px);text-decoration:none;box-shadow:0 0 0 2px var(--card),0 0 0 3px #e7a3a8,0 8px 16px -10px rgba(160,40,50,.6);transition:transform .15s,background .15s}}
.btn:hover{{background:#b3343e;transform:translateY(-1px)}}
.btn:focus-visible{{outline:3px solid var(--gold);outline-offset:3px}}
.btn i{{font-style:normal;margin-left:.45em}}
@container (max-width:400px){{.sum p{{-webkit-line-clamp:3;font-size:14.5px}}.t-l{{font-size:26px}}.t-m{{font-size:23px}}.t-s{{font-size:20px}}.btn{{min-height:40px}}}}
.cta{{align-self:flex-start;margin-top:2px;font-size:clamp(13px,3.6cqi,15px);font-weight:800;color:var(--ink);text-decoration:none;cursor:pointer;border-bottom:1.5px solid transparent}}
.center .cta{{align-self:center}}
.cta:hover{{border-color:var(--ink)}}
.cta i,.go i{{font-style:normal;color:var(--red);margin-left:.4em}}
.cta.ghost{{color:var(--muted)}}
.ends{{display:flex;gap:22px;justify-content:center}}
.tocbox{{width:100%;background:rgba(255,255,255,.72);border:1.5px solid var(--gold);border-radius:14px;padding:3.6cqi 4.4cqi;text-align:left;box-shadow:0 6px 18px -12px rgba(120,60,30,.4)}}
.toc{{list-style:none;margin:0;padding:0;display:grid;gap:clamp(4px,1.6cqi,7px);font-size:clamp(11.5px,3.3cqi,13.5px)}}
.toc li{{display:flex;gap:7px;align-items:baseline;min-width:0}}
.toc em{{font-style:normal;font-weight:800;color:var(--red);font-variant-numeric:tabular-nums}}
.toc b{{flex:none;font-weight:700}}
.toc span{{color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.more{{margin:4px 0 0;font-size:clamp(11px,3cqi,12.5px);color:var(--muted)}}
.foot{{position:relative;z-index:3;background:var(--red);color:#fbe7e5;padding:3.4cqi 8cqi;display:flex;justify-content:space-between;align-items:center;gap:10px;font-size:clamp(10.5px,2.9cqi,12px);margin-top:auto}}
.foot b{{color:#fff;letter-spacing:.02em}}
.go{{color:#fff;font-weight:700;cursor:pointer;white-space:nowrap}}
.go i{{color:#fff}}
.art{{position:absolute;inset:auto 0 0 0;height:66cqi;z-index:1;pointer-events:none}}
.sheep{{position:absolute;left:50%;bottom:9.5cqi;width:52cqi;translate:-50% 0;z-index:3;filter:drop-shadow(0 6px 10px rgba(120,50,40,.15))}}
.end .sheep{{width:42cqi}}
.end .title{{font-size:11.5cqi}}
.end .ends{{position:relative;z-index:4}}
.cloud{{position:absolute;z-index:1;fill:#fbf6ea;stroke:var(--gold);stroke-width:1.6;stroke-linejoin:round;filter:drop-shadow(0 3px 4px rgba(120,80,30,.15))}}
.cloud .s{{fill:none;stroke-linecap:round}}
.cloud.c1{{width:28cqi;left:-5cqi;top:4cqi}}
.cloud.c2{{width:24cqi;right:-4cqi;top:12cqi;transform:scaleX(-1)}}
.cloud.corner{{width:22cqi;right:-4cqi;top:17cqi;opacity:.75}}
.hills{{position:absolute;z-index:2;left:0;right:0;bottom:10cqi;height:20cqi;pointer-events:none}}
.hills i{{position:absolute;bottom:0;width:56cqi;height:19cqi;border-radius:50% 50% 0 0/100% 100% 0 0;opacity:.95;background-color:var(--red);background-image:radial-gradient(circle at 100% 150%,var(--red) 24%,var(--pink) 24% 28%,var(--red) 28% 36%,var(--pink) 36% 40%,transparent 40%),radial-gradient(circle at 0 150%,var(--red) 24%,var(--pink) 24% 28%,var(--red) 28% 36%,var(--pink) 36% 40%,transparent 40%),radial-gradient(circle at 50% 100%,var(--pink) 10%,var(--red) 10% 23%,var(--pink) 23% 30%,var(--red) 30% 43%,var(--pink) 43% 50%,var(--red) 50% 63%,var(--pink) 63% 71%,transparent 71%),radial-gradient(circle at 100% 50%,var(--pink) 5%,var(--red) 5% 15%,var(--pink) 15% 20%,var(--red) 20% 29%,var(--pink) 29% 34%,var(--red) 34% 44%,var(--pink) 44% 49%,transparent 49%),radial-gradient(circle at 0 50%,var(--pink) 5%,var(--red) 5% 15%,var(--pink) 15% 20%,var(--red) 20% 29%,var(--pink) 29% 34%,var(--red) 34% 44%,var(--pink) 44% 49%,transparent 49%);background-size:12cqi 6cqi}}
.hills i:first-child{{left:-14cqi}}
.hills i:nth-child(2){{right:-14cqi;height:15cqi}}
.hills b{{position:absolute;left:-5%;right:-5%;bottom:-2cqi;height:10cqi;background:radial-gradient(ellipse 14cqi 7cqi at 10% 70%,#fbf6ea 98%,transparent),radial-gradient(ellipse 16cqi 8cqi at 32% 80%,#fffaf0 98%,transparent),radial-gradient(ellipse 15cqi 7cqi at 58% 75%,#fbf6ea 98%,transparent),radial-gradient(ellipse 16cqi 8cqi at 84% 72%,#fffaf0 98%,transparent)}}
.arrow{{position:absolute;top:50%;translate:0 -50%;width:46px;height:46px;border-radius:50%;border:0;background:#fffaf2;color:var(--red);font-size:18px;font-weight:800;cursor:pointer;box-shadow:0 0 0 1.5px var(--gold),0 6px 16px -8px rgba(0,0,0,.35);transition:opacity .2s,transform .15s}}
.arrow:hover{{transform:scale(1.06)}}
.arrow:disabled{{opacity:0;pointer-events:none}}
.prev{{left:-70px}}.nxt{{right:-70px}}
@media (max-width:640px){{.arrow{{display:none}}}}
.bar{{display:flex;gap:4px;margin:16px auto 0;width:min(100vw - 40px,460px)}}
.bar button{{flex:1;height:4px;padding:0;border:0;border-radius:2px;background:#d6cdc1;cursor:pointer}}
.bar button.on{{background:var(--red)}}
.bar button.seen{{background:#b8a89c}}
.hint{{text-align:center;color:var(--muted);font-size:12.5px;margin:12px 0 0}}
footer{{width:min(100vw - 40px,460px);margin:0 auto;padding:28px 0 calc(32px + env(safe-area-inset-bottom));color:var(--muted);font-size:12px;line-height:1.7;text-align:center}}
footer a{{color:inherit}}
</style>
</head>
<body>
<header>
  <div><h1>오늘의 카드뉴스</h1><p>{esc(date_label)} · {now.strftime("%H:%M")} 업데이트</p></div>
  <span class="badge">매일 08:30</span>
</header>
<main>
<div class="viewer">
  <button class="arrow prev" aria-label="이전 카드">←</button>
  <div class="deck" id="deck">{"".join(cards)}</div>
  <button class="arrow nxt" aria-label="다음 카드">→</button>
</div>
<div class="bar" id="bar"></div>
<p class="hint">옆으로 밀어서 넘겨 보세요</p>
</main>
<footer>
  출처: 연합뉴스 · 기사의 저작권은 연합뉴스에 있습니다.<br><a href="archive/">지난 카드뉴스</a>
</footer>
<script>
(() => {{
  const deck = document.getElementById("deck"), bar = document.getElementById("bar");
  const cards = [...deck.children], prev = document.querySelector(".prev"), next = document.querySelector(".nxt");
  const hint = document.querySelector(".hint");
  if (matchMedia("(pointer:fine)").matches) hint.textContent = "← → 키, 화살표 버튼, 드래그로 넘겨 보세요";
  const segs = cards.map((_, i) => {{
    const b = document.createElement("button");
    b.setAttribute("aria-label", (i + 1) + "번째 카드");
    b.onclick = () => go(i);
    bar.appendChild(b);
    return b;
  }});
  const cur = () => Math.round(deck.scrollLeft / deck.clientWidth);
  const go = i => deck.scrollTo({{left: Math.max(0, Math.min(cards.length - 1, i)) * deck.clientWidth}});
  let last = -1;
  const sync = () => {{
    const i = cur();
    if (i === last) return;
    last = i;
    segs.forEach((d, j) => {{ d.classList.toggle("on", j === i); d.classList.toggle("seen", j < i); }});
    prev.disabled = i === 0;
    next.disabled = i === cards.length - 1;
    history.replaceState(null, "", i ? "#" + (i + 1) : location.pathname + location.search);
  }};
  prev.onclick = () => go(cur() - 1);
  next.onclick = () => go(cur() + 1);
  deck.addEventListener("click", e => {{
    const t = e.target.closest("[data-go]");
    if (t) go(+t.dataset.go);
  }});
  deck.addEventListener("scroll", () => requestAnimationFrame(sync), {{passive: true}});
  document.addEventListener("keydown", e => {{
    if (e.key === "ArrowRight") {{ e.preventDefault(); go(cur() + 1); }}
    if (e.key === "ArrowLeft") {{ e.preventDefault(); go(cur() - 1); }}
  }});
  // 마우스로 끌어서 넘기기
  let x0 = null, s0 = 0, moved = false;
  deck.addEventListener("pointerdown", e => {{
    if (e.pointerType !== "mouse" || e.button !== 0) return;
    x0 = e.clientX; s0 = deck.scrollLeft; moved = false;
  }});
  addEventListener("pointermove", e => {{
    if (x0 === null) return;
    const dx = e.clientX - x0;
    if (Math.abs(dx) > 5 && !moved) {{ moved = true; deck.classList.add("drag"); }}
    if (moved) deck.scrollLeft = s0 - dx;
  }});
  addEventListener("pointerup", e => {{
    if (x0 === null) return;
    const dx = e.clientX - x0, i = Math.round(s0 / deck.clientWidth);
    x0 = null;
    if (!moved) return;
    deck.classList.remove("drag");
    go(Math.abs(dx) > deck.clientWidth * 0.15 ? i - Math.sign(dx) : i);
  }});
  deck.addEventListener("click", e => {{ if (moved) {{ e.preventDefault(); e.stopPropagation(); moved = false; }} }}, true);
  const start = parseInt(location.hash.slice(1), 10);
  if (start > 1) {{ deck.style.scrollBehavior = "auto"; go(start - 1); deck.style.scrollBehavior = ""; }}
  sync();
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {{}});
}})();
</script>
</body>
</html>
'''


def write_archive_index():
    adir = os.path.join(OUT, "archive")
    days = sorted((f[:-5] for f in os.listdir(adir) if re.fullmatch(r"\d{4}-\d{2}-\d{2}\.html", f)), reverse=True)
    links = "".join(f'<li><a href="{d}.html">{d}</a></li>' for d in days)
    with open(os.path.join(adir, "index.html"), "w", encoding="utf-8") as f:
        f.write(
            '<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1"><title>지난 카드뉴스</title>'
            '<style>body{font-family:-apple-system,"Apple SD Gothic Neo","Malgun Gothic",sans-serif;max-width:640px;margin:40px auto;padding:0 20px;line-height:1.9}</style>'
            f'</head><body><h1>지난 카드뉴스</h1><p><a href="../">← 오늘의 카드뉴스</a></p><ul>{links}</ul></body></html>'
        )


def main():
    now = dt.datetime.now(KST)
    items = collect(now=now)
    print(json.dumps(LOG, ensure_ascii=False), file=sys.stderr)
    if len(items) < 3:
        print("[error] no news fetched; keeping previous page", file=sys.stderr)
        sys.exit(1)
    page = render(items, now)
    os.makedirs(os.path.join(OUT, "archive"), exist_ok=True)
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    with open(os.path.join(OUT, "archive", now.strftime("%Y-%m-%d") + ".html"), "w", encoding="utf-8") as f:
        arch = page.replace('href="archive/"', 'href="./"')
        for x in ('manifest.webmanifest', 'icon-192.png', 'apple-touch-icon.png'):
            arch = arch.replace(f'href="{x}"', f'href="../{x}"')
        f.write(arch.replace('register("sw.js")', 'register("../sw.js")'))
    write_archive_index()
    import shutil
    sdir = os.path.join(ROOT, "static")
    for name in os.listdir(sdir):
        shutil.copy2(os.path.join(sdir, name), os.path.join(OUT, name))
    open(os.path.join(OUT, ".nojekyll"), "w").close()
    with open(os.path.join(OUT, "feeds.json"), "w", encoding="utf-8") as f:
        json.dump({"updated": now.isoformat(), "picked": len(items), "feeds": LOG}, f, ensure_ascii=False, indent=1)
    print(f"picked {len(items)}")


if __name__ == "__main__":
    main()
