"""축제 페이지 말고 사이트의 나머지 페이지를 만든다. build_pages.py 가 끝에서 불러 쓴다 (API 호출 없음).

  /about/ /privacy/ /terms/ /contact/   소개·개인정보처리방침·이용약관·문의 (애드센스 심사 필수)
  /guide/                               모아보기 첫 화면
  /month/2026-12/                       월별 축제 총정리
  /region/seoul/                        지역별 축제
  /theme/winter/                        테마별 축제
  /blog/ , /blog/<글이름>/               content/blog/*.md 로 쓴 글

직접 쓴 글을 얹는 곳
  content/blog/<영문-이름>.md        블로그 글 (맨 위 --- 사이에 title/date/description, _로 시작하면 제외)
  content/intro/month-2026-12.md     월별·지역별·테마별 페이지 맨 위에 붙일 소개글 (없으면 자동 요약만)
  content/intro/region-seoul.md, content/intro/theme-winter.md  …
"""
from __future__ import annotations

import calendar
import html
import json
import os
import re
import shutil
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import build_pages as bp

ROOT = bp.ROOT
SITE = bp.SITE
CONTENT = ROOT / "content"
EMAIL = "contact@gabolkka.com"  # Cloudflare 이메일 라우팅으로 개인 메일함에 전달
POLICY_DATE = "2026-12-08"    # 개인정보처리방침·약관 시행일 (내용을 바꾸면 같이 바꾼다)
OWNED_DIRS = ["weekend", "guide", "month", "region", "theme", "blog", "about", "privacy", "terms", "contact"]

REGION_SLUG = bp.REGION_SLUG
MIN_LIST = 3  # 축제가 이보다 적은 지역·테마는 페이지를 만들지 않는다 (내용 없는 페이지 방지)
DOW = "월화수목금토일"
e = bp.e


# ── 공통 틀 ──────────────────────────────────────────────────────
CSS = """
:root{--bg:#f4f6fa;--surface:#fff;--surface-2:#edf0f6;--line:#dfe3ec;--fg:#16192a;--muted:#646a82;--night:#14205a;--lantern:#ff6b4a;--good:#1f9d6b;
  --f-display:"Black Han Sans","Noto Sans KR",system-ui,sans-serif;--f-body:"Noto Sans KR",system-ui,-apple-system,"Malgun Gothic",sans-serif;color-scheme:light}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#0e1120;--surface:#161a2c;--surface-2:#1f2440;--line:#2b3150;--fg:#eef0fa;--muted:#9aa0bb;--night:#0a1030;--lantern:#ff8366;--good:#3cc48c;color-scheme:dark}}
*{box-sizing:border-box}
html{padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px)}
body{margin:0;background:var(--bg);color:var(--fg);font-family:var(--f-body);font-size:15px;line-height:1.75;word-break:keep-all;overflow-wrap:anywhere}
a{color:inherit} img{max-width:100%}
.wrap{max-width:860px;margin:0 auto;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px))}
.top{background:var(--night);color:#f2f4ff}
.top .wrap{display:flex;align-items:center;gap:14px;height:56px}
.logo{font-family:var(--f-display);font-size:20px;text-decoration:none} .logo b{color:var(--lantern);font-weight:400}
.top .sp{flex:1} .top nav{display:flex;gap:14px;font-size:13px} .top nav a{text-decoration:none;opacity:.85} .top nav a:hover,.top nav a[aria-current]{opacity:1;text-decoration:underline}
.pagehead{padding:34px 0 8px}
.crumbs{font-size:12px;color:var(--muted);margin:0 0 6px} .crumbs a{text-decoration:none}
h1{font-family:var(--f-display);font-weight:400;font-size:clamp(26px,5vw,36px);line-height:1.25;margin:0;text-wrap:balance;word-break:keep-all}
.lead{color:var(--muted);margin:10px 0 0;max-width:70ch}
h2{font-size:20px;margin:36px 0 12px} h3{font-size:16px;margin:24px 0 8px}
.prose p,.prose li{max-width:70ch} .prose p{margin:0 0 14px}
.prose li.sub{list-style:circle;margin-left:22px;font-size:14px}
.prose blockquote{margin:0 0 14px;padding:4px 14px;border-left:3px solid var(--lantern);color:var(--muted)}
.prose figure{margin:18px 0} .prose figure img{border-radius:12px;display:block} .prose figcaption{font-size:12px;color:var(--muted);margin-top:6px}
.box{background:var(--surface);border:1px solid var(--line);border-radius:16px;padding:18px 20px}
.intro{margin-top:18px}
.intro p{margin:0 0 10px} .intro p:last-child{margin:0}
.summary{margin-top:14px;font-size:14px;color:var(--muted)}
.wxgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px}
.wxgrid div{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:8px 12px;font-size:13px;display:flex;flex-direction:column;gap:1px}
.wxgrid b{font-size:14px}.wxgrid b small{font-weight:400;color:var(--muted);font-size:11px}.wxgrid em{font-style:normal;color:var(--muted);margin-right:4px}.wxgrid i{font-style:normal;color:var(--muted);font-size:11px}
.wxnote{font-size:12px;color:var(--muted);margin-top:6px}
.stats{display:flex;gap:10px;flex-wrap:wrap;margin-top:16px}
.stat{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:8px 14px;min-width:96px}
.stat small{display:block;font-size:12px;color:var(--muted)} .stat b{font-size:20px}
.gubar{position:sticky;top:0;z-index:5;background:var(--bg);padding:10px 0 8px;margin:18px 0 4px;border-bottom:1px solid var(--line)}
.gusearch input{width:100%;box-sizing:border-box;font:inherit;font-size:15px;padding:10px 14px;border:1px solid var(--line);border-radius:12px;background:var(--surface)}
.guchips{display:flex;gap:6px;overflow-x:auto;padding:8px 0 2px;scrollbar-width:thin}
.guchips button{flex:0 0 auto;font:inherit;font-size:13px;border:1px solid var(--line);background:var(--surface);border-radius:999px;padding:5px 12px;cursor:pointer;color:var(--fg)}
.guchips button.on{background:var(--night,#14205a);border-color:transparent;color:#fff;font-weight:700}
.guinfo{margin:6px 0 0;font-size:13px;font-weight:700;color:var(--fg)}
.fcard[hidden],.sg[hidden],.summary[hidden]{display:none}
.flist{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:10px}
.fcard{display:flex;gap:12px;background:var(--surface);border:1px solid var(--line);border-radius:14px;padding:10px;text-decoration:none;min-width:0}
.fcard:hover{border-color:var(--lantern)}
.fcard .th{width:72px;height:72px;flex:none;border-radius:10px;background:var(--surface-2);overflow:hidden;display:flex;align-items:center;justify-content:center}
.fcard .th img{width:100%;height:100%;object-fit:contain;display:block}
.phsrc{font-size:11px;color:var(--muted);margin:6px 2px 0}
.fcard .tx{min-width:0;display:flex;flex-direction:column;gap:2px}
.fcard b{font-size:15px;line-height:1.35;overflow-wrap:anywhere}
.fcard span{font-size:12px;color:var(--muted)}
.tag{display:inline-block;font-size:11px;border-radius:999px;padding:1px 8px;background:var(--surface-2);color:var(--fg);margin-right:4px}
.tag.on{background:var(--lantern);color:#fff} .tag.free{background:var(--good);color:#fff}
.tag.kid{background:#ffd978;color:#16192a} .fcard.scard b::after{content:" ↗";color:var(--muted);font-weight:400;font-size:12px}
.jump{display:flex;align-items:center;justify-content:space-between;gap:10px;margin:18px 0 0;background:var(--night);color:#fff;border-radius:14px;padding:14px 16px;text-decoration:none;font-weight:700}
.jump small{display:block;font-weight:500;font-size:12.5px;color:rgba(255,255,255,.75)} .jump i{font-style:normal;color:var(--lantern);font-size:20px}
.links{display:flex;flex-wrap:wrap;gap:8px}
.links a{background:var(--surface);border:1px solid var(--line);border-radius:999px;padding:6px 14px;font-size:14px;text-decoration:none}
.links a:hover{border-color:var(--lantern)} .links a small{color:var(--muted);margin-left:4px}
.posts{display:flex;flex-direction:column;gap:10px}
.posts a{display:block;background:var(--surface);border:1px solid var(--line);border-radius:14px;padding:14px 18px;text-decoration:none}
.posts a:hover{border-color:var(--lantern)} .posts b{font-size:17px} .posts p{margin:4px 0 0;font-size:14px;color:var(--muted)} .posts time{font-size:12px;color:var(--muted)}
.cta{margin-top:40px;text-align:center}
.cta a{display:inline-block;background:var(--night);color:#fff;border-radius:12px;padding:12px 22px;font-weight:700;text-decoration:none}
.sitefoot{margin-top:56px;border-top:1px solid var(--line);padding-block:24px 40px;color:var(--muted);font-size:12px}
.sitefoot nav{display:flex;flex-wrap:wrap;gap:6px 14px;margin-bottom:8px} .sitefoot nav a{text-decoration:none} .sitefoot nav a:hover{text-decoration:underline}
.tablewrap{overflow-x:auto;margin:0 0 18px;-webkit-overflow-scrolling:touch} .tablewrap table{margin:0;min-width:520px}
table{border-collapse:collapse;width:100%;font-size:14px;margin:0 0 14px} th,td{border:1px solid var(--line);padding:6px 10px;text-align:left;vertical-align:top} th{background:var(--surface-2)}
"""

OG = None          # og_images.OgMaker (build 에서 받음)
DEFAULT_OG = ""    # 따로 이미지가 없는 페이지의 공유 이미지
FOOT_LINKS = [("/", "축제 캘린더"), ("/weekend/", "이번 주말 축제"), ("/guide/", "축제 모아보기"), ("/blog/", "블로그"), ("/about/", "소개"),
              ("/privacy/", "개인정보처리방침"), ("/terms/", "이용약관"), ("/contact/", "문의")]
BEACON = """<script defer src="https://static.cloudflareinsights.com/beacon.min.js" data-cf-beacon='{"token": "5b5a16e3a70e461e8b40a0dcea46a81f"}'></script>"""


def footer_html(has_blog: bool) -> str:
    links = [(h, t) for h, t in FOOT_LINKS if has_blog or h != "/blog/"]
    nav = "".join(f'<a href="{h}">{t}</a>' for h, t in links)
    return (f'<footer class="sitefoot"><nav>{nav}</nav>가볼까 · 축제 정보 출처: 한국관광공사 TourAPI. '
            "일정과 요금은 주최 측 사정으로 바뀔 수 있어요. 방문 전 공식 안내를 확인하세요.</footer>")


NO_AD_PATHS = {"/about/", "/privacy/", "/terms/", "/contact/"}  # 안내 페이지에는 광고를 넣지 않는다


LONG_PAGE_HEADS = 6   # h2 가 이만큼 이상이면 쿠팡 배너를 두 개 넣는다


def with_ad(body: str) -> str:
    """쿠팡 배너를 본문 가운데 소제목(h2) 앞에 넣는다. 소제목이 2개 미만이면 본문 끝에 둔다."""
    heads = [m.start() for m in re.finditer(r"<h2[ >]", body)]
    if len(heads) < 2:
        return body + bp.COUPANG_HTML
    if len(heads) >= LONG_PAGE_HEADS:   # 소제목이 많은 긴 페이지는 1/3, 2/3 지점에 두 번
        ats = [heads[len(heads) // 3], heads[len(heads) * 2 // 3]]
    else:
        ats = [heads[len(heads) // 2]]
    for at in reversed(ats):
        body = body[:at] + bp.COUPANG_HTML + body[at:]
    return body


def page(path: str, title: str, desc: str, body: str, *, has_blog: bool, ld: list[dict] | None = None,
         og_type: str = "website", image: str = "", nav: str = "") -> str:
    url = f"{SITE}{path}"
    image = image or DEFAULT_OG
    if image.startswith("/"):
        image = SITE + image
    og_meta = (f'<meta property="og:image" content="{e(image)}"><meta name="twitter:card" content="summary_large_image">'
               f'<meta name="twitter:image" content="{e(image)}">') if image else ""
    nav_items = [("/", "캘린더"), ("/weekend/", "이번 주말"), ("/guide/", "모아보기")] + ([("/blog/", "블로그")] if has_blog else [])
    cur = ' aria-current="page"'
    nav_html = "".join(f'<a href="{h}"{cur if h == nav else ""}>{t}</a>' for h, t in nav_items)
    lds = "".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>' for x in ld or [])
    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="{og_type}">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{url}">
{og_meta}
<meta property="og:locale" content="ko_KR">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Black+Han+Sans&family=Noto+Sans+KR:wght@400;500;700&display=swap">
{lds}
<style>{CSS}{bp.SHARE_CSS}{bp.GEAR_CSS}</style>
</head>
<body>
<header class="top"><div class="wrap"><a class="logo" href="/">가볼<b>까</b></a><span class="sp"></span><nav>{nav_html}</nav></div></header>
<main class="wrap">
{with_ad(body) if path not in NO_AD_PATHS else body}
{footer_html(has_blog)}
</main>
{bp.SHARE_JS}
{BEACON}
</body>
</html>
"""


def crumbs_ld(trail: list[tuple[str, str]]) -> dict:
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n, "item": f"{SITE}{p}"} for i, (n, p) in enumerate(trail)]}


def crumbs_html(trail: list[tuple[str, str]]) -> str:
    return '<p class="crumbs">' + " › ".join(f'<a href="{p}">{e(n)}</a>' for n, p in trail[:-1]) + "</p>"


def write(path: str, text: str) -> None:
    out = ROOT / path.strip("/") / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")


# ── 마크다운 (블로그·소개글용, 자주 쓰는 문법만) ─────────────────────
def inline(text: str) -> str:
    t = e(text)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", lambda m: f'<a href="{m.group(2)}"'
               + ('' if m.group(2).startswith("/") else ' target="_blank" rel="noopener"') + f">{m.group(1)}</a>", t)
    return t


def markdown(md: str, fest_by_id: dict[str, dict]) -> str:
    out, para, lst, table = [], [], None, []  # lst: ("ul"|"ol", [items]), table: 표 줄들

    def cells(row: str) -> list[str]:
        return [c.strip() for c in row.strip().strip("|").split("|")]

    def flush() -> None:
        nonlocal para, lst, table
        if para:
            out.append(f"<p>{inline(' '.join(para))}</p>")
            para = []
        if lst:
            out.append(f"<{lst[0]}>" + "".join(
                f'<li class="sub">{inline(x[2:])}</li>' if x.startswith("\t\t") else f"<li>{inline(x)}</li>" for x in lst[1])
                + f"</{lst[0]}>")
            lst = None
        if table:  # | 머리 | … |  /  |---|---|  /  | 값 | … |
            rows = [r for r in table if not re.fullmatch(r"\|?[\s:|-]+\|?", r)]
            head, body = rows[0], rows[1:]
            out.append('<div class="tablewrap"><table><thead><tr>' + "".join(f"<th>{inline(c)}</th>" for c in cells(head))
                       + "</tr></thead><tbody>" + "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in cells(r)) + "</tr>" for r in body)
                       + "</tbody></table></div>")
            table = []

    for raw in md.splitlines():
        line = raw.rstrip()
        s = line.strip()
        if s.startswith("|"):
            if not table:
                flush()
            table.append(s)
            continue
        if table:
            flush()
        if not s:
            flush()
            continue
        if m := re.match(r"^(#{2,3})\s+(.+)$", s):
            flush()
            out.append(f"<h{len(m.group(1))}>{inline(m.group(2))}</h{len(m.group(1))}>")
        elif m := re.match(r"^!\[([^\]]*)\]\(([^)\s]+)\)$", s):
            flush()
            cap = f"<figcaption>{e(m.group(1))}</figcaption>" if m.group(1) else ""
            out.append(f'<figure><img src="{e(m.group(2))}" alt="{e(m.group(1))}" loading="lazy">{cap}</figure>')
        elif m := re.match(r"^\[\[축제:(\d+)\]\]$", s):
            flush()
            if f := fest_by_id.get(m.group(1)):
                out.append(f'<div class="flist">{fest_card(f, date.today().isoformat())}</div>')
        elif m := re.match(r"^\[\[준비물:([a-z,]+)(?:\|([^|\]]*)\|([^\]]*))?\]\]$", s):
            flush()  # [[준비물:hotpack,blanket|제목|설명]] → 쿠팡 상품 박스 (광고 표시 문구 포함)
            out.append(bp.gear_box(m.group(1).split(","), m.group(2) or "가기 전에 챙기면 좋은 것", m.group(3) or ""))
        elif s.startswith(">"):
            flush()
            out.append(f"<blockquote>{inline(s.lstrip('> '))}</blockquote>")
        elif m := re.match(r"^([-*]|\d+\.)\s+(.+)$", s):
            kind = "ol" if m.group(1)[0].isdigit() else "ul"
            if para:
                out.append(f"<p>{inline(' '.join(para))}</p>")
                para = []
            if not lst or lst[0] != kind:
                flush()
                lst = (kind, [])
            indented = len(line) - len(line.lstrip()) >= 2  # 들여쓴 줄은 하위 항목
            lst[1].append(("\t\t" if indented else "") + m.group(2))
        else:
            if lst:
                flush()
            para.append(s)
    flush()
    return "\n".join(out)


def front_matter(text: str) -> tuple[dict, str]:
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", text, flags=re.S)
    if not m:
        return {}, text
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip('"')
    return meta, m.group(2)


def intro_html(name: str, fest_by_id: dict) -> str:
    p = CONTENT / "intro" / f"{name}.md"
    if not p.exists():
        return ""
    return f'<div class="box intro prose">{markdown(p.read_text(encoding="utf-8"), fest_by_id)}</div>'


# ── 축제 카드·집계 ───────────────────────────────────────────────
def md(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.month}.{d.day}({DOW[d.weekday()]})"


def thumb(f: dict) -> str:
    """목록 카드용 작은 사진. 추천 카드와 같은 기준(공공누리 1·3유형, 포스터 제외, 대표 이미지 안 씀)."""
    im = photo_item(f)
    if not im:
        return ""
    return (im.get("smallimageurl") or im.get("originimgurl") or "").replace("http://", "https://")


def fest_card(f: dict, today: str) -> str:
    on = f["start"] <= today <= f["end"]
    period = md(f["start"]) if f["start"] == f["end"] else f"{md(f['start'])} ~ {md(f['end'])}"
    place = " ".join((f.get("place") or "").split()[:2]) or f["region"]
    tags = ('<i class="tag on">진행 중</i>' if on else "") + ('<i class="tag free">무료</i>' if f.get("free") is True else "")
    img = thumb(f)
    th = f'<span class="th"><img src="{e(img)}" alt="" loading="lazy"></span>' if img else '<span class="th"></span>'
    return (f'<a class="fcard" href="/festival/{e(f["id"])}/">{th}<span class="tx"><b>{e(f["name"])}</b>'
            f'<span>{period}</span><span>{tags}{e(place)}</span></span></a>')


def fest_list(fs: list[dict], today: str) -> str:
    cards = "".join(fest_card(f, today) for f in fs)
    src = '<p class="phsrc">사진 출처: 한국관광공사 (공공누리) · 원본을 자르지 않고 실었어요</p>' if "<img " in cards else ""
    return '<div class="flist">' + cards + "</div>" + src


def top_counts(values: list[str], n: int = 3, label=lambda x: x) -> str:
    return ", ".join(f"{label(k)}({c}개)" for k, c in Counter(values).most_common(n))


def theme_name(t: str) -> str:
    return bp.THEME.get(t, bp.THEME["etc"])[0]


def item_list_ld(name: str, fs: list[dict]) -> dict:
    return {"@context": "https://schema.org", "@type": "ItemList", "name": name, "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "url": f"{SITE}/festival/{f['id']}/", "name": f["name"]}
        for i, f in enumerate(fs[:50])]}


def stats_html(pairs: list[tuple[str, int]]) -> str:
    return '<div class="stats">' + "".join(f'<div class="stat"><small>{k}</small><b>{v}</b></div>' for k, v in pairs) + "</div>"


def by_month_sections(fs: list[dict], today: str) -> str:
    """진행 중 / 다음 달들로 나눠 보여준다."""
    now = [f for f in fs if f["start"] <= today]
    later = [f for f in fs if f["start"] > today]
    out = ""
    if now:
        out += f"<h2>지금 진행 중 <small>({len(now)})</small></h2>" + fest_list(sorted(now, key=lambda f: f["end"]), today)
    months: dict[str, list] = {}
    for f in sorted(later, key=lambda f: f["start"]):
        months.setdefault(f["start"][:7], []).append(f)
    for ym, group in months.items():
        y, m = ym.split("-")
        label = f"{int(y)}년 {int(m)}월"
        if (ROOT / "month" / ym / "index.html").exists():  # 월별 페이지가 먼저 만들어져 있을 때만 링크
            label = f'<a href="/month/{ym}/">{label}</a>'
        out += f'<h2>{label} 시작 <small>({len(group)})</small></h2>' + fest_list(group, today)
    return out


# ── 페이지들 ─────────────────────────────────────────────────────
def month_pages(items: list[dict], today: str, has_blog: bool, fest_by_id: dict) -> list[tuple[str, str, int]]:
    """오늘이 속한 달부터, 축제가 있는 달마다 한 페이지."""
    t = date.fromisoformat(today)
    pages = []
    for k in range(0, 7):
        y, m = (t.year + (t.month - 1 + k) // 12), (t.month - 1 + k) % 12 + 1
        first, last = date(y, m, 1).isoformat(), date(y, m, calendar.monthrange(y, m)[1]).isoformat()
        ym = first[:7]
        fs = [f for f in items if f["start"] <= last and f["end"] >= first and f["end"] >= today]
        short = sorted([f for f in fs if not f.get("long")], key=lambda f: (f["start"], f["name"]))
        long_ = sorted([f for f in fs if f.get("long")], key=lambda f: f["end"])
        if len(short) < MIN_LIST:
            continue
        new = [f for f in short if f["start"] >= first]
        free = [f for f in short if f.get("free") is True]
        # 축제가 가장 많은 주말
        best, best_n = None, 0
        for day in range(1, calendar.monthrange(y, m)[1] + 1):
            d = date(y, m, day)
            if d.weekday() != 5 or d.isoformat() < today:
                continue
            sat, sun = d.isoformat(), (d + timedelta(days=1)).isoformat()
            n = sum(1 for f in short if f["start"] <= sun and f["end"] >= sat)
            if n > best_n:
                best, best_n = d, n
        label = f"{y}년 {m}월"
        summary = (f"{label}에는 전국에서 축제 {len(short)}개가 열려요(두 달 넘게 이어지는 장기 행사 제외). "
                   f"이 중 {len(new)}개가 이달에 새로 시작하고, 무료 축제는 {len(free)}개예요. "
                   f"축제가 많은 지역은 {top_counts([f['region'] for f in short])} 순이고, "
                   f"테마로는 {top_counts([f['theme'] for f in short], 2, theme_name)}가 많아요.")
        if best:
            summary += f" 축제가 가장 많이 겹치는 주말은 {best.month}월 {best.day}일(토) 주말로, {best_n}개가 열려요."
        path = f"/month/{ym}/"
        trail = [("가볼까", "/"), ("축제 모아보기", "/guide/"), (f"{label} 축제", path)]
        body = (f'<div class="pagehead">{crumbs_html(trail)}<h1>{label} 전국 축제 일정 총정리</h1>'
                f'<p class="lead">{e(summary)}</p>{bp.SHARE_HTML}'
                + stats_html([("이달 축제", len(short)), ("새로 시작", len(new)), ("무료", len(free))]) + "</div>"
                + intro_html(f"month-{ym}", fest_by_id))
        weeks: dict[str, list] = {}
        for f in short:
            s = max(f["start"], first)
            d = date.fromisoformat(s)
            wk = (d.day - 1 + date(y, m, 1).weekday()) // 7 + 1
            weeks.setdefault(f"{m}월 {wk}째 주 시작" if f["start"] >= first else "지난달부터 이어지는 축제", []).append(f)
        order = sorted(weeks, key=lambda k: (k != "지난달부터 이어지는 축제", k))
        for k in order:
            body += f"<h2>{e(k)} <small>({len(weeks[k])})</small></h2>" + fest_list(weeks[k], today)
        if long_:
            body += f"<h2>이달에도 볼 수 있는 장기 행사 <small>({len(long_)})</small></h2>" + fest_list(long_, today)
        body += '<div class="cta"><a href="/">달력으로 날짜별 보기 →</a></div>'
        desc = f"{label} 전국 축제 {len(short)}개 일정을 주별로 정리했어요. 무료 축제 {len(free)}개, 지역·테마별 정보."
        write(path, page(path, f"{label} 전국 축제 일정 총정리 ({len(short)}개) | 가볼까", desc, body, has_blog=has_blog,
                         ld=[crumbs_ld(trail), item_list_ld(f"{label} 축제", short)], nav="/guide/",
                         image=hub_og(f"page/month-{ym}.jpg", f"{label} 축제 총정리", "월별 총정리", len(short), "#9b74f7")))
        pages.append((path, label, len(short)))
    return pages


def active(items: list[dict], today: str) -> list[dict]:
    return [f for f in items if f["end"] >= today and not f.get("long")]


def hub_paths(items: list[dict], today: str) -> set[str]:
    """만들어질 지역·테마 페이지 주소 (축제 상세페이지가 없는 페이지로 링크하지 않게)."""
    act = active(items, today)
    regions = Counter(f["region"] for f in act)
    themes = Counter(t for f in act for t in (f.get("tags") or [f["theme"]]))
    return ({f"/region/{s}/" for r, s in REGION_SLUG.items() if regions[r] >= MIN_LIST}
            | {f"/theme/{t}/" for t in bp.THEME if themes[t] >= MIN_LIST})


def region_pages(items, today, has_blog, fest_by_id) -> list[tuple[str, str, int]]:
    pages = []
    act = active(items, today)
    for region, slug in REGION_SLUG.items():
        fs = [f for f in act if f["region"] == region]
        if len(fs) < MIN_LIST:
            continue
        on = [f for f in fs if f["start"] <= today]
        free = [f for f in fs if f.get("free") is True]
        longest = max(fs, key=lambda f: (date.fromisoformat(f["end"]) - date.fromisoformat(f["start"])).days)
        ldays = (date.fromisoformat(longest["end"]) - date.fromisoformat(longest["start"])).days + 1
        summary = (f"{region}에서 지금 진행 중이거나 앞으로 열릴 축제는 {len(fs)}개예요. "
                   f"지금 열리고 있는 축제가 {len(on)}개, 무료 축제가 {len(free)}개이고, "
                   f"테마로는 {top_counts([f['theme'] for f in fs], 2, theme_name)}가 많아요. "
                   f"가장 길게 열리는 축제는 {longest['name']}({ldays}일간)이에요.")
        path = f"/region/{slug}/"
        trail = [("가볼까", "/"), ("축제 모아보기", "/guide/"), (f"{region} 축제", path)]
        body = (f'<div class="pagehead">{crumbs_html(trail)}<h1>{region} 축제 일정</h1><p class="lead">{e(summary)}</p>{bp.SHARE_HTML}'
                + stats_html([("전체", len(fs)), ("진행 중", len(on)), ("무료", len(free))]) + "</div>"
                + JUMP_LINKS.get(path, "")
                + intro_html(f"region-{slug}", fest_by_id) + by_month_sections(fs, today)
                + '<div class="cta"><a href="/">달력으로 날짜별 보기 →</a></div>')
        desc = f"{region} 지역 축제 {len(fs)}개의 일정·장소를 한눈에. 진행 중 {len(on)}개, 무료 {len(free)}개."
        write(path, page(path, f"{region} 축제 일정 모음 ({len(fs)}개) | 가볼까", desc, body, has_blog=has_blog,
                         ld=[crumbs_ld(trail), item_list_ld(f"{region} 축제", fs)], nav="/guide/",
                         image=hub_og(f"page/region-{slug}.jpg", f"{region} 축제 일정", "지역별", len(fs), "#34b27d")))
        pages.append((path, region, len(fs)))
    return pages


def theme_pages(items, today, has_blog, fest_by_id) -> list[tuple[str, str, int]]:
    pages = []
    act = active(items, today)
    for key, (name, _, _) in bp.THEME.items():
        fs = [f for f in act if key in (f.get("tags") or [f["theme"]])]
        if len(fs) < MIN_LIST:
            continue
        on = [f for f in fs if f["start"] <= today]
        free = [f for f in fs if f.get("free") is True]
        summary = (f"'{name}' 테마로 분류된 축제는 지금 {len(fs)}개예요. "
                   f"진행 중 {len(on)}개, 무료 {len(free)}개이고, "
                   f"지역별로는 {top_counts([f['region'] for f in fs])} 순으로 많아요.")
        path = f"/theme/{key}/"
        trail = [("가볼까", "/"), ("축제 모아보기", "/guide/"), (f"{name} 축제", path)]
        body = (f'<div class="pagehead">{crumbs_html(trail)}<h1>{name} 축제 모음</h1><p class="lead">{e(summary)}</p>{bp.SHARE_HTML}'
                + stats_html([("전체", len(fs)), ("진행 중", len(on)), ("무료", len(free))]) + "</div>"
                + intro_html(f"theme-{key}", fest_by_id) + by_month_sections(fs, today)
                + '<p class="summary">테마는 축제 이름과 관광공사 분류를 보고 자동으로 나눠서 일부 다를 수 있어요.</p>'
                + '<div class="cta"><a href="/">달력으로 날짜별 보기 →</a></div>')
        desc = f"{name} 테마 축제 {len(fs)}개 일정 모음. 진행 중 {len(on)}개, 무료 {len(free)}개, 지역별 정리."
        write(path, page(path, f"{name} 축제 일정 모음 ({len(fs)}개) | 가볼까", desc, body, has_blog=has_blog,
                         ld=[crumbs_ld(trail), item_list_ld(f"{name} 축제", fs)], nav="/guide/",
                         image=hub_og(f"page/theme-{key}.jpg", f"{name} 축제 모음", "테마별", len(fs), bp.THEME[key][1])))
        pages.append((path, name, len(fs)))
    return pages


# 시즌 특집: 정해진 기간에만 만드는 모아보기 (키워드로 고름)
SUNRISE_EVE = ("해넘이", "카운트다운", "타종", "제야")
SUNRISE_DAY = ("해맞이", "해돋이", "일출", "해오름", "새해")


def season_pages(items, today, has_blog) -> list[tuple[str, str, int]]:
    """해맞이·해넘이 모아보기: 11월 15일 ~ 1월 1일에만, 축제가 MIN_LIST 개 이상일 때 만든다."""
    md_ = today[5:]
    if not (md_ >= "11-15" or md_ <= "01-01"):
        return []
    year = int(today[:4]) + (1 if md_ >= "11-15" else 0)  # 맞이하는 새해
    lo, hi = f"{year - 1}-12-30", f"{year}-01-02"
    fs = [f for f in active(items, today) if f["start"] <= hi and f["end"] >= lo
          and any(k in f["name"] for k in SUNRISE_EVE + SUNRISE_DAY)]
    if len(fs) < MIN_LIST:
        return []
    fs.sort(key=lambda f: (f["start"], f["region"]))
    eve = [f for f in fs if any(k in f["name"] for k in SUNRISE_EVE)]
    day = [f for f in fs if any(k in f["name"] for k in SUNRISE_DAY) or f not in eve]
    free = [f for f in fs if f.get("free") is True]
    name = f"{year} 해맞이·해넘이 축제"
    path = "/guide/sunrise/"
    trail = [("가볼까", "/"), ("축제 모아보기", "/guide/"), (name, path)]
    rows = "".join(f'<tr><td><a href="/festival/{e(f["id"])}/">{e(f["name"])}</a></td><td>{e(f["region"])}</td>'
                   f'<td>{md(f["start"])}{"" if f["start"] == f["end"] else " ~ " + md(f["end"])}</td></tr>' for f in fs)
    summary = (f"{year - 1}년 마지막 날과 {year}년 첫날에 열리는 해넘이·해맞이 행사를 모았어요. "
               f"지금 관광공사에 올라온 행사는 {len(fs)}개이고, "
               f"{'·'.join(dict.fromkeys(f['region'] for f in fs))}에서 열려요.")
    tips = ('<div class="box intro prose"><h2>해맞이 가기 전에</h2><ul>'
            '<li>명소는 해 뜨기 1~2시간 전부터 붐벼요. 일찍 도착해서 자리를 잡으세요.</li>'
            '<li>행사장 주변은 도로 통제와 주차 혼잡이 심해요. 셔틀버스나 대중교통 안내를 먼저 확인하세요.</li>'
            '<li>바닷가와 산은 새벽 바람이 매서워요. 방한복, 핫팩, 담요를 챙기세요.</li>'
            '<li>일출 시각은 지역마다 달라요. 한국천문연구원 천문우주정보에서 지역별 시각을 확인할 수 있어요.</li>'
            '</ul></div>')
    body = (f'<div class="pagehead">{crumbs_html(trail)}<h1>{name} 일정 모음</h1><p class="lead">{e(summary)}</p>{bp.SHARE_HTML}'
            + stats_html([("전체", len(fs)), ("해넘이·제야", len(eve)), ("무료", len(free))]) + "</div>"
            + '<div class="tablewrap"><table><thead><tr><th>행사</th><th>지역</th><th>날짜</th></tr></thead><tbody>'
            + rows + "</tbody></table></div>"
            + (f"<h2>12월 31일 밤: 해넘이·카운트다운 <small>({len(eve)})</small></h2>" + fest_list(eve, today) if eve else "")
            + (f"<h2>1월 1일 아침: 해맞이 <small>({len(day)})</small></h2>" + fest_list(day, today) if day else "")
            + tips
            + '<p class="summary">행사 이름에 해맞이·해넘이·일출 같은 말이 들어간 축제를 자동으로 모았어요. 관광공사에 새로 올라오면 매일 새벽 추가돼요. '
              '일정과 교통 통제는 바뀔 수 있으니 출발 전에 공식 안내를 확인하세요.</p>'
            + '<div class="cta"><a href="/">달력으로 날짜별 보기 →</a></div>')
    desc = f"{year} 새해 해맞이·해넘이 행사 {len(fs)}개 일정 모음. 12월 31일 카운트다운부터 1월 1일 일출 행사까지 지역별로 정리했어요."
    write(path, page(path, f"{name} 일정 모음 ({len(fs)}개): 지역별 새해 일출 행사 | 가볼까", desc, body, has_blog=has_blog,
                     ld=[crumbs_ld(trail), item_list_ld(name, fs)], nav="/guide/",
                     image=hub_og("page/season-sunrise.jpg", name, "시즌 특집", len(fs), bp.THEME["light"][1])))
    return [(path, name, len(fs))]


def guide_hub(months, regions, themes, has_blog, seasons=()) -> str:
    def links(ps):
        return '<div class="links">' + "".join(f'<a href="{p}">{e(n)}<small>{c}</small></a>' for p, n, c in ps) + "</div>"
    trail = [("가볼까", "/"), ("축제 모아보기", "/guide/")]
    body = (f'<div class="pagehead">{crumbs_html(trail)}<h1>축제 모아보기</h1>'
            '<p class="lead">월별·지역별·테마별로 축제를 묶어 정리했어요. 매일 새벽 관광공사 자료로 다시 만들어요.</p>' + bp.SHARE_HTML + '</div>'
            + (f"<h2>특집</h2>{links(seasons)}" if seasons else "")
            + f"<h2>월별 총정리</h2>{links(months)}<h2>지역별</h2>{links(regions)}<h2>테마별</h2>{links(themes)}")
    path = "/guide/"
    write(path, page(path, "축제 모아보기: 월별·지역별·테마별 축제 일정 | 가볼까",
                     "전국 축제를 월별, 지역별, 테마별로 모아 정리한 페이지 목록이에요.", body, has_blog=has_blog,
                     ld=[crumbs_ld(trail)], nav="/guide/"))
    return path


# ── 블로그 ───────────────────────────────────────────────────────
def load_posts() -> list[dict]:
    posts = []
    for p in sorted((CONTENT / "blog").glob("*.md")) if (CONTENT / "blog").exists() else []:
        if p.name.startswith("_"):
            continue
        meta, body = front_matter(p.read_text(encoding="utf-8"))
        if meta.get("draft", "").lower() in ("true", "yes", "1") and not os.environ.get("PREVIEW_DRAFTS"):
            continue
        if not re.fullmatch(r"[a-z0-9-]+", p.stem):
            print(f"  블로그 글 파일 이름은 영문 소문자·숫자·- 만 써 주세요: {p.name} (건너뜀)")
            continue
        posts.append({"slug": p.stem, "title": meta.get("title", p.stem), "date": meta.get("date", ""),
                      "description": meta.get("description", ""), "cover": meta.get("cover", ""), "body": body,
                      "meta": meta})
    return sorted(posts, key=lambda x: x["date"], reverse=True)


def festival_reviews() -> dict[str, list[dict]]:
    """블로그 글에 [[축제:번호]] 로 넣은 축제 → 그 글 목록. 축제 상세 페이지의 '가볼까가 다녀왔어요' 박스에 쓴다.
    글 맨 위에 tip-<번호>: 한 줄 팁 을 적으면 그 축제 페이지에 팁도 함께 보여 준다."""
    out: dict[str, list[dict]] = {}
    for p in load_posts():
        for fid in dict.fromkeys(re.findall(r"^\[\[축제:(\d+)\]\]\s*$", p["body"], flags=re.M)):
            out.setdefault(fid, []).append({"title": p["title"], "path": f"/blog/{p['slug']}/",
                                            "tip": p["meta"].get(f"tip-{fid}", "")})
    return out


def blog_pages(posts: list[dict], fest_by_id: dict) -> list[tuple[str, str]]:
    out = []
    for p in posts:
        path = f"/blog/{p['slug']}/"
        trail = [("가볼까", "/"), ("블로그", "/blog/"), (p["title"], path)]
        ld = {"@context": "https://schema.org", "@type": "BlogPosting", "headline": p["title"],
              "datePublished": p["date"], "dateModified": p["date"], "description": p["description"],
              "mainEntityOfPage": f"{SITE}{path}", "author": {"@type": "Organization", "name": "가볼까", "url": f"{SITE}/about/"}}
        if p["cover"]:
            ld["image"] = [p["cover"] if p["cover"].startswith("http") else f"{SITE}{p['cover']}"]
        body = (f'<div class="pagehead">{crumbs_html(trail)}<h1>{e(p["title"])}</h1>'
                f'<p class="lead"><time datetime="{e(p["date"])}">{e(p["date"])}</time></p></div>'
                f'<article class="prose">{markdown(p["body"], fest_by_id)}</article>'
                '<div class="cta"><a href="/blog/">다른 글 보기 →</a></div>')
        write(path, page(path, f"{p['title']} | 가볼까", p["description"] or p["title"], body, has_blog=True,
                         ld=[crumbs_ld(trail), ld], og_type="article", image=p["cover"], nav="/blog/"))
        out.append((path, p["date"]))
    trail = [("가볼까", "/"), ("블로그", "/blog/")]
    lst = "".join(f'<a href="/blog/{p["slug"]}/"><time>{e(p["date"])}</time><br><b>{e(p["title"])}</b>'
                  f'<p>{e(p["description"])}</p></a>' for p in posts)
    body = (f'<div class="pagehead">{crumbs_html(trail)}<h1>블로그</h1>'
            '<p class="lead">축제 가는 법, 준비물, 다녀온 이야기를 직접 정리해요.</p></div>'
            f'<div class="posts">{lst}</div>')
    write("/blog/", page("/blog/", "가볼까 블로그: 축제 가이드와 후기", "축제 가는 법, 준비물, 다녀온 이야기를 정리한 글 모음.",
                         body, has_blog=True, ld=[crumbs_ld(trail)], nav="/blog/"))
    return out


# ── 소개·정책·문의 ───────────────────────────────────────────────
def static_pages(has_blog: bool, n_fest: int) -> list[str]:
    pages = {
        "/about/": ("가볼까 소개", "가볼까는 전국 지역 축제 일정을 날짜별로 모아 보여주는 축제 캘린더예요.", f"""
<p><strong>가볼까</strong>는 "이번 주말 어디 갈까?"라는 질문에 바로 답하려고 만든 전국 축제 캘린더예요.
여기저기 흩어진 지역 축제 일정을 한 달력에 모아, 날짜·지역·테마·무료 여부로 쉽게 골라 볼 수 있게 했어요.</p>
<h2>어떤 정보를 보여주나요</h2>
<ul>
<li>지금 진행 중이거나 앞으로 열릴 전국 축제·행사 일정 (현재 {n_fest}개)</li>
<li>축제별 기간, 운영 시간, 장소, 요금, 프로그램, 사진, 지도 링크</li>
<li><a href="/guide/">월별·지역별·테마별 모아보기</a>와 통계 요약</li>
{'<li><a href="/blog/">블로그</a>: 축제 가는 법, 준비물, 다녀온 이야기</li>' if has_blog else ''}
</ul>
<h2>정보는 어디서 오나요</h2>
<p>축제 기본 정보는 한국관광공사가 공개하는 관광정보 서비스(TourAPI)에서 매일 새벽 자동으로 받아와요.
테마 분류, 모아보기 페이지, 요약 통계는 가볼까가 직접 정리한 것이고, 사진은 공공누리 상업 이용 가능 유형(제1·3유형)만 사용해요.</p>
<p>일정과 요금은 주최 측 사정으로 바뀔 수 있어요. 방문 전에는 꼭 축제 공식 안내를 확인해 주세요.
잘못된 정보를 발견하면 <a href="/contact/">문의</a>로 알려주시면 고칠게요.</p>
<h2>어떻게 운영되나요</h2>
<p>가볼까는 무료로 이용할 수 있고, 광고와 제휴 링크 수익으로 운영해요.
축제 상세 페이지의 <strong>"근처 숙소 찾기"</strong> 버튼은 아고다(Agoda) 제휴 링크예요.
이 링크로 숙소를 예약하면 가볼까가 아고다로부터 예약 금액의 일부를 수수료로 받아요. 수수료는 아고다가 부담하고, 예약하는 분이 추가로 내는 비용은 없어요.
제휴 여부는 축제 정보와 추천 순서에 영향을 주지 않아요.</p>
"""),
        "/contact/": ("문의", "가볼까에 정보 수정 요청, 제휴, 기타 문의를 보내는 방법.", f"""
<p>정보 수정 요청, 축제 등록 제안, 제휴 문의는 아래 메일로 보내주세요. 보통 2~3일 안에 답장드려요.</p>
<div class="box"><b>이메일</b> · <a href="mailto:{EMAIL}">{EMAIL}</a></div>
<h2>이런 내용을 보내주시면 좋아요</h2>
<ul>
<li><strong>정보 수정:</strong> 축제 이름(또는 페이지 주소)과 바뀐 내용, 확인할 수 있는 공식 안내 링크</li>
<li><strong>축제 등록:</strong> 축제 이름, 기간, 장소, 공식 홈페이지. 한국관광공사에 등록된 축제는 자동으로 올라와요.</li>
<li><strong>제휴·광고:</strong> 회사명, 담당자, 제안 내용</li>
</ul>
"""),
        "/privacy/": ("개인정보처리방침", "가볼까의 개인정보 처리 목적, 항목, 보유 기간, 쿠키와 광고에 관한 안내.", f"""
<p>가볼까(이하 "사이트")는 「개인정보 보호법」에 따라 이용자의 개인정보를 보호하고 관련 고충을 원활하게 처리하기 위해 다음과 같이 개인정보처리방침을 둡니다.</p>
<h2>1. 수집하는 개인정보와 목적</h2>
<p>사이트는 회원 가입이나 로그인 없이 이용할 수 있으며, 이용자의 이름·연락처 등 개인정보를 직접 수집하지 않습니다.
이용자가 문의 메일을 보내는 경우에 한해 아래 정보를 받습니다.</p>
<table><tr><th>항목</th><th>목적</th><th>보유 기간</th></tr>
<tr><td>이메일 주소, 문의 내용</td><td>문의 확인 및 답변</td><td>답변 완료 후 1년, 이후 지체 없이 파기</td></tr></table>
<h2>2. 자동으로 생성되는 정보</h2>
<p>사이트 운영과 보안을 위해 접속 기록(IP 주소, 브라우저 종류, 방문 시각 등)이 호스팅 서비스(GitHub Pages)와 네트워크 서비스(Cloudflare)에 자동으로 기록될 수 있습니다.
방문 통계는 쿠키를 쓰지 않는 Cloudflare Web Analytics로 집계하며, 개인을 식별하는 데 쓰지 않습니다.</p>
<h2>3. 쿠키와 광고</h2>
<p>사이트는 Google 애드센스 등 제3자 광고를 게재할 수 있습니다. 이 경우 Google을 포함한 제3자 광고 사업자는 쿠키를 사용해
이용자의 이 사이트 및 다른 사이트 방문 기록을 바탕으로 맞춤 광고를 제공할 수 있습니다.</p>
<ul>
<li>Google의 광고 쿠키 사용 방식: <a href="https://policies.google.com/technologies/ads">Google 광고 정책</a></li>
<li>맞춤 광고는 <a href="https://adssettings.google.com">Google 광고 설정</a>에서 끌 수 있으며, <a href="https://www.aboutads.info/choices/">www.aboutads.info</a>에서 다른 광고 사업자의 맞춤 광고도 거부할 수 있습니다.</li>
<li>브라우저 설정에서 쿠키 저장을 거부하거나 삭제할 수 있습니다. 거부해도 사이트 이용에는 지장이 없습니다.</li>
</ul>
<h3>제휴 링크</h3>
<p>축제 상세 페이지의 "근처 숙소 찾기" 버튼은 제휴 마케팅 서비스 세시간전(3ha.in)을 거쳐 아고다(Agoda)로 연결되는 제휴 링크입니다.
이용자가 이 버튼을 누를 때에만 세시간전과 아고다가 예약 성과를 확인하기 위해 쿠키 등으로 클릭 정보(클릭 시각, 브라우저 정보 등)를 처리할 수 있으며,
그 처리는 각 회사의 개인정보처리방침을 따릅니다. 사이트는 이 과정에서 이용자의 개인정보를 받거나 저장하지 않으며, 예약 건수와 수수료 금액만 전달받습니다.
버튼을 누르지 않으면 이런 처리는 일어나지 않습니다.</p>
<p>사이트의 여러 페이지 아래쪽에는 쿠팡 파트너스 배너가 있습니다. 배너는 쿠팡(쿠팡 주식회사)이 제공하며,
쿠팡은 이용자에게 맞는 상품을 보여 주고 구매 성과를 확인하기 위해 쿠키 등으로 방문·클릭 정보를 처리할 수 있습니다.
그 처리는 쿠팡의 개인정보처리방침을 따르며, 사이트는 이 과정에서 이용자의 개인정보를 받거나 저장하지 않습니다.
배너를 통해 구매가 발생하면 사이트는 쿠팡으로부터 일정액의 수수료를 받습니다.</p>
<h2>4. 제3자 제공과 처리 위탁</h2>
<p>사이트는 이용자의 개인정보를 제3자에게 제공하지 않습니다. 사이트 운영을 위해 다음 서비스를 이용합니다.</p>
<table><tr><th>서비스</th><th>내용</th></tr>
<tr><td>GitHub Pages (GitHub, Inc.)</td><td>웹사이트 호스팅</td></tr>
<tr><td>Cloudflare, Inc.</td><td>도메인·네트워크, 방문 통계, 문의 메일 전달</td></tr>
<tr><td>쿠팡 주식회사</td><td>쿠팡 파트너스 상품 배너 게재</td></tr>
<tr><td>Google LLC</td><td>광고 게재(게재하는 경우), 검색 노출 관리</td></tr>
<tr><td>세시간전 (3ha.in)</td><td>숙소 제휴 링크 연결·성과 집계 (버튼을 누른 경우)</td></tr>
<tr><td>Agoda Company Pte. Ltd.</td><td>숙소 예약 (제휴 링크로 이동한 경우)</td></tr></table>
<h2>5. 이용자의 권리</h2>
<p>이용자는 언제든지 자신이 보낸 문의 정보의 열람·정정·삭제를 요청할 수 있으며, <a href="mailto:{EMAIL}">{EMAIL}</a>로 요청하시면 지체 없이 처리합니다.</p>
<h2>6. 개인정보 보호책임자</h2>
<p>가볼까 운영자 · <a href="mailto:{EMAIL}">{EMAIL}</a></p>
<p>개인정보 침해에 대한 신고나 상담은 개인정보침해신고센터(국번 없이 118, privacy.kisa.or.kr)에 문의할 수 있습니다.</p>
<h2>7. 시행일</h2>
<p>이 개인정보처리방침은 {POLICY_DATE}부터 적용됩니다. 내용이 바뀌면 이 페이지에 알립니다.</p>
"""),
        "/terms/": ("이용약관", "가볼까 이용약관: 정보의 출처와 정확성, 저작권, 책임의 한계.", f"""
<h2>1. 목적</h2>
<p>이 약관은 가볼까(이하 "사이트")가 제공하는 축제 정보 서비스의 이용 조건을 정합니다.</p>
<h2>2. 정보의 출처와 정확성</h2>
<p>축제 정보는 한국관광공사 관광정보 서비스(TourAPI)를 바탕으로 매일 자동 갱신합니다.
사이트는 정확한 정보를 제공하려고 노력하지만, 일정·요금·프로그램은 주최 측 사정으로 예고 없이 바뀔 수 있습니다.
방문 전에는 공식 안내를 확인해 주세요. 사이트 정보만 믿고 생긴 손해에 대해 사이트는 책임지지 않습니다.</p>
<h2>3. 저작권</h2>
<ul>
<li>축제 기본 정보와 사진의 저작권은 한국관광공사와 각 저작권자에게 있으며, 공공누리 이용 조건에 따라 출처를 밝혀 사용합니다.</li>
<li>사이트가 직접 작성한 글, 모아보기 구성, 통계 요약, 디자인의 저작권은 가볼까에 있습니다. 출처를 밝힌 인용은 자유롭게 할 수 있습니다.</li>
</ul>
<h2>4. 외부 링크와 광고</h2>
<p>사이트에는 축제 공식 홈페이지, 지도 서비스, 광고 등 외부 링크가 포함될 수 있습니다. 외부 사이트의 내용과 거래에 대해서는 해당 사이트의 정책을 따릅니다.
"근처 숙소 찾기" 버튼은 제휴 링크이며, 숙소 예약·결제·취소는 아고다(Agoda)의 약관에 따라 이용자와 아고다 사이에서 이루어집니다.</p>
<h2>5. 약관 변경</h2>
<p>약관이 바뀌면 이 페이지에 알립니다. 시행일: {POLICY_DATE}</p>
"""),
    }
    paths = []
    for path, (title, desc, html_body) in pages.items():
        trail = [("가볼까", "/"), (title, path)]
        body = f'<div class="pagehead">{crumbs_html(trail)}<h1>{title}</h1></div><div class="prose">{html_body}</div>'
        write(path, page(path, f"{title} | 가볼까", desc, body, has_blog=has_blog, ld=[crumbs_ld(trail)]))
        paths.append(path)
    return paths


# ── 첫 화면에 정적 링크 넣기 (검색엔진이 모아보기 페이지를 찾을 수 있게) ──
def update_index(weekend, months, regions, themes, has_blog: bool, posts: list[dict] = (), picks: str = "") -> None:
    p = ROOT / "index.html"
    text = p.read_text(encoding="utf-8")
    def links(ps):
        return "".join(f'<a href="{x[0]}">{e(x[1])}</a>' for x in ps)
    block = ('<!--guides-->\n  <section class="sec guides"><div class="sec-h"><h2>축제 모아보기</h2>'
             '<small><a href="/guide/">전체 보기 →</a></small></div>'
             f'<div class="glinks"><b>주말</b><a class="hot" href="{weekend[0]}">{e(weekend[1])} · {weekend[2]}곳</a></div>'
             f'<div class="glinks"><b>월별</b>{links(months)}</div>'
             f'<div class="glinks"><b>지역별</b>{links(regions)}</div>'
             f'<div class="glinks"><b>테마별</b>{links(themes)}</div></section>\n'
             f'  {footer_html(has_blog)}\n  <!--/guides-->')
    new = re.sub(r"<!--guides-->.*?<!--/guides-->", lambda _: block, text, flags=re.S)
    cards = "".join(
        f'<a class="bpost" href="/blog/{p["slug"]}/">'
        + (f'<img src="{e(p["cover"])}" alt="" loading="lazy">' if p["cover"] else "")
        + f'<div><b>{e(p["title"])}</b><small>{e(p["description"])}</small></div></a>' for p in posts[:3])
    bblock = ('<!--blogposts-->\n  <section class="sec"><div class="sec-h"><h2>가볼까가 직접 다녀왔어요</h2>'
              f'<small><a href="/blog/">블로그 전체 보기 →</a></small></div><div class="bposts">{cards}</div></section>\n  <!--/blogposts-->'
              if posts else "<!--blogposts-->\n  <!--/blogposts-->")
    new = re.sub(r"<!--blogposts-->.*?<!--/blogposts-->", lambda _: bblock, new, flags=re.S)
    # 쿠팡 배너: 페이지가 길어 맨 아래 대신 중간 두 곳(달력 아래, 주말 카드 아래)에 둔다
    for k in ("cp1", "cp2"):
        new = re.sub(rf"<!--{k}-->.*?<!--/{k}-->", lambda _: f"<!--{k}-->{bp.COUPANG_HTML}<!--/{k}-->", new, flags=re.S)
    new = re.sub(r"<!--picks-->.*?<!--/picks-->", lambda _: f"<!--picks-->{picks}<!--/picks-->", new, flags=re.S)
    if new != text:
        p.write_text(new, encoding="utf-8")


# ── 첫 화면 '이번 주말 추천' 사진 카드 (공공누리 1·3유형 사진만, 포스터 제외, 자르지 않고 원본 비율 그대로) ──
PICKS_MAX = 10
THEME_EMOJI = {"xmas": "🎄", "light": "✨", "winter": "❄️", "food": "🍢", "perform": "🎭",
               "exhibit": "🖼️", "tradition": "🏮", "nature": "🌸", "sport": "🏃", "etc": "🎪"}
THUMBS_PATH = ROOT / "data" / "thumbs.json"


def write_thumbs(items: list[dict]) -> int:
    """첫 화면 목록 썸네일용 {축제 id: 사진 주소}. 추천 카드와 같은 기준(공공누리 1·3유형, 포스터 제외)."""
    out = {}
    for f in items:
        url, _, _ = pick_photo(f)
        if url:
            out[f["id"]] = url
    text = json.dumps(out, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    if not THUMBS_PATH.exists() or THUMBS_PATH.read_text(encoding="utf-8") != text:
        THUMBS_PATH.write_text(text, encoding="utf-8")
    return len(out)


POSTER_WORDS = bp.POSTER_WORDS


def photo_item(f: dict) -> dict:
    """상세 사진 목록에서 쓸 수 있는 첫 사진(공공누리 1·3유형, 포스터류 제외). 없으면 빈 dict."""
    p = bp.DETAIL_DIR / f"{f['id']}.json"
    if not p.exists():
        return {}
    d = json.loads(p.read_text(encoding="utf-8"))
    # 대표 이미지(firstimage)는 포스터인 경우가 많아 쓰지 않고, 상세 사진 목록에서만 고른다
    for im in d.get("images", []):
        n = im.get("imgname") or ""
        if im.get("cpyrhtDivCd") in bp.COMMERCIAL_OK and im.get("originimgurl") and not any(w in n for w in POSTER_WORDS):
            return im
    return {}


def pick_photo(f: dict) -> tuple[str, str, str]:
    """(사진 주소, 사진 제목, 공공누리 유형) — 쓸 수 있는 사진이 없으면 빈 값."""
    im = photo_item(f)
    if not im:
        return "", "", ""
    title = re.sub(r"\.(jpe?g|png)$", "", im.get("imgname") or f["name"], flags=re.I)
    return im["originimgurl"].replace("http://", "https://"), title, im["cpyrhtDivCd"]


def weekend_picks(items: list[dict], today: str) -> str:
    sat, sun = weekend_of(today)
    s, u = sat.isoformat(), sun.isoformat()
    fs = [f for f in items if f["start"] <= u and f["end"] >= s and not f.get("long")]
    # 이번 주말이 마지막인 곳 → 무료 → 곧 끝나는 순
    fs.sort(key=lambda f: (f["end"] > u, f.get("free") is not True, f["end"]))
    cards, kinds = [], set()
    for f in fs:
        url, ptitle, kind = pick_photo(f)
        if not url:
            continue
        kinds.add("1" if kind == "Type1" else "3")
        th_name, g1, g2 = bp.THEME.get(f["theme"], bp.THEME["etc"])
        if f["end"] <= u:
            badge = '<span class="pk-b end">이번 주말 마지막</span>'
        elif f["start"] >= s:
            badge = '<span class="pk-b new">이번 주말 시작</span>'
        else:
            badge = '<span class="pk-b on">진행 중</span>'
        free = '<span class="pk-b free">무료</span>' if f.get("free") is True else ""
        period = md(f["start"]) if f["start"] == f["end"] else f"{md(f['start'])} ~ {md(f['end'])}"
        place = " ".join((f.get("place") or "").split()[:2]) or f["region"]
        cards.append(
            f'<a class="pk" href="/festival/{e(f["id"])}/">'
            f'<div class="pk-ph" style="background:linear-gradient(135deg,{g1},{g2})">'
            f'<img src="{e(url)}" alt="{e(ptitle)}" loading="lazy" decoding="async"></div>'
            f'<small class="pk-cr">사진: 한국관광공사 「{e(ptitle)}」</small>'
            f'<div class="pk-tags"><span class="pk-b th" style="background:{g1}">{THEME_EMOJI.get(f["theme"], "🎪")} {e(th_name)}</span>{badge}{free}</div>'
            f'<b>{e(f["name"])}</b><small>{e(place)} · {period}</small></a>')
        if len(cards) >= PICKS_MAX:
            break
    if len(cards) < 3:
        return ""
    kogl = "·".join(sorted(kinds))
    span = f"{sat.month}.{sat.day}~{sun.month}.{sun.day}" if sat.month != sun.month else f"{sat.month}.{sat.day}~{sun.day}"
    return ('<section class="picks"><div class="sec-h"><h2>📸 이번 주말 추천</h2>'
            f'<small>{span} · <a href="/weekend/">전체 보기 →</a></small></div>'
            f'<div class="pk-row">{"".join(cards)}</div>'
            f'<p class="pk-src">사진 출처: 한국관광공사 (공공누리 제{kogl}유형) · 원본 그대로 실었어요</p></section>')


# ── 서울 주말 행사 (서울 열린데이터광장 문화행사 + 관광공사 서울 축제) ──────────
SEOUL_PATH = ROOT / "data" / "seoul_events.json"
JUMP_LINKS: dict[str, str] = {}   # 다른 페이지에 넣을 '서울만 보기' 같은 바로가기 (경로 → html)
KID_WORDS = ("어린이", "유아", "초등", "가족", "아동")


def seoul_title(t: str) -> str:
    """앞쪽의 [기관명] 꼬리표를 떼어 읽기 쉽게 한다. 제목 안쪽의 [부제]는 둔다."""
    t2 = re.sub(r"^(\s*\[[^\]]*\]\s*)+", "", t).strip()
    t2 = re.sub(r"^20\d\d년?\s+", "", t2)   # 앞머리 연도("2026 ")도 뗀다
    return t2 or t


def norm_title(t: str) -> str:
    t = re.sub(r"\[[^\]]*\]|〈[^〉]*〉|<[^>]*>|\([^)]*\)", " ", t)
    return re.sub(r"[\s\d·:\-_.,'\"“”‘’!?]+|축제|행사|겨울", "", t)


def seoul_card(x: dict, s: str, u: str) -> str:
    period = md(x["start"]) if x["start"] == x["end"] else f"{md(x['start'])} ~ {md(x['end'])}"
    only = s <= x["start"] and x["end"] <= u
    tags = (('<i class="tag on">이번 주말만</i>' if only else "") + ('<i class="tag free">무료</i>' if x["free"] else "")
            + ('<i class="tag kid">아이랑</i>' if is_kid(x) else ""))
    place = f'{x["gu"]} · {x["place"]}' if x["gu"] and x["gu"] not in x["place"] else (x["place"] or x["gu"])
    st = bp.near_station(x.get("lat"), x.get("lng"))
    return (f'<a class="fcard scard" data-gu="{e(x["gu"])}" href="{e(x["link"] or x["orgLink"])}" target="_blank" rel="noopener"><span class="tx">'
            f'<b>{e(seoul_title(x["title"]))}</b><span>{period}</span><span>{tags}{e(place)}</span>'
            + (f'<span class="st">🚇 {e(st)}</span>' if st else "") + '</span></a>')


RESERVE_PATH = ROOT / "data" / "seoul_reserve.json"
RESERVE_MAX = 20


def dt_label(v: str) -> str:
    """"2026-12-27 17:00" → "12.27(일) 17시" (자정·0시는 시각 생략)."""
    d = md(v[:10])
    hm = v[11:16]
    if not hm or hm in ("00:00", "00:01", "00:02", "23:59"):
        return d
    h, m = hm.split(":")
    return f"{d} {int(h)}시" + (f" {int(m)}분" if m != "00" else "")


def reserve_card(x: dict, now: str) -> str:
    soon = x["rcptStart"] > now
    if soon:
        tag = f'<i class="tag kid">접수 {dt_label(x["rcptStart"])}부터</i>'
    else:
        tag = '<i class="tag on">접수 중</i>'
    tag += '<i class="tag free">무료</i>' if x["free"] else ""
    period = ""
    if x.get("start") and x.get("end"):
        if x["start"] == x["end"]:
            period = md(x["start"])
        elif x["start"] < now[:10]:   # 이미 운영 중이면 끝나는 날만 (해가 바뀐 날짜가 헷갈리지 않게)
            period = f"~ {md(x['end'])}"
        else:
            period = f"{md(x['start'])} ~ {md(x['end'])}"
    st = bp.near_station(x.get("lat"), x.get("lng"))
    place = f'{x["gu"]} · {x["place"]}' if x["gu"] else x["place"]
    return (f'<a class="fcard scard" data-gu="{e(x["gu"])}" href="{e(x["link"])}" target="_blank" rel="noopener"><span class="tx">'
            f'<b>{e(x["title"])}</b>'
            + (f'<span>운영 {period}</span>' if period else "")
            + f'<span>{tag}접수 마감 {dt_label(x["rcptEnd"])}</span>'
            f'<span>{e(x["target"][:40])}</span><span>{e(place)}</span>'
            + (f'<span class="st">🚇 {e(st)}</span>' if st else "") + "</span></a>")


def reserve_section() -> str:
    if not RESERVE_PATH.exists():
        return ""
    now = datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M")   # 한국 시간
    # 페이지는 새벽에 한 번 만들어지므로, 오늘 낮에 접수가 끝나는 건 빼고 내일 이후 마감만 보여준다
    xs = [x for x in json.loads(RESERVE_PATH.read_text(encoding="utf-8")).get("items", []) if x["rcptEnd"][:10] > now[:10]]
    if not xs:
        return ""
    open_ = sorted([x for x in xs if x["rcptStart"] <= now], key=lambda x: x["rcptEnd"])
    soon = sorted([x for x in xs if x["rcptStart"] > now], key=lambda x: x["rcptStart"])
    allx = open_ + soon
    pick = allx[:RESERVE_MAX]
    more = len(xs) - len(pick)
    return (f'<h2>지금 예약 받는 아이랑 체험·교육 <small>({len(xs)})</small></h2>'
            '<p class="summary" style="margin-top:0">서울시 공공서비스예약에 올라온 어린이·가족 대상 프로그램이에요. 접수가 빨리 끝나는 순서예요.</p>'
            '<div class="flist" data-cap="' + str(RESERVE_MAX) + '">' + "".join(reserve_card(x, now) for x in allx) + "</div>"
            + (f'<p class="summary rmore">이 밖에 {more}개가 더 있어요. <a href="https://yeyak.seoul.go.kr/" target="_blank" rel="noopener">서울시 공공서비스예약</a>에서 볼 수 있어요.</p>' if more > 0 else ""))


def is_kid(x: dict) -> bool:
    return "어린이" in x["theme"] or (x["cat"] == "교육/체험" and any(w in x["target"] for w in KID_WORDS))


GU_FILTER_JS = """<script>
(function(){
  var chips=document.getElementById("guchips"), q=document.getElementById("gq"), info=document.getElementById("guinfo");
  if(!chips)return;
  var cards=[].slice.call(document.querySelectorAll(".sg .fcard")), secs=[].slice.call(document.querySelectorAll(".sg"));
  cards.forEach(function(c){c._t=(c.textContent+" "+(c.dataset.gu||"")).toLowerCase()});
  var gu="";
  function apply(){
    var t=q.value.trim().toLowerCase(), words=t?t.split(/\\s+/):[], filt=!!(gu||words.length), n=0;
    secs.forEach(function(sg){
      var list=sg.querySelectorAll(".flist"), shown=0;
      [].forEach.call(list,function(fl){
        var cap=+(fl.dataset.cap||0), k=0;
        [].forEach.call(fl.children,function(c){
          var ok=(!gu||c.dataset.gu===gu)&&words.every(function(w){return c._t.indexOf(w)>=0});
          if(ok)k++;
          c.hidden=!ok||(!filt&&cap&&k>cap);
        });
        shown+=k;
      });
      var sm=sg.querySelector("h2 small"); if(sm)sm.textContent="("+shown+")";
      var rm=sg.querySelector(".rmore"); if(rm)rm.hidden=filt;
      sg.hidden=shown===0; n+=shown;
    });
    info.hidden=!filt;
    info.textContent=filt?((gu?gu+" ":"")+(words.length?"‘"+q.value.trim()+"’ ":"")+"행사 "+n+"곳"+(n?"":" · 다른 구나 검색어로 찾아보세요")):"";
    try{if(gu||location.hash)history.replaceState(null,"",gu?"#gu="+encodeURIComponent(gu):location.pathname+location.search)}catch(e){}
  }
  chips.addEventListener("click",function(e){
    var b=e.target.closest("button"); if(!b)return;
    gu=b.dataset.gu; [].forEach.call(chips.children,function(x){x.classList.toggle("on",x===b)}); apply();
  });
  q.addEventListener("input",apply);
  var m=location.hash.match(/^#gu=(.+)/);
  if(m){var g=decodeURIComponent(m[1]);[].forEach.call(chips.children,function(x){if(x.dataset.gu===g){gu=g;x.classList.add("on");chips.scrollLeft=x.offsetLeft-chips.offsetLeft-8}else x.classList.remove("on")})}
  apply();
})();
</script>"""


def seoul_weekend_page(items: list[dict], today: str, has_blog: bool) -> tuple[str, str, int] | None:
    if not SEOUL_PATH.exists():
        return None
    data = json.loads(SEOUL_PATH.read_text(encoding="utf-8"))
    sat, sun = weekend_of(today)
    s, u = sat.isoformat(), sun.isoformat()
    span = f"{sat.month}월 {sat.day}일~{sun.day}일" if sat.month == sun.month else f"{sat.month}월 {sat.day}일~{sun.month}월 {sun.day}일"
    fests = sorted([f for f in items if f["region"] == "서울" and f["start"] <= u and f["end"] >= s and not f.get("long")],
                   key=lambda f: f["start"])
    known = [norm_title(f["name"]) for f in fests]
    def dup(x):
        n = norm_title(x["title"])
        return bool(n) and any(k and (k in n or n in k) for k in known)
    evs = [x for x in data.get("items", []) if x["start"] <= u and x["end"] >= s and not x["long"] and not dup(x)]
    long_n = sum(1 for x in data.get("items", []) if x["start"] <= u and x["end"] >= s and x["long"])
    used: set[int] = set()
    def take(pred):
        out = [x for x in evs if id(x) not in used and pred(x)]
        used.update(id(x) for x in out)
        return out
    s_fest = take(lambda x: x["cat"].startswith("축제"))
    only = take(lambda x: s <= x["start"] and x["end"] <= u)
    kids = take(is_kid)
    free_exp = take(lambda x: x["cat"] == "교육/체험" and x["free"])
    free_exh = sorted(take(lambda x: x["cat"] == "전시/미술" and x["free"]), key=lambda x: x["gu"])
    rest = sorted(take(lambda x: True), key=lambda x: x["gu"])
    total = len(fests) + len(evs)
    if total < MIN_LIST:
        return None
    n_free = sum(1 for f in fests if f.get("free") is True) + sum(1 for x in evs if x["free"])
    n_kid, n_only = len(kids), len(only)   # 아래 목록 개수와 맞춘다
    def slist(xs):
        return '<div class="flist">' + "".join(seoul_card(x, s, u) for x in xs) + "</div>"
    def gu_of(f):
        m = re.search(r"(\S+구)(?:\s|$)", f.get("place") or "")
        return m.group(1) if m else ""
    def flist_gu(fs):
        h = fest_list(fs, today)
        for f in fs:
            h = h.replace(f'href="/festival/{e(f["id"])}/"', f'data-gu="{e(gu_of(f))}" href="/festival/{e(f["id"])}/"', 1)
        return h
    def sec(h):
        return f'<section class="sg">{h}</section>' if h else ""
    path = "/weekend/seoul/"
    trail = [("가볼까", "/"), ("이번 주말 축제", "/weekend/"), ("서울", path)]
    summary = (f"이번 주말 {span}(토·일)에 서울에서 열리는 축제와 행사, 전시, 체험을 모았어요. 모두 {total}곳이고 "
               f"무료가 {n_free}곳, 아이와 함께 가기 좋은 곳이 {n_kid}곳, 이번 주말에만 열리는 행사가 {n_only}곳이에요.")
    body = (f'<div class="pagehead">{crumbs_html(trail)}<h1>이번 주말 서울 행사 · {span}</h1><p class="lead">{e(summary)}</p>{bp.SHARE_HTML}'
            + stats_html([("전체", total), ("무료", n_free), ("아이랑", n_kid), ("이번 주말만", n_only)]) + "</div>")
    body += ('<div class="gubar" id="gubar"><div class="gusearch"><input id="gq" type="search" placeholder="행사 이름·장소 검색 (예: 마포, 전시, 키즈)" aria-label="행사 검색"></div>'
             '<div class="guchips" id="guchips"><!--GUCHIPS--></div><p class="guinfo" id="guinfo" hidden></p></div>')
    if fests or s_fest:
        body += sec(f"<h2>서울 축제 <small>({len(fests) + len(s_fest)})</small></h2>"
                    + (flist_gu(fests) if fests else "") + (slist(s_fest) if s_fest else ""))
    if only:
        body += sec(f"<h2>이번 주말에만 열려요 <small>({len(only)})</small></h2>" + slist(only))
    if kids:
        body += sec(f"<h2>아이랑 가볼 만한 곳 <small>({len(kids)})</small></h2>" + slist(kids))
    body += sec(reserve_section())
    if free_exp:
        body += sec(f"<h2>무료 체험 <small>({len(free_exp)})</small></h2>" + slist(free_exp))
    if free_exh:
        body += sec(f"<h2>무료 전시 <small>({len(free_exh)})</small></h2>" + slist(free_exh))
    if rest:
        body += sec(f"<h2>그 밖의 전시·체험 <small>({len(rest)})</small></h2>" + slist(rest))
    # 구 버튼: 아래 목록(예약 포함)에 실제로 있는 카드 수로 센다
    gus: dict[str, int] = {}
    for g in re.findall(r'<a class="fcard[^"]*" data-gu="([^"]+)"', body):
        gus[g] = gus.get(g, 0) + 1
    chips = ('<button type="button" class="on" data-gu="">전체</button>'
             + "".join(f'<button type="button" data-gu="{g}">{g} {n}</button>' for g, n in sorted(gus.items(), key=lambda t: (-t[1], t[0]))))
    body = body.replace("<!--GUCHIPS-->", chips, 1) + GU_FILTER_JS
    body += ('<p class="summary">↗ 표시는 서울시 문화행사 안내 페이지로 연결돼요. '
             + (f"석 달 넘게 이어지는 상설 전시 {long_n}곳은 뺐어요. " if long_n else "")
             + "일정과 요금은 바뀔 수 있으니 방문 전에 공식 안내를 확인하세요.<br>"
             "행사 정보 출처: 서울 열린데이터광장 「서울시 문화행사 정보」·「서울시 공공서비스예약 정보」·「서울시 역사마스터 정보」 · 한국관광공사 TourAPI</p>"
             '<div class="cta"><a href="/weekend/">전국 주말 축제 보기 →</a></div>')
    img = OG.make("page/weekend-seoul.jpg", "이번 주말 서울 행사", span + "(토·일)",
                  [f"서울 {total}곳 · 무료 {n_free}곳 · 아이랑 {n_kid}곳"], "#ff6b4a") if OG else ""
    desc = f"이번 주말 {span} 서울 축제·행사·전시·체험 {total}곳. 무료 {n_free}곳, 아이랑 {n_kid}곳, 이번 주말에만 {n_only}곳을 한눈에."
    ld_items = {"@context": "https://schema.org", "@type": "ItemList", "name": "이번 주말 서울 행사",
                "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": seoul_title(x["title"]), "url": x["link"]}
                                    for i, x in enumerate(evs[:30]) if x["link"]]}
    write(path, page(path, f"이번 주말 서울 행사 {span} {total}곳: 무료·아이랑·전시 | 가볼까", desc, body, has_blog=has_blog,
                     ld=[crumbs_ld(trail), ld_items], nav="/weekend/", image=img))
    jump = (f'<a class="jump" href="{path}"><span>서울만 따로 보기: 이번 주말 서울 행사 {total}곳'
            f'<small>관광공사에 없는 전시·체험·아이랑 행사까지</small></span><i>→</i></a>')
    JUMP_LINKS["/weekend/"] = jump
    JUMP_LINKS["/region/seoul/"] = jump
    return path, f"이번 주말 서울 ({span})", total


def weekend_of(today: str) -> tuple[date, date]:
    """오늘이 토·일이면 이번 주말, 아니면 다가오는 주말."""
    t = date.fromisoformat(today)
    sat = t - timedelta(days=1) if t.weekday() == 6 else t + timedelta(days=(5 - t.weekday()) % 7)
    return sat, sat + timedelta(days=1)


def weekend_page(items: list[dict], today: str, has_blog: bool) -> tuple[str, str, int]:
    sat, sun = weekend_of(today)
    s, u = sat.isoformat(), sun.isoformat()
    fs = [f for f in items if f["start"] <= u and f["end"] >= s and not f.get("long")]
    long_n = sum(1 for f in items if f["start"] <= u and f["end"] >= s and f.get("long"))
    new = sorted([f for f in fs if s <= f["start"] <= u], key=lambda f: f["start"])
    ending = sorted([f for f in fs if s <= f["end"] <= u and f not in new], key=lambda f: f["end"])
    free = [f for f in fs if f.get("free") is True]
    span = f"{sat.month}월 {sat.day}일~{sun.day}일" if sat.month == sun.month else f"{sat.month}월 {sat.day}일~{sun.month}월 {sun.day}일"
    label = f"{span}(토·일)"
    summary = (f"이번 주말인 {label}에 전국에서 열리는 축제는 {len(fs)}곳이에요. "
               f"이번 주말에 새로 시작하는 축제가 {len(new)}곳, 이번 주말이 마지막인 축제가 {len(ending)}곳이고, "
               f"무료로 즐길 수 있는 곳은 {len(free)}곳이에요."
               + (f" 축제가 많은 지역은 {top_counts([f['region'] for f in fs])} 순이에요." if fs else ""))
    path = "/weekend/"
    trail = [("가볼까", "/"), ("이번 주말 축제", path)]
    body = (f'<div class="pagehead">{crumbs_html(trail)}<h1>이번 주말 축제 · {span}</h1><p class="lead">{e(summary)}</p>{bp.SHARE_HTML}'
            + stats_html([("이번 주말", len(fs)), ("새로 시작", len(new)), ("마지막 주말", len(ending)), ("무료", len(free))])
            + "</div>" + JUMP_LINKS.get(path, "") + "<!--wx-->")
    if new:
        body += f"<h2>이번 주말 새로 시작 <small>({len(new)})</small></h2>" + fest_list(new, today)
    if ending:
        body += f"<h2>이번 주말이 마지막 <small>({len(ending)})</small></h2>" + fest_list(ending, today)
    if free:
        body += f"<h2>무료 축제 <small>({len(free)})</small></h2>" + fest_list(sorted(free, key=lambda f: f["region"]), today)
    by_region: dict[str, list] = {}
    for f in sorted(fs, key=lambda f: f["start"]):
        by_region.setdefault(f["region"], []).append(f)
    wx = bp.load_weather(today)
    if wx and by_region:
        cells = ""
        for region in sorted(by_region, key=lambda r: -len(by_region[r])):
            rows = "".join(f'<span title="{e(w[region]["sky"])}"><em>{bp.wx_day(d)[0]}</em>{w[region]["icon"]} {w[region]["min"]}~{w[region]["max"]}°'
                           + (f' <i>☂{w[region]["pop"]}%</i>' if w[region].get("pop") else "") + "</span>"
                           for d, w in wx.items() if region in w)
            if rows:
                cells += f"<div><b>{e(region)} <small>축제 {len(by_region[region])}곳</small></b>{rows}</div>"
        if cells:
            body = body.replace("<!--wx-->", '<h2>지역별 주말 날씨</h2><div class="wxgrid">' + cells + '</div>'
                                '<p class="wxnote">기상청 예보(매일 새벽 갱신) · 지역 대표 지점 기준 · ☂ 강수확률</p>')
    body += "<h2>지역별 전체</h2>"
    for region in sorted(by_region, key=lambda r: -len(by_region[r])):
        body += f"<h3>{e(region)} <small>({len(by_region[region])})</small></h3>" + fest_list(by_region[region], today)
    if long_n:
        body += f'<p class="summary">두 달 넘게 이어지는 상설 공연·전시 {long_n}곳은 빼고 셌어요. <a href="/">달력</a>에서 "장기 행사 포함"을 켜면 함께 볼 수 있어요.</p>'
    body += '<div class="cta"><a href="/">다른 날짜 축제 보기 →</a></div>'
    img = ""
    if OG:
        img = OG.make("page/weekend.jpg", "이번 주말 축제", span + "(토·일)",
                      [f"전국 {len(fs)}곳 · 새로 시작 {len(new)}곳 · 무료 {len(free)}곳"], "#ff6b4a")
    desc = f"이번 주말 {label} 전국 축제 {len(fs)}곳. 새로 시작 {len(new)}곳, 마지막 주말 {len(ending)}곳, 무료 {len(free)}곳을 한눈에."
    write(path, page(path, f"이번 주말 축제 {span} 전국 {len(fs)}곳 | 가볼까", desc, body, has_blog=has_blog,
                     ld=[crumbs_ld(trail), item_list_ld("이번 주말 축제", fs)], nav="/weekend/", image=img))
    return path, f"이번 주말 ({span})", len(fs)


def hub_og(rel: str, title: str, chip: str, n: int, glow: str) -> str:
    return OG.make(rel, title, chip, [f"축제 {n}곳 일정 한눈에 보기"], glow) if OG else ""


def build(items: list[dict], today: str, og=None) -> list[tuple[str, str, str]]:
    """사이트 페이지를 만들고 sitemap 용 (주소, lastmod, changefreq) 목록을 돌려준다."""
    global OG, DEFAULT_OG
    OG = og
    for d in OWNED_DIRS:
        shutil.rmtree(ROOT / d, ignore_errors=True)
    fest_by_id = {f["id"]: f for f in items}
    posts = load_posts()
    has_blog = bool(posts)
    n_active = len(active(items, today))
    if OG:
        DEFAULT_OG = OG.make("page/site.jpg", "전국 축제 캘린더", "이번 주말 어디 갈까?",
                             [f"축제 {n_active}곳 일정을 날짜·지역·테마별로"], "#ff6b4a")
    JUMP_LINKS.clear()
    seoul = seoul_weekend_page(items, today, has_blog)
    weekend = weekend_page(items, today, has_blog)
    months = month_pages(items, today, has_blog, fest_by_id)
    regions = region_pages(items, today, has_blog, fest_by_id)
    themes = theme_pages(items, today, has_blog, fest_by_id)
    seasons = ([seoul] if seoul else []) + season_pages(items, today, has_blog)
    urls = [(weekend[0], today, "daily"), (guide_hub(months, regions, themes, has_blog, seasons), today, "daily")]
    urls += [(p, today, "daily") for p, _, _ in seasons + months + regions + themes]
    if has_blog:
        urls += [("/blog/", posts[0]["date"] or today, "weekly")]
        urls += [(p, d or today, "monthly") for p, d in blog_pages(posts, fest_by_id)]
    urls += [(p, POLICY_DATE, "yearly") for p in static_pages(has_blog, len(active(items, today)))]
    write_thumbs(items)
    update_index(weekend, months, regions, themes, has_blog, posts, weekend_picks(items, today))
    if OG:
        OG.finish(prune_prefix="page/")
    print(f"  사이트 페이지: 월별 {len(months)} · 지역 {len(regions)} · 테마 {len(themes)} · 블로그 글 {len(posts)} · 안내 4")
    return urls
