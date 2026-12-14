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


def render(sections, now):
    esc = html.escape
    date_label = f"{now.year}년 {now.month}월 {now.day}일 ({WEEKDAYS[now.weekday()]})"
    nav = "".join(
        f'<a href="#{s["key"]}" style="--c:{s["color"]}">{s["emoji"]} {esc(s["label"])}</a>' for s in sections
    )
    blocks = []
    for s in sections:
        cards = []
        for i, it in enumerate(s["items"], 1):
            cards.append(
                f'''<a class="card" href="{esc(it["link"])}" target="_blank" rel="noopener" style="--c:{s["color"]}">
  <div class="card-top"><span class="tag">{s["emoji"]} {esc(s["label"])}</span><span class="num">{i:02d}</span></div>
  <h3>{esc(it["title"])}</h3>
  <div class="card-bottom"><span>{esc(it["source"])}</span><span>{esc(ago(it["when"], now))}</span></div>
</a>'''
            )
        blocks.append(
            f'''<section id="{s["key"]}">
  <h2 style="--c:{s["color"]}"><span>{s["emoji"]}</span>{esc(s["label"])}</h2>
  <div class="deck">{"".join(cards)}</div>
</section>'''
        )
    total = sum(len(s["items"]) for s in sections)
    body = "\n".join(blocks) if blocks else '<p class="empty">오늘은 뉴스를 불러오지 못했어요. 잠시 후 다시 확인해 주세요.</p>'
    return f'''<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>오늘의 카드뉴스 · {esc(date_label)}</title>
<meta name="description" content="매일 아침 7시에 정리되는 오늘의 주요 뉴스 카드">
<link rel="preconnect" href="https://cdn.jsdelivr.net">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.min.css">
<style>
:root{{--bg:#f4f5f7;--fg:#111827;--muted:#6b7280;--card:#fff;--line:#e5e7eb}}
@media (prefers-color-scheme:dark){{:root{{--bg:#0f1115;--fg:#f3f4f6;--muted:#9ca3af;--card:#1a1d24;--line:#2a2f3a}}}}
*{{box-sizing:border-box}}
body{{margin:0;font-family:Pretendard,-apple-system,"Apple SD Gothic Neo","Malgun Gothic",sans-serif;background:var(--bg);color:var(--fg);-webkit-font-smoothing:antialiased}}
header{{padding:40px 20px 16px;max-width:1100px;margin:0 auto}}
.eyebrow{{font-size:14px;color:var(--muted);font-weight:600;letter-spacing:.02em}}
h1{{font-size:clamp(28px,5vw,40px);margin:6px 0 4px;letter-spacing:-.02em}}
.sub{{color:var(--muted);font-size:14px;margin:0}}
nav{{position:sticky;top:0;z-index:5;background:color-mix(in srgb,var(--bg) 88%,transparent);backdrop-filter:blur(8px);border-bottom:1px solid var(--line)}}
nav .in{{max-width:1100px;margin:0 auto;padding:10px 20px;display:flex;gap:8px;overflow-x:auto;scrollbar-width:none}}
nav a{{flex:none;text-decoration:none;color:var(--fg);font-size:14px;font-weight:600;padding:7px 12px;border-radius:999px;background:var(--card);border:1px solid var(--line)}}
nav a:hover{{border-color:var(--c);color:var(--c)}}
main{{max-width:1100px;margin:0 auto;padding:8px 0 40px}}
section{{padding:20px 0 4px;scroll-margin-top:60px}}
h2{{font-size:20px;margin:0 20px 12px;display:flex;align-items:center;gap:8px}}
h2 span{{display:inline-grid;place-items:center;width:32px;height:32px;border-radius:10px;background:color-mix(in srgb,var(--c) 15%,transparent)}}
.deck{{display:flex;gap:14px;overflow-x:auto;scroll-snap-type:x mandatory;padding:4px 20px 16px;scrollbar-width:thin}}
.card{{flex:none;width:min(78vw,280px);aspect-ratio:4/5;scroll-snap-align:start;display:flex;flex-direction:column;justify-content:space-between;padding:20px;border-radius:20px;text-decoration:none;color:#fff;background:linear-gradient(155deg,var(--c),color-mix(in srgb,var(--c) 55%,#000));box-shadow:0 6px 18px -8px color-mix(in srgb,var(--c) 70%,transparent);transition:transform .15s}}
.card:hover{{transform:translateY(-3px)}}
.card-top{{display:flex;justify-content:space-between;align-items:center;font-size:13px;font-weight:600}}
.tag{{background:rgba(255,255,255,.2);padding:4px 10px;border-radius:999px}}
.num{{font-size:28px;font-weight:800;opacity:.35}}
.card h3{{font-size:21px;line-height:1.4;margin:0;font-weight:700;letter-spacing:-.01em;word-break:keep-all;display:-webkit-box;-webkit-line-clamp:6;-webkit-box-orient:vertical;overflow:hidden}}
.card-bottom{{display:flex;justify-content:space-between;font-size:13px;opacity:.85;border-top:1px solid rgba(255,255,255,.25);padding-top:12px}}
.empty{{padding:40px 20px;color:var(--muted)}}
footer{{max-width:1100px;margin:0 auto;padding:0 20px 40px;color:var(--muted);font-size:12px;line-height:1.6}}
footer a{{color:inherit}}
</style>
</head>
<body>
<header>
  <div class="eyebrow">☀️ 매일 아침 7시 업데이트</div>
  <h1>오늘의 카드뉴스</h1>
  <p class="sub">{esc(date_label)} · {now.strftime("%H:%M")} 기준 · 뉴스 {total}건</p>
</header>
<nav><div class="in">{nav}</div></nav>
<main>
{body}
</main>
<footer>
  카드를 누르면 원문 기사로 이동해요. 옆으로 밀어서 더 볼 수 있어요.<br>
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
