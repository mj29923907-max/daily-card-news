#!/usr/bin/env python3
"""Fetch today's major Korean news from free RSS feeds and build a card-news HTML page.

Standard library only. Output: docs/index.html (+ docs/archive/YYYY-MM-DD.html).
"""
import datetime as dt
import email.utils
import html
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET

KST = dt.timezone(dt.timedelta(hours=9))
GN = "https://news.google.com/rss{path}?hl=ko&gl=KR&ceid=KR:ko"

CATEGORIES = [
    # (key, label, emoji, color, url)
    ("top", "주요 뉴스", "📰", "#2563eb", GN.format(path="")),
    ("nation", "사회", "🏙️", "#0d9488", GN.format(path="/headlines/section/topic/NATION")),
    ("business", "경제", "💹", "#16a34a", GN.format(path="/headlines/section/topic/BUSINESS")),
    ("world", "국제", "🌏", "#7c3aed", GN.format(path="/headlines/section/topic/WORLD")),
    ("tech", "IT·과학", "💡", "#ea580c", GN.format(path="/headlines/section/topic/TECHNOLOGY")),
    ("ent", "연예·문화", "🎬", "#db2777", GN.format(path="/headlines/section/topic/ENTERTAINMENT")),
    ("sports", "스포츠", "⚽", "#dc2626", GN.format(path="/headlines/section/topic/SPORTS")),
]
PER_CATEGORY = 6
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs")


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
        # Google News titles end with " - 언론사"
        if source and title.endswith(" - " + source):
            title = title[: -len(" - " + source)].strip()
        elif not source and " - " in title:
            title, source = title.rsplit(" - ", 1)
        pub = it.findtext("pubDate")
        when = None
        if pub:
            try:
                when = email.utils.parsedate_to_datetime(pub).astimezone(KST)
            except (TypeError, ValueError):
                pass
        link = (it.findtext("link") or "").strip()
        if title and link.startswith("http"):
            items.append({"title": title, "source": source, "link": link, "when": when})
    return items


def collect(fetcher=fetch):
    seen, result = set(), []
    for key, label, emoji, color, url in CATEGORIES:
        try:
            items = parse(fetcher(url))
        except Exception as e:  # keep going if one feed fails
            print(f"[warn] {label}: {e}", file=sys.stderr)
            items = []
        picked = []
        for it in items:
            k = re.sub(r"\W", "", it["title"])[:40]
            if k in seen:
                continue
            seen.add(k)
            picked.append(it)
            if len(picked) >= PER_CATEGORY:
                break
        if picked:
            result.append({"key": key, "label": label, "emoji": emoji, "color": color, "items": picked})
    return result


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


def render(sections, now):
    esc = html.escape
    date_label = f"{now.year}년 {now.month}월 {now.day}일 ({WEEKDAYS[now.weekday()]})"
    short_date = f"{now.month}월 {now.day}일 {WEEKDAYS[now.weekday()]}요일"
    nav = "".join(f'<a href="#{s["key"]}">{esc(s["label"])}</a>' for s in sections)
    blocks = []
    for s in sections:
        items = s["items"]
        total = len(items) + 1
        cards = []
        # cover card
        lis = "".join(f"<li>{esc(split_title(it['title'])[1])}</li>" for it in items[:4])
        cards.append(f'''<article class="card cover">
  <div class="top"><span class="pill">오늘의 {esc(s["label"])}</span><span class="cnt">1 / {total}</span></div>
  <div class="body">
    <h3 class="t-l">{esc(short_date)},<br>꼭 알아야 할<br><mark>{esc(s["label"].replace(" 뉴스", ""))} 뉴스 {len(items)}가지</mark></h3>
    <ol class="toc">{lis}</ol>
    <p class="next">넘겨서 확인하기 <b>→</b></p>
  </div>
  <div class="foot"><span><b>{BRAND}</b> · 매일 아침 7시</span><span>출처 Google 뉴스</span></div>
</article>''')
        for i, it in enumerate(items, 2):
            label, rest = split_title(it["title"])
            pill = f"{s['label']} · {label}" if label else s["label"]
            meta = " · ".join(x for x in (it["source"], ago(it["when"], now)) if x)
            last = i == total
            nxt = "다음 분야 보기" if last else "다음 뉴스"
            cards.append(f'''<a class="card" href="{esc(it["link"])}" target="_blank" rel="noopener">
  <div class="top"><span class="pill">{esc(pill)}</span><span class="cnt">{i} / {total}</span></div>
  <div class="body">
    <h3 class="t-{title_size(rest)}">{highlight(rest)}</h3>
    <p class="meta">{esc(meta)}</p>
    <p class="next">기사 원문 보기 <b>→</b></p>
  </div>
  <div class="foot"><span><b>{BRAND}</b> · {esc(s["label"])} {i - 1}</span><span>출처 {esc(it["source"] or "언론사")}</span></div>
</a>''')
        blocks.append(f'''<section id="{s["key"]}">
  <h2>{esc(s["label"])}</h2>
  <div class="deck">{"".join(cards)}</div>
</section>''')
    total_n = sum(len(s["items"]) for s in sections)
    body = "\n".join(blocks)
    return f'''<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>오늘의 카드뉴스 · {esc(date_label)}</title>
<meta name="description" content="매일 아침 7시에 정리되는 오늘의 주요 뉴스 카드뉴스">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.min.css">
<style>
:root{{--page:#efece6;--card:#fdf6e6;--ink:#151515;--muted:#5f5a52;--accent:#f4511e;--hl:#ffe45c}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--page);color:var(--ink);font-family:Pretendard,-apple-system,"Apple SD Gothic Neo","Malgun Gothic",sans-serif;-webkit-font-smoothing:antialiased}}
header{{max-width:1180px;margin:0 auto;padding:44px 24px 12px}}
header .pill{{font-size:13px}}
h1{{font-size:clamp(30px,5vw,44px);font-weight:800;letter-spacing:-.03em;margin:14px 0 6px}}
header p{{margin:0;color:var(--muted);font-size:15px}}
nav{{position:sticky;top:0;z-index:5;background:color-mix(in srgb,var(--page) 90%,transparent);backdrop-filter:blur(8px)}}
nav .in{{max-width:1180px;margin:0 auto;padding:12px 24px;display:flex;gap:8px;overflow-x:auto;scrollbar-width:none}}
nav a{{flex:none;text-decoration:none;color:var(--ink);font-weight:700;font-size:14px;padding:8px 14px;border-radius:999px;border:1.5px solid var(--ink);background:var(--card)}}
nav a:hover{{background:var(--ink);color:var(--card)}}
main{{max-width:1180px;margin:0 auto;padding-bottom:32px}}
section{{padding:26px 0 0;scroll-margin-top:64px}}
h2{{font-size:28px;font-weight:800;letter-spacing:-.02em;margin:0 24px 14px}}
.deck{{display:flex;gap:22px;overflow-x:auto;scroll-snap-type:x mandatory;padding:4px 24px 22px;scrollbar-width:thin}}
.card{{flex:none;width:min(86vw,380px);aspect-ratio:4/5;scroll-snap-align:start;background:var(--card);color:var(--ink);text-decoration:none;display:flex;flex-direction:column;padding:30px 30px 22px;container-type:inline-size;transition:transform .15s,box-shadow .15s}}
a.card:hover{{transform:translateY(-3px);box-shadow:0 10px 24px -14px rgba(0,0,0,.35)}}
.top{{display:flex;justify-content:space-between;align-items:center}}
.pill{{display:inline-block;background:var(--accent);color:#fff;font-weight:700;font-size:12px;padding:6px 12px;border-radius:999px;max-width:75%;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.cnt{{font-size:13px;font-weight:600;color:var(--muted)}}
.body{{flex:1;display:flex;flex-direction:column;justify-content:center;gap:16px;min-height:0}}
h3{{margin:0;font-weight:800;letter-spacing:-.035em;line-height:1.28;word-break:keep-all;overflow-wrap:anywhere}}
.t-xl{{font-size:clamp(28px,10cqi,38px)}}
.t-l{{font-size:clamp(25px,8.6cqi,33px)}}
.t-m{{font-size:clamp(22px,7.4cqi,28px)}}
.t-s{{font-size:clamp(19px,6.2cqi,24px)}}
mark{{background:linear-gradient(transparent 52%,var(--hl) 52%,var(--hl) 92%,transparent 92%);color:inherit;padding:0 2px;-webkit-box-decoration-break:clone;box-decoration-break:clone}}
.meta{{margin:0;color:var(--muted);font-size:15px}}
.next{{margin:4px 0 0;font-weight:700;font-size:14px}}
.next b{{color:var(--accent);margin-left:6px}}
.toc{{margin:0;padding-left:18px;color:var(--muted);font-size:13.5px;line-height:1.6}}
.toc li{{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.foot{{border-top:1.5px solid var(--ink);padding-top:12px;display:flex;justify-content:space-between;gap:10px;font-size:11.5px;color:var(--muted)}}
.foot span:last-child{{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:50%}}
.foot b{{color:var(--ink)}}
footer{{max-width:1180px;margin:0 auto;padding:8px 24px 48px;color:var(--muted);font-size:12.5px;line-height:1.7}}
footer a{{color:inherit}}
</style>
</head>
<body>
<header>
  <span class="pill">☀️ 매일 아침 7시 업데이트</span>
  <h1>오늘의 카드뉴스</h1>
  <p>{esc(date_label)} · {now.strftime("%H:%M")} 기준 · 뉴스 {total_n}건 · 옆으로 넘겨 보세요</p>
</header>
<nav><div class="in">{nav}</div></nav>
<main>
{body}
</main>
<footer>
  카드를 누르면 원문 기사로 이동해요.<br>
  출처: Google 뉴스 RSS · 각 기사의 저작권은 해당 언론사에 있습니다. · <a href="archive/">지난 카드뉴스</a>
</footer>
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
    sections = collect()
    if not sections:
        print("[error] no news fetched; keeping previous page", file=sys.stderr)
        sys.exit(1)
    page = render(sections, now)
    os.makedirs(os.path.join(OUT, "archive"), exist_ok=True)
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    with open(os.path.join(OUT, "archive", now.strftime("%Y-%m-%d") + ".html"), "w", encoding="utf-8") as f:
        f.write(page.replace('href="archive/"', 'href="./"'))
    write_archive_index()
    open(os.path.join(OUT, ".nojekyll"), "w").close()
    print(json.dumps({s["label"]: len(s["items"]) for s in sections}, ensure_ascii=False))


if __name__ == "__main__":
    main()
