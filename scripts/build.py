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
SKIP = re.compile(r"흐려|맑아|날씨|기온|최고 \d|비 소식|눈 소식|\[부고\]|\[인사\]|\[게시판\]|\[포토\]|\[그래픽\]|\[표\]|\[오늘의")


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
        if k in seen or not fresh(it) or len(k) < 10 or SKIP.search(it["title"]) or len(picked) >= TOTAL:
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
    s, e = m.span(1)
    while e > s + 1 and title[e - 1] in ",.…·:;":
        e -= 1
    return esc(title[:s]) + "<mark>" + esc(title[s:e]) + "</mark>" + esc(title[e:])


def title_size(text):
    n = len(text)
    if n <= 22:
        return "xl"
    if n <= 38:
        return "l"
    if n <= 56:
        return "m"
    return "s"



def render(items, now):
    esc = html.escape
    date_label = f"{now.year}년 {now.month}월 {now.day}일 ({WEEKDAYS[now.weekday()]})"
    short_date = f"{now.month}월 {now.day}일 {WEEKDAYS[now.weekday()]}요일"
    total = len(items) + 1
    lis = "".join(f"<li><b>{esc(it['cat'])}</b> {esc(split_title(it['title'])[1])}</li>" for it in items[:6])
    if len(items) > 6:
        lis += f'<li class="more">외 {len(items) - 6}개 뉴스</li>'
    cards = [f'''<article class="card cover">
  <div class="top"><span class="pill">연합뉴스 주요뉴스</span><span class="cnt">1 / {total}</span></div>
  <div class="body">
    <h3 class="t-l">{esc(short_date)},<br>오늘 꼭 알아야 할<br><mark>주요 뉴스 {len(items)}가지</mark></h3>
    <ol class="toc">{lis}</ol>
    <p class="next" style="cursor:pointer">넘겨서 확인하기 <b>→</b></p>
  </div>
  <div class="foot"><span><b>{BRAND}</b> · 매일 아침 8시 30분</span><span>출처 연합뉴스</span></div>
</article>''']
    for i, it in enumerate(items, 2):
        label, rest = split_title(it["title"])
        pill = f"{it['cat']} · {label}" if label else it["cat"]
        desc = it.get("desc") or ""
        if len(desc) > 95:
            desc = desc[:95].rsplit(" ", 1)[0] + "…"
        desc_html = f'<p class="desc">{esc(desc)}</p>' if desc else ""
        when = ago(it["when"], now)
        cards.append(f'''<a class="card" href="{esc(it["link"])}" target="_blank" rel="noopener">
  <div class="top"><span class="pill">{esc(pill)}</span><span class="cnt">{i} / {total}</span></div>
  <div class="body">
    <h3 class="t-{title_size(rest)}">{highlight(rest)}</h3>
    {desc_html}
    <p class="next">기사 원문 보기 <b>→</b></p>
  </div>
  <div class="foot"><span><b>{BRAND}</b> · {esc(it["cat"])}{" · " + esc(when) if when else ""}</span><span>출처 연합뉴스</span></div>
</a>''')
    return f'''<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>오늘의 카드뉴스 · {esc(date_label)}</title>
<meta name="description" content="매일 아침 8시 30분, 연합뉴스 주요 뉴스 12개를 카드뉴스로">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.min.css">
<style>
:root{{--page:#efece6;--card:#fdf6e6;--ink:#151515;--muted:#5f5a52;--accent:#f4511e;--hl:#ffe45c}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--page);color:var(--ink);font-family:Pretendard,-apple-system,"Apple SD Gothic Neo","Malgun Gothic",sans-serif;-webkit-font-smoothing:antialiased}}
header{{max-width:520px;margin:0 auto;padding:36px 20px 4px}}
h1{{font-size:clamp(30px,5vw,44px);font-weight:800;letter-spacing:-.03em;margin:14px 0 6px}}
header p{{margin:0;color:var(--muted);font-size:15px}}
main{{padding:18px 0 8px}}
.viewer{{position:relative;width:min(100vw - 40px,480px);margin:0 auto}}
.deck{{display:flex;overflow-x:auto;scroll-snap-type:x mandatory;scroll-behavior:smooth;scrollbar-width:none;box-shadow:0 18px 40px -24px rgba(0,0,0,.45)}}
.deck::-webkit-scrollbar{{display:none}}
.arrow{{position:absolute;top:50%;transform:translateY(-50%);width:44px;height:44px;border-radius:50%;border:1.5px solid var(--ink);background:var(--card);color:var(--ink);font-size:20px;font-weight:800;cursor:pointer;display:grid;place-items:center;z-index:2}}
.arrow:disabled{{opacity:.25;cursor:default}}
.prev{{left:-64px}}.next-btn{{right:-64px}}
@media (max-width:640px){{.arrow{{display:none}}}}
.dots{{display:flex;justify-content:center;gap:6px;margin:16px 0 0}}
.dots button{{width:7px;height:7px;padding:0;border:0;border-radius:999px;background:#c9c3b8;cursor:pointer;transition:width .2s,background .2s}}
.dots button.on{{width:22px;background:var(--accent)}}
.hint{{text-align:center;color:var(--muted);font-size:13px;margin:10px 0 0}}
.card{{flex:0 0 100%;aspect-ratio:4/5;scroll-snap-align:start;scroll-snap-stop:always;background:var(--card);color:var(--ink);text-decoration:none;display:flex;flex-direction:column;padding:8% 8% 6%;container-type:inline-size}}
a.card:hover .next{{text-decoration:underline}}
.top{{display:flex;justify-content:space-between;align-items:center}}
.pill{{display:inline-block;background:var(--accent);color:#fff;font-weight:700;font-size:12px;padding:6px 12px;border-radius:999px;max-width:75%;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.cnt{{font-size:13px;font-weight:600;color:var(--muted)}}
.body{{flex:1;display:flex;flex-direction:column;justify-content:center;gap:14px;min-height:0}}
h3{{margin:0;font-weight:800;letter-spacing:-.035em;line-height:1.28;word-break:keep-all;overflow-wrap:anywhere}}
.t-xl{{font-size:clamp(28px,10.5cqi,38px)}}
.t-l{{font-size:clamp(25px,9cqi,33px)}}
.t-m{{font-size:clamp(22px,7.8cqi,28px)}}
.t-s{{font-size:clamp(19px,6.6cqi,24px)}}
mark{{background:linear-gradient(transparent 52%,var(--hl) 52%,var(--hl) 92%,transparent 92%);color:inherit;padding:0 2px;-webkit-box-decoration-break:clone;box-decoration-break:clone}}
.desc{{margin:0;color:var(--muted);font-size:14.5px;line-height:1.6;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}}
.next{{margin:2px 0 0;font-weight:700;font-size:14px}}
.next b{{color:var(--accent);margin-left:6px}}
.toc{{margin:0;padding-left:20px;color:var(--muted);font-size:12.5px;line-height:1.55}}
.toc li{{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.toc .more{{list-style:none;margin-left:-20px}}
.toc b{{color:var(--ink);margin-right:3px}}
.foot{{border-top:1.5px solid var(--ink);padding-top:12px;display:flex;justify-content:space-between;gap:10px;font-size:11.5px;color:var(--muted)}}
.foot b{{color:var(--ink)}}
footer{{max-width:520px;margin:0 auto;padding:24px 20px 48px;text-align:center;color:var(--muted);font-size:12.5px;line-height:1.7}}
footer a{{color:inherit}}
</style>
</head>
<body>
<header>
  <span class="pill">☀️ 매일 아침 8시 30분 업데이트</span>
  <h1>오늘의 카드뉴스</h1>
  <p>{esc(date_label)} · {now.strftime("%H:%M")} 기준 · 연합뉴스 주요 뉴스 {len(items)}개</p>
</header>
<main>
<div class="viewer">
  <button class="arrow prev" aria-label="이전 뉴스">←</button>
  <div class="deck" id="deck">{"".join(cards)}</div>
  <button class="arrow next-btn" aria-label="다음 뉴스">→</button>
</div>
<div class="dots" id="dots"></div>
<p class="hint">옆으로 밀거나 ← → 키로 넘겨 보세요</p>
</main>
<footer>
  카드를 누르면 연합뉴스 원문 기사로 이동해요.<br>
  출처: 연합뉴스 · 기사의 저작권은 연합뉴스에 있습니다. · <a href="archive/">지난 카드뉴스</a>
</footer>
<script>
(() => {{
  const deck = document.getElementById("deck"), dotsEl = document.getElementById("dots");
  const cards = [...deck.children], prev = document.querySelector(".prev"), next = document.querySelector(".next-btn");
  const dots = cards.map((_, i) => {{
    const b = document.createElement("button");
    b.setAttribute("aria-label", (i + 1) + "번째 카드");
    b.onclick = () => go(i);
    dotsEl.appendChild(b);
    return b;
  }});
  const cur = () => Math.round(deck.scrollLeft / deck.clientWidth);
  const go = i => deck.scrollTo({{left: Math.max(0, Math.min(cards.length - 1, i)) * deck.clientWidth}});
  const sync = () => {{
    const i = cur();
    dots.forEach((d, j) => d.classList.toggle("on", j === i));
    prev.disabled = i === 0;
    next.disabled = i === cards.length - 1;
    history.replaceState(null, "", i ? "#" + (i + 1) : location.pathname);
  }};
  prev.onclick = () => go(cur() - 1);
  next.onclick = () => go(cur() + 1);
  cards[0].querySelector(".next")?.addEventListener("click", () => go(1));
  deck.addEventListener("scroll", () => requestAnimationFrame(sync), {{passive: true}});
  document.addEventListener("keydown", e => {{
    if (e.key === "ArrowRight") go(cur() + 1);
    if (e.key === "ArrowLeft") go(cur() - 1);
  }});
  const start = parseInt(location.hash.slice(1), 10);
  if (start > 1) {{ deck.style.scrollBehavior = "auto"; go(start - 1); deck.style.scrollBehavior = ""; }}
  sync();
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
        f.write(page.replace('href="archive/"', 'href="./"'))
    write_archive_index()
    open(os.path.join(OUT, ".nojekyll"), "w").close()
    with open(os.path.join(OUT, "feeds.json"), "w", encoding="utf-8") as f:
        json.dump({"updated": now.isoformat(), "picked": len(items), "feeds": LOG}, f, ensure_ascii=False, indent=1)
    print(f"picked {len(items)}")


if __name__ == "__main__":
    main()
