"""축제마다 검색엔진이 읽을 수 있는 HTML 페이지(festival/<id>/index.html)를 만든다.

data/festivals.json 의 목록 + TourAPI 상세(detailCommon2, detailIntro2, detailImage2)를 합쳐서
제목·기간·장소·요금·소개·프로그램·사진을 HTML 에 직접 넣고, 구글 행사 정보(JSON-LD Event)도 붙인다.

사용법
  TOUR_API_KEY=키 python scripts/build_pages.py --only 507599   # 한 축제만 (예시)
  TOUR_API_KEY=키 python scripts/build_pages.py                 # 전체

상세 응답은 data/details/<id>.json 에 저장해 두고, 관광공사 목록의 수정 시각(modifiedtime)이
바뀐 축제나 새 축제만 상세 API 를 다시 부른다. 평소에는 하루 호출이 몇 번 안 된다.
축제 목록에서 빠진(끝난 지 오래된) 축제의 페이지는 지운다. sitemap.xml 도 여기서 만든다.
"""
from __future__ import annotations

import argparse
import html
import json
import math
import os
import re
import shutil
import sys
from datetime import date, datetime, timedelta
from urllib.parse import urlencode
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_festivals as api  # noqa: E402

ROOT = api.ROOT
SITE = "https://gabolkka.com"
DETAIL_DIR = ROOT / "data" / "details"
# 끝나서 목록(festivals.json)에서 빠진 축제도 페이지를 이만큼 남겨 둔다.
# 내년 같은 축제를 찾는 검색으로 들어온 사람에게 '끝났어요 + 지금 갈 만한 축제'를 보여주기 위해서. API 호출은 없다.
ARCHIVE_PATH = ROOT / "data" / "archive.json"
ARCHIVE_DAYS = 400
WEATHER_PATH = ROOT / "data" / "weather.json"  # scripts/fetch_weather.py 가 매일 새벽 저장


_STATIONS: list[dict] | None = None
# 역사마스터의 철도 구간 이름 → 사람들이 부르는 노선 이름
LINE_ALIAS = {"경부선": "1호선", "경인선": "1호선", "경원선": "1호선", "장항선": "1호선",
              "경의선": "경의중앙선", "중앙선": "경의중앙선", "안산선": "4호선", "과천선": "4호선", "진접선": "4호선",
              "일산선": "3호선", "분당선": "수인분당선", "수인선": "수인분당선", "9호선(연장)": "9호선", "7호선(인천)": "7호선",
              "신분당선(연장)": "신분당선", "신분당선(연장2)": "신분당선", "공항철도1호선": "공항철도", "수도권 광역급행철도": "GTX-A",
              "별내선": "8호선", "에버라인선": "용인경전철", "의정부선": "의정부경전철"}
STATION_MAX_M = 750    # 직선 거리(약 걸어서 15분) 이보다 멀면 '가까운 역'을 쓰지 않는다


def near_station(lat, lng) -> str:
    """가장 가까운 지하철역을 "시청역(1·2호선) 도보 약 6분" 꼴로. 없거나 멀면 빈 문자열."""
    global _STATIONS
    if _STATIONS is None:
        p = ROOT / "data" / "subway_stations.json"
        _STATIONS = json.loads(p.read_text(encoding="utf-8")).get("items", []) if p.exists() else []
    try:
        lat, lng = float(lat), float(lng)
    except (TypeError, ValueError):
        return ""
    if not _STATIONS or not (33 < lat < 39 and 124 < lng < 132):
        return ""
    k = math.cos(math.radians(lat))
    def dist(st):  # 짧은 거리라 평면 근사로 충분 (m)
        return math.hypot((st["lat"] - lat) * 111_000, (st["lng"] - lng) * 111_000 * k)
    st = min(_STATIONS, key=dist)
    d = dist(st)
    if d > STATION_MAX_M:
        return ""
    mins = max(1, round(d * 1.3 / 67))   # 길이 직선보다 30% 돌아간다고 보고 분당 67m
    base = re.sub(r"\s*\(.*?\)\s*", "", st["name"]).strip() or st["name"]   # "광화문(세종문화회관)" → "광화문"
    name = base if base.endswith("역") else base + "역"
    ls = []
    for l in st["lines"]:
        l = LINE_ALIAS.get(l, l)
        if l not in ls:
            ls.append(l)
    ls = sorted(ls, key=lambda l: (not re.fullmatch(r"\d+호선", l), l))[:3]
    nums = [l[:-2] for l in ls if re.fullmatch(r"\d+호선", l)]   # "5호선","6호선" → "5·6호선"
    rest = [l for l in ls if not re.fullmatch(r"\d+호선", l)]
    lines = "·".join(([("·".join(nums) + "호선")] if nums else []) + rest)
    return f"{name}({lines}) 도보 약 {mins}분" if lines else f"{name} 도보 약 {mins}분"


def load_weather(today: str) -> dict[str, dict[str, dict]]:
    """이번 주말(오늘 이후) 날짜만 {날짜: {지역: 예보}} 로. 파일이 없거나 지난 주말 것이면 빈 dict."""
    try:
        days = json.loads(WEATHER_PATH.read_text(encoding="utf-8")).get("days", {})
    except (OSError, ValueError):
        return {}
    t = date.fromisoformat(today)
    sat = t - timedelta(days=1) if t.weekday() == 6 else t + timedelta(days=(5 - t.weekday()) % 7)
    want = {sat.isoformat(), (sat + timedelta(days=1)).isoformat()}
    return {k: v for k, v in sorted(days.items()) if k in want and k >= today and v}


def wx_text(w: dict) -> str:
    pop = f" · ☂{w['pop']}%" if w.get("pop") else ""
    return f"{w['icon']} {w['sky']} {w['min']}~{w['max']}°{pop}"


def wx_day(d: str) -> str:
    x = date.fromisoformat(d)
    return f"{'월화수목금토일'[x.weekday()]} {x.month}.{x.day}"


WX: dict[str, dict[str, dict]] = {}  # main() 에서 채움

# 준비물 박스: 사용자가 쿠팡 파트너스에서 직접 발급한 상품 링크(이미지+텍스트 위젯). 겨울(11~2월) 야외 축제 상세에만 보여준다.
GEAR = {
    "hotpack": ("🔥 핫팩", "https://coupa.ng/cr5eq7"),
    "gloves": ("🧤 터치 장갑", "https://coupa.ng/cr5eCG"),
    "battery": ("🔋 보조배터리", "https://coupa.ng/cr5eL4"),
    "blanket": ("🧣 담요", "https://coupa.ng/cr5i8E"),
    "bottle": ("☕ 보온병", "https://coupa.ng/cr5jc9"),
}
GEAR_MONTHS = {11, 12, 1, 2}
INDOOR_THEMES = {"exhibit", "perform"}
COUPANG_NOTE = "이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다."


def gear_html(f: dict, today: str, wx_rows: list) -> str:
    sunrise = bool(re.search(r"해맞이|일출|해넘이", f["name"]))
    if int(today[5:7]) not in GEAR_MONTHS or (f["theme"] in INDOOR_THEMES and not sunrise):
        return ""
    if sunrise:
        keys, tip = ["hotpack", "blanket", "bottle"], "해 뜨기 전 바닷가·산 위는 정말 추워요. 기다리는 동안 담요와 따뜻한 음료가 있으면 든든해요."
    elif f["theme"] in ("light", "xmas"):
        keys, tip = ["hotpack", "gloves", "battery"], "밤에 오래 걷고 사진도 많이 찍게 돼요. 추우면 휴대폰 배터리가 금방 닳아요."
    else:
        keys, tip = ["hotpack", "gloves", "bottle"], "겨울 야외 축제는 오래 서 있으면 손발이 금방 시려요."
    mins = [w["min"] for _, w in wx_rows if isinstance(w.get("min"), (int, float))]
    if mins and min(mins) <= -5:
        head = f"이번 주말 최저 {min(mins)}°, 많이 추워요"
    elif mins and min(mins) <= 0:
        head = f"이번 주말 최저 {min(mins)}°, 영하예요"
    else:
        head = "가기 전에 챙기면 좋은 것"
    return gear_box(keys, head, tip)


def gear_box(keys: list[str], head: str, tip: str) -> str:
    """쿠팡 상품 위젯 묶음 + 광고 표시 문구. 축제 상세와 블로그([[준비물:...]])가 함께 쓴다."""
    items = "".join(
        f'<div class="gi"><b>{GEAR[k][0]}</b><iframe src="{GEAR[k][1]}" width="120" height="240" frameborder="0" scrolling="no" '
        f'referrerpolicy="unsafe-url" loading="lazy" title="{GEAR[k][0][2:]} 쿠팡 상품"></iframe></div>' for k in keys if k in GEAR)
    return (f'<aside class="gear"><b class="gh">🎒 {e(head)}</b><p>{e(tip)}</p><div class="gl">{items}</div>'
            f'<small>{COUPANG_NOTE} 상품을 누르면 쿠팡으로 이동해요.</small></aside>')


GEAR_CSS = (".gear{background:#fff8ef;border:1px solid #f3dcc0;border-radius:14px;padding:14px 16px;margin:14px 0}"
            ".gear .gh{font-size:15px;display:block} .gear p{margin:4px 0 10px;font-size:13px;color:var(--muted)}"
            ".gear .gl{display:flex;gap:10px;flex-wrap:wrap;justify-content:center} .gear .gi{display:flex;flex-direction:column;align-items:center;gap:4px;font-size:12px}"
            ".gear iframe{border:0;background:#fff;border-radius:8px} @media (max-width:430px){.gear .gl{gap:6px;flex-wrap:nowrap} .gear .gi{zoom:.8}}"
            " .gear small{display:block;margin-top:8px;font-size:11px;color:var(--muted);line-height:1.5}")

# 근처 숙소 링크: 세시간전(아고다 제휴) 단축 링크. 지역 키는 "서울:중구"(구 단위) → "서울"(도시) → "수원시"(시군) 순으로 찾는다.
# 아고다 제휴 약관 때문에: 숙소 링크는 본문 버튼으로만 두고(제목·설명 메타·구조화 데이터에 넣지 않음), 경쟁사 링크를 옆에 두지 않는다.
STAY_PATH = ROOT / "data" / "stay_links.json"
STAY: dict[str, dict] = {}  # main() 에서 채움
METRO = {"서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종"}


def stay_for(addr: str) -> dict | None:
    p = (addr or "").split()
    if not p:
        return None
    top = re.sub(r"(특별자치시|특별시|광역시|시)$", "", p[0])  # "서울특별시"·"서울시"·"서울" 모두 "서울"
    gu = p[1] if len(p) > 1 else ""
    if top.startswith("전남광주") and gu.endswith("구"):  # 2026 전남·광주 통합 후 옛 광주광역시 자치구(동·서·남·북·광산구)
        top = "광주"
    keys = [f"{top}:{gu}", top] if top in METRO else [gu]
    return next((STAY[k] for k in keys if k in STAY), None)
OUT_DIR = ROOT / "festival"
MAX_FETCH_PER_RUN = 200  # 한 번 실행에 상세를 새로 받는 축제 수 상한 (축제당 호출 3번)

THEME = {  # index.html 의 THEMES 와 같은 이름·색
    "xmas": ("크리스마스·마켓", "#e2556a", "#8c1d2f"), "light": ("빛·불꽃", "#f2b01c", "#b45309"),
    "winter": ("겨울·눈", "#46b6e8", "#1e4f8a"), "food": ("먹거리", "#f5893a", "#9a3412"),
    "perform": ("공연·영화", "#9b74f7", "#4c1d95"), "exhibit": ("전시·박람회", "#22b3bf", "#115e67"),
    "tradition": ("전통·역사", "#a88a52", "#5b4523"), "nature": ("꽃·자연", "#34b27d", "#14532d"),
    "sport": ("걷기·달리기", "#6f79e6", "#2e3592"), "etc": ("체험·기타", "#8f96ad", "#4a5068"),
}
REGION_SLUG = {  # build_site.py 의 지역 페이지 주소와 같게
    "서울": "seoul", "부산": "busan", "대구": "daegu", "인천": "incheon", "광주": "gwangju", "대전": "daejeon",
    "울산": "ulsan", "세종": "sejong", "경기": "gyeonggi", "강원": "gangwon", "충북": "chungbuk", "충남": "chungnam",
    "전북": "jeonbuk", "전남": "jeonnam", "경북": "gyeongbuk", "경남": "gyeongnam", "제주": "jeju",
}
POSTER_WORDS = ("포스터", "홍보물", "리플렛", "안내문", "웹자보", "포스타")
COMMERCIAL_OK = {"Type1", "Type3"}  # 공공누리 1·3유형만 광고가 붙은 사이트에 사용 가능
DOW = "월화수목금토일"
REVIEWS: dict[str, list[dict]] = {}  # 축제 id → 이 축제를 다룬 블로그 글 (main 에서 채움)
HUBS: set[str] = set()  # 실제로 만들어지는 지역·테마 페이지 주소 (main 에서 채움)

# 공유 버튼: 휴대폰은 기기 공유 창(카톡·문자 등), 공유 창이 없으면 링크 복사. build_site.py 도 같이 쓴다.
SHARE_HTML = ('<div class="share"><button type="button" class="btn sbtn" data-share>공유하기</button>'
              '<button type="button" class="btn sbtn" data-copy>링크 복사</button></div>')
# 쿠팡 파트너스 다이나믹 배너 (고객 관심 기반 추천). g.js 는 실행 중인 마지막 <script> 바로 앞에 iframe 을 넣으므로
# 감싼 div 안에 인라인으로 둔다. 휴대폰에서는 화면 너비에 맞춰 680px 보다 좁게 만든다. build_site.py 도 같이 쓴다.
COUPANG_HTML = ('<aside class="cpad" style="margin:32px 0 8px;padding-top:16px;border-top:1px solid var(--line)">'
                '<p style="font-size:12px;line-height:1.5;color:var(--muted);margin:0 0 8px">'
                '이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다.</p>'
                '<div style="min-height:140px;overflow:hidden">'
                '<script src="https://ads-partners.coupang.com/g.js"></script>'
                # 본문 폭을 꽉 채우고(최대 1140), 넓은 화면(PC)에서는 높이도 키운다
                '<script>(function(){var b=document.currentScript.parentNode,w=Math.min(1140,b.clientWidth||680),h=w>=700?180:140;'
                'b.style.minHeight=h+"px";'
                'new PartnersCoupang.G({"id":1067578,"template":"carousel","trackingCode":"AF3450221",'
                '"width":String(w),"height":String(h),"tsource":""});})();</script></div></aside>')
# 찜하기: 이 기기 브라우저(localStorage "gabolkka.saved")에만 저장한다. 첫 화면(index.html)의 찜 목록과 같은 키
SAVE_JS = r"""<script>
(function(){
  var K="gabolkka.saved";
  function get(){try{return JSON.parse(localStorage.getItem(K))||[]}catch(e){return[]}}
  function set(a){try{localStorage.setItem(K,JSON.stringify(a));return true}catch(e){return false}}
  function toast(m){var t=document.createElement('div');t.className='toast';t.setAttribute('role','status');t.innerHTML=m;document.body.appendChild(t);setTimeout(function(){t.remove()},2600)}
  document.querySelectorAll('[data-save]').forEach(function(b){
    var id=b.getAttribute('data-save');
    function show(){var on=get().indexOf(id)>=0;b.textContent=on?'♥ 찜함':'♡ 찜하기';b.classList.toggle('on',on);b.setAttribute('aria-pressed',on)}
    show();
    b.addEventListener('click',function(){
      var a=get(),i=a.indexOf(id);
      if(i>=0){a.splice(i,1)}else{a.push(id)}
      if(!set(a)){toast('이 브라우저에서는 찜을 저장할 수 없어요');return}
      show();
      toast(i>=0?'찜을 뺐어요':'찜했어요 · <a href="/#saved">찜한 축제 보기</a>');
    });
  });
})();
</script>"""
SHARE_CSS = r"""
.share{display:flex;gap:8px;flex-wrap:wrap;margin-top:14px}
.sbtn{font:inherit;font-size:13px;font-weight:700;color:var(--fg);cursor:pointer;border:1px solid var(--line);background:var(--surface);border-radius:10px;padding:7px 14px}
.sbtn:hover{border-color:var(--lantern)}
.sbtn[data-share]{background:var(--lantern);border-color:var(--lantern);color:#fff}
.sbtn.save.on{color:var(--lantern);border-color:var(--lantern)}
.toast a{color:#ffb4a3;font-weight:700}
.toast{position:fixed;left:50%;bottom:calc(24px + env(safe-area-inset-bottom,0px));transform:translateX(-50%);background:#16192a;color:#fff;
  border-radius:999px;padding:10px 18px;font-size:14px;z-index:99;box-shadow:0 6px 20px rgba(0,0,0,.25)}
"""
SHARE_JS = r"""<script>
(function(){
  var link=document.querySelector('link[rel=canonical]'), url=link?link.href:location.href;
  function toast(m){var t=document.createElement('div');t.className='toast';t.setAttribute('role','status');t.textContent=m;document.body.appendChild(t);setTimeout(function(){t.remove()},1800)}
  function fallback(){var a=document.createElement('textarea');a.value=url;a.setAttribute('readonly','');a.style.position='fixed';a.style.opacity='0';document.body.appendChild(a);a.select();
    try{document.execCommand('copy');toast('링크를 복사했어요')}catch(e){window.prompt('이 링크를 복사하세요',url)}a.remove()}
  function copy(){if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(url).then(function(){toast('링크를 복사했어요')},fallback)}else{fallback()}}
  document.querySelectorAll('[data-share]').forEach(function(b){b.addEventListener('click',function(){
    // 제목을 같이 보내면 카카오톡이 글로 취급해 미리보기 카드를 안 만드는 경우가 있어 주소만 보낸다
    if(navigator.share){navigator.share({url:url}).catch(function(){})}else{copy()}})});
  document.querySelectorAll('[data-copy]').forEach(function(b){b.addEventListener('click',copy)});
})();
</script>"""


def hub_link(path: str, text: str) -> str:
    return f'<a href="{path}">{e(text)}</a>' if path in HUBS else e(text)


def e(s) -> str:
    return html.escape(str(s or ""), quote=True)


def kdate(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.year}.{d.month}.{d.day}({DOW[d.weekday()]})"


class Fetcher:
    """바뀐 축제만 상세를 받는다. 한도 초과 등으로 실패하면 그날은 더 부르지 않고 저장본으로 만든다."""

    def __init__(self, key: str | None):
        self.key, self.fetched, self.reused, self.stopped = key, 0, 0, False

    def get(self, f: dict) -> dict:
        DETAIL_DIR.mkdir(parents=True, exist_ok=True)
        path = DETAIL_DIR / f"{f['id']}.json"
        cached = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
        if cached and cached.get("modified") == f.get("modified") and f.get("modified"):
            self.reused += 1
            return cached
        if not self.key or self.stopped or self.fetched >= MAX_FETCH_PER_RUN:
            return cached or {"common": {}, "intro": {}, "images": []}
        try:
            common, _ = api.items_of(api.call("detailCommon2", {"contentId": f["id"]}, self.key))
            intro, _ = api.items_of(api.call("detailIntro2", {"contentId": f["id"], "contentTypeId": 15}, self.key))
            imgs, _ = api.items_of(api.call("detailImage2", {"contentId": f["id"], "imageYN": "Y"}, self.key))
        except RuntimeError as err:
            print(f"  상세 조회 중단 ({f['name']}): {err}")
            self.stopped = True
            return cached or {"common": {}, "intro": {}, "images": []}
        detail = {"modified": f.get("modified", ""), "fetchedAt": datetime.now().isoformat(timespec="seconds"),
                  "common": common[0] if common else {}, "intro": intro[0] if intro else {}, "images": imgs}
        path.write_text(json.dumps(detail, ensure_ascii=False, indent=1), encoding="utf-8")
        self.fetched += 1
        return detail


def clean(text: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", text or "", flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text).strip()


def split_notice(overview: str) -> tuple[str, str]:
    """소개글 앞에 붙은 '*…*' 안내문(예: 작년 내용이라는 알림)을 따로 떼어 낸다."""
    m = re.match(r"\s*\*([^*]{5,200})\*\s*(.*)", overview, flags=re.S)
    return (m.group(1).strip(), m.group(2).strip()) if m else ("", overview.strip())


def homepage_url(raw: str) -> str:
    m = re.search(r'href="([^"]+)"', raw or "")
    url = m.group(1) if m else clean(raw)
    url = url.split()[0] if url else ""
    if url and not url.startswith("http"):
        url = "https://" + url
    return url if re.match(r"https?://[\w.-]+", url) else ""


# ── 프로그램 글 정리 ─────────────────────────────────────────────
# 관광공사 '프로그램' 칸은 축제마다 형식이 제각각이다. 흔한 모양을 알아보고 구조로 바꾼다.
#   "1. 메인프로그램" / "[이용요금]"          → 소제목
#   "1. 메인프로그램 : 가, 나, 다"            → 소제목 + 항목
#   "- 기간 : 12월 5일" / "산천어 체험 : …"   → 이름-값 줄
#   "- 눈썰매" / "▸ …"                        → 항목
#   "(11:00 16번 게이트 → …)"                  → 앞 줄에 이어 붙임
#   "※ …"                                     → 작은 안내문
#   빈 줄 뒤에 다시 "- 기간 : …"이 나오면      → 새 묶음
SECTION_RE = re.compile(r"^(?:\d{1,2}[.)]|[①-⑳])\s*(.+)$")
BRACKET_RE = re.compile(r"^[\[【<〈]\s*([^\]】>〉]{1,30})\s*[\]】>〉]\s*(.*)$")
BULLET_RE = re.compile(r"^[-–•·*▸▶►◦○●□■]\s*(.+)$")
KV_RE = re.compile(r"^([^:：]{1,22}?)\s*[:：]\s*(.+)$")
PAREN_TAG_RE = re.compile(r"^\(([^()]{1,20})\)\s*(\S.+)$")
CHIP_KEYS = ("프로그램", "내용", "행사", "체험", "구성", "운영")


def split_parts(text: str, seps: tuple[str, ...]) -> list[str]:
    """괄호 안은 건드리지 않고 구분자로 나눈다. '전시(캐릭터전, 콜라보전)'가 쪼개지지 않게."""
    parts, buf, depth, i = [], "", 0, 0
    while i < len(text):
        ch = text[i]
        if ch in "([〈「『":
            depth += 1
        elif ch in ")]〉」』" and depth:
            depth -= 1
        sep = next((s for s in seps if depth == 0 and text.startswith(s, i)), None)
        if sep == "," and 0 < i < len(text) - 1 and text[i - 1].isdigit() and text[i + 1].isdigit():
            sep = None  # 19,000원 같은 숫자 쉼표
        if sep:
            parts.append(buf.strip())
            buf, i = "", i + len(sep)
            continue
        buf += ch
        i += 1
    parts.append(buf.strip())
    return [p for p in parts if p]


def as_chips(value: str, force: bool = False) -> list[str] | None:
    """' / ' 또는 ', '로 나열된 값이면 항목 목록으로, 아니면 None."""
    for seps in ((" / ", "/ ", " /"), (", ", ",")):
        parts = split_parts(value, seps)
        if len(parts) >= (2 if force else 3) and all(len(p) <= 40 for p in parts):
            return parts
    return None


def good_key(k: str) -> bool:
    """'이름 : 값'의 이름으로 볼 만한가. 시각(19:30)이나 괄호·따옴표 안의 콜론은 제외."""
    if not re.search(r"[가-힣A-Za-z]", k) or re.match(r"^\d", k):
        return False
    if k.count("(") != k.count(")") or k.count("〈") != k.count("〉"):
        return False
    return k.count("'") % 2 == 0 and k.count("‘") == k.count("’")


def parse_program(text: str) -> list[dict]:
    sections: list[dict] = []
    cur: dict | None = None
    gap = False

    def new(title: str = "") -> dict:
        sec = {"title": title, "rows": []}
        sections.append(sec)
        return sec

    for raw in clean(text).splitlines():
        line = raw.strip()
        if not line:
            gap = bool(cur and cur["rows"])
            continue
        m = SECTION_RE.match(line) or BRACKET_RE.match(line)
        if m and not re.match(r"^\d{1,2}[.)]\s*\d{1,2}[.)]", line):  # "12. 5." 같은 날짜는 제외
            title, rest = m.group(1).strip(), (m.group(2) if m.re is BRACKET_RE else "")
            title = title.rstrip(" :：")
            kv = KV_RE.match(title) if m.re is SECTION_RE else None
            if kv and good_key(kv.group(1)):
                title, rest = kv.group(1).strip(), kv.group(2).strip()
            cur, gap = new(title), False
            if rest:
                cur["rows"].append(("item", rest))
            continue
        if cur is None:
            cur = new()
        if line.startswith("※"):
            cur["rows"].append(("note", line.lstrip("※ ").strip()))
            continue
        bm = BULLET_RE.match(line)
        body = (bm.group(1).strip() if bm else line).lstrip(":： ")
        if not body:
            continue
        if not bm and body.startswith("(") and body.endswith(")") and cur["rows"]:
            kind, *vals = cur["rows"][-1]  # 앞 줄의 괄호 설명 → 이어 붙임
            cur["rows"][-1] = (kind, *vals[:-1], vals[-1] + " " + body)
            continue
        if gap and not cur["title"]:
            cur = new()
        gap = False
        kv = KV_RE.match(body)
        tag = PAREN_TAG_RE.match(body)
        if kv and good_key(kv.group(1)):
            cur["rows"].append(("kv", kv.group(1).strip(), kv.group(2).strip()))
        elif tag:  # "(원예체험) 국화심기, …" → 이름-값
            cur["rows"].append(("kv", re.sub(r"\s+", " ", tag.group(1).strip()), tag.group(2).strip()))
        else:
            cur["rows"].append(("item", body))
    return [s for s in sections if s["title"] or s["rows"]]


def render_program(text: str) -> str:
    sections = parse_program(text)
    if not sections:
        return ""
    # 소제목만 나열된 경우 ("1. 전시 2. 공연 …") → 번호 목록
    if all(not s["rows"] for s in sections):
        return '<ol class="plist">' + "".join(f"<li>{e(s['title'])}</li>" for s in sections) + "</ol>"
    out = []
    for s in sections:
        body, items = [], []

        def flush(before_kv: bool = False) -> None:
            if not items:
                return
            if before_kv and len(items) == 1 and len(items[0]) <= 20:
                body.append(f'<p class="plabel">{e(items[0])}</p>')  # 아래 목록의 머리말
                items.clear()
                return
            short = all(len(x) <= 22 for x in items)
            if len(items) == 1 and (chips := as_chips(items[0])):
                body.append('<div class="chips">' + "".join(f"<span>{e(c)}</span>" for c in chips) + "</div>")
            elif short and len(items) >= 3:
                body.append('<div class="chips">' + "".join(f"<span>{e(c)}</span>" for c in items) + "</div>")
            elif len(items) == 1 and len(items[0]) > 60:
                body.append(f"<p>{e(items[0])}</p>")
            else:
                body.append('<ul class="plist">' + "".join(f"<li>{e(c)}</li>" for c in items) + "</ul>")
            items.clear()

        for row in s["rows"]:
            if row[0] == "item":
                items.append(row[1])
                continue
            flush(before_kv=row[0] == "kv")
            if row[0] == "note":
                body.append(f'<p class="pnote">※ {e(row[1])}</p>')
            else:
                _, k, v = row
                chips = as_chips(v, force=any(w in k for w in CHIP_KEYS))
                val = ('<div class="chips">' + "".join(f"<span>{e(c)}</span>" for c in chips) + "</div>") if chips else e(v)
                body.append(f'<div class="kv"><span class="k">{e(k)}</span><div class="v">{val}</div></div>')
        flush()
        if not body:  # 내용 없는 소제목은 카드 없이 제목만
            out.append(f'<h3 class="psub">{e(s["title"])}</h3>')
            continue
        head = f"<h3>{e(s['title'])}</h3>" if s["title"] else ""
        out.append(f'<div class="pgroup">{head}{"".join(body)}</div>')
    return '<div class="program">' + "".join(out) + "</div>"


def related(items: list[dict], f: dict, today: str, n: int = 4) -> list[dict]:
    cands = [x for x in items if x["id"] != f["id"] and x["end"] >= today and not x.get("long")]
    same_region = [x for x in cands if x["region"] == f["region"]]
    same_theme = [x for x in cands if f["theme"] in x.get("tags", [x["theme"]]) and x not in same_region]
    picked = (sorted(same_region, key=lambda x: x["start"]) + sorted(same_theme, key=lambda x: x["start"]))[:n]
    if len(picked) < n:  # 모자라면 곧 열리는 축제로 채운다
        picked += sorted((x for x in cands if x not in picked), key=lambda x: x["start"])[:n - len(picked)]
    return picked


def summary_html(f: dict, items: list[dict], today: str, days: int, station: str, wx_rows: list, region_path: str) -> str:
    """관광공사 원문과 겹치지 않는 '한눈에 보기' — 남은 날짜, 이번 주말 여부·날씨, 무료, 가까운 역, 근처 같은 기간 축제."""
    import build_site  # 순환 import 를 피하려고 여기서 (main 에서 이미 불러 둠)
    md = build_site.md
    t, s0, e0 = date.fromisoformat(today), date.fromisoformat(f["start"]), date.fromisoformat(f["end"])
    li = []
    if s0 <= t <= e0:
        left = (e0 - t).days
        li.append("지금 열리고 있어요. " + ("<b>오늘이 마지막 날</b>이에요." if left == 0 else f"{md(f['end'])}까지, <b>{left}일 남았어요</b>."))
    elif t < s0:
        n = (s0 - t).days
        li.append(f"{md(f['start'])} 하루만 열려요 ({n}일 뒤)." if days == 1 else f"{md(f['start'])}에 시작해요 ({n}일 뒤). {days}일 동안 열려요.")
    sat, sun = build_site.weekend_of(today)
    if f["start"] <= sun.isoformat() and f["end"] >= sat.isoformat():
        txt = f"<b>이번 주말({sat.month}.{sat.day}~{sun.month}.{sun.day})에도 열려요.</b>"
        wk = [(d, w) for d, w in wx_rows if d in (sat.isoformat(), sun.isoformat()) and isinstance(w.get("min"), (int, float))]
        if wk:
            txt += " 날씨: " + " · ".join(f"{wx_day(d)} {w['min']}~{w['max']}° {e(w.get('sky', ''))}" for d, w in wk)
        li.append(txt)
        n_reg = sum(1 for x in items if x["region"] == f["region"] and not x.get("long")
                    and x["start"] <= sun.isoformat() and x["end"] >= sat.isoformat())
        if n_reg > 1 and region_path in HUBS:
            li.append(f'이번 주말 {e(f["region"])}에서 열리는 축제는 모두 {n_reg}곳이에요. <a href="{region_path}">{e(f["region"])} 축제 모아보기 →</a>')
    if f.get("free") is True:
        li.append("입장은 <b>무료</b>예요.")
    if station:
        li.append(f"지하철로 가기 좋아요: {e(station)}.")
    try:
        lat, lng = float(f.get("lat")), float(f.get("lng"))
        k = math.cos(math.radians(lat))
        near = []
        for x in items:
            if x["id"] == f["id"] or x.get("long") or not (x["start"] <= f["end"] and x["end"] >= max(f["start"], today)):
                continue
            try:
                dk = math.hypot((float(x["lat"]) - lat) * 111, (float(x["lng"]) - lng) * 111 * k)
            except (TypeError, ValueError, KeyError):
                continue
            if dk <= 15:
                near.append((dk, x))
        near.sort(key=lambda t_: t_[0])
        if near:
            links = ", ".join(f'<a href="/festival/{e(x["id"])}/">{e(x["name"])}</a>(약 {max(1, round(dk))}km)' for dk, x in near[:2])
            li.append(f"같은 기간 근처에서는 {links}도 열려요. 하루에 묶어서 가 보세요.")
    except (TypeError, ValueError):
        pass
    if not li:
        return ""
    return '<aside class="sum"><b>한눈에 보기</b><ul>' + "".join(f"<li>{x}</li>" for x in li) + "</ul></aside>"


def base_name(name: str) -> str:
    """'제9회 전주가족영화제 2026' → '전주가족영화제' (회차·연도·괄호·띄어쓰기를 빼고 비교)"""
    return re.sub(r"제?\s*\d+\s*회|\d{4}\s*년?|\([^)]*\)|\s", "", name)


def next_edition(f: dict, items: list[dict], today: str) -> dict | None:
    """끝난 축제의 다음 회차가 다른 번호로 올라와 있으면 찾는다."""
    b = base_name(f["name"])
    c = [x for x in items if x["id"] != f["id"] and x["start"] > f["end"] and x["end"] >= today and base_name(x["name"]) == b]
    return min(c, key=lambda x: x["start"]) if c else None


def ics(f: dict, addr: str, url: str) -> str:
    """하루 종일 일정으로 넣는 캘린더 파일. 끝나는 날은 '다음 날'로 적는 게 규칙."""
    def esc(t: str) -> str:
        return re.sub(r"([,;\\])", r"\\\1", t or "").replace("\n", "\\n")
    end_next = (date.fromisoformat(f["end"]) + timedelta(days=1)).strftime("%Y%m%d")
    m = f.get("modified", "")
    stamp = f"{m[:8]}T{m[8:14]}" if re.fullmatch(r"\d{14}", m) else f["start"].replace("-", "") + "T000000"
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//gabolkka.com//festival//KO", "CALSCALE:GREGORIAN",
             "BEGIN:VEVENT", f"UID:festival-{f['id']}@gabolkka.com",
             f"DTSTAMP:{stamp}",  # 매일 바뀌지 않게 관광공사 수정 시각을 쓴다
             f"DTSTART;VALUE=DATE:{f['start'].replace('-', '')}", f"DTEND;VALUE=DATE:{end_next}",
             f"SUMMARY:{esc(f['name'])}", f"LOCATION:{esc(addr)}", f"DESCRIPTION:{esc('가볼까 축제 정보: ' + url)}",
             f"URL:{url}", "END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(lines) + "\r\n"


def gcal_link(f: dict, addr: str, url: str) -> str:
    end_next = (date.fromisoformat(f["end"]) + timedelta(days=1)).strftime("%Y%m%d")
    q = urlencode({"action": "TEMPLATE", "text": f["name"], "dates": f"{f['start'].replace('-', '')}/{end_next}",
                   "location": addr, "details": f"가볼까 축제 정보: {url}"})
    return f"https://calendar.google.com/calendar/render?{q}"


def render(f: dict, d: dict, items: list[dict], today: str, og: str = "") -> str:
    c, it = d.get("common", {}), d.get("intro", {})
    name = f["name"]
    year = f["start"][:4]
    th_name, g1, g2 = THEME.get(f["theme"], THEME["etc"])
    region_path = f"/region/{REGION_SLUG.get(f['region'], '-')}/"
    notice, overview = split_notice(clean(c.get("overview", "")))
    place = clean(it.get("eventplace")) or f["place"]
    addr = c.get("addr1") or f["place"]
    hours = clean(it.get("playtime"))
    fee = f.get("fee") or clean(it.get("usetimefestival"))
    host = clean(it.get("sponsor1"))
    tel = clean(it.get("sponsor1tel")) or f.get("tel", "")
    home = homepage_url(it.get("eventhomepage") or c.get("homepage", ""))
    lat, lng = c.get("mapy"), c.get("mapx")
    programs = render_program(it.get("program", ""))
    sub = clean(it.get("subevent"))
    def usable(p: dict) -> bool:
        name_ = p.get("imgname") or ""
        # 포스터·홍보물은 저작권이 따로 있을 수 있어 쓰지 않는다
        return p.get("cpyrhtDivCd") in COMMERCIAL_OK and p.get("originimgurl") and not any(w in name_ for w in POSTER_WORDS)
    photos = [p for p in d.get("images", []) if usable(p)][:9]
    # 대표 이미지(firstimage)는 포스터인 경우가 많아 쓰지 않고, 쓸 수 있는 첫 사진을 맨 위에 둔다
    cover = photos[0]["originimgurl"].replace("http://", "https://") if photos else ""
    cover_kind = photos[0].get("cpyrhtDivCd") if photos else ""
    cover_title = re.sub(r"\.(jpe?g|png)$", "", photos[0].get("imgname") or name, flags=re.I) if photos else ""
    photos = photos[1:]
    days = (date.fromisoformat(f["end"]) - date.fromisoformat(f["start"])).days + 1
    period = f"{kdate(f['start'])} ~ {kdate(f['end'])}" if f["start"] != f["end"] else kdate(f["start"])
    short_place = " ".join(addr.split()[:2]) if addr else f["region"]
    desc_src = overview or f"{period} {short_place}에서 열리는 {name}."
    description = ("종료 · " if f["end"] < today else "") + f"{period} · {short_place}. " + re.sub(r"\s+", " ", desc_src)[:110]
    url = f"{SITE}/festival/{f['id']}/"
    title = f"{name} {year} 일정·요금·프로그램 | 가볼까"

    event_ld = {
        "@context": "https://schema.org", "@type": "Event", "name": name,
        "startDate": f["start"], "endDate": f["end"],
        "eventStatus": "https://schema.org/EventScheduled",
        "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
        "location": {"@type": "Place", "name": place or addr,
                     "address": {"@type": "PostalAddress", "streetAddress": addr,
                                 "addressRegion": f["region"], "addressCountry": "KR"}},
        "description": re.sub(r"\s+", " ", overview)[:300] or description,
        "url": url,
    }
    if lat and lng:
        event_ld["location"]["geo"] = {"@type": "GeoCoordinates", "latitude": float(lat), "longitude": float(lng)}
    imgs_ld = [cover] + [p["originimgurl"] for p in photos[:2]]
    if any(imgs_ld):
        event_ld["image"] = [u.replace("http://", "https://") for u in imgs_ld if u]
    if host:
        event_ld["organizer"] = {"@type": "Organization", "name": host, **({"url": home} if home else {})}
    if f.get("free") is True:
        event_ld["isAccessibleForFree"] = True
        event_ld["offers"] = {"@type": "Offer", "price": 0, "priceCurrency": "KRW", "url": url,
                              "availability": "https://schema.org/InStock"}
    crumbs_ld = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "가볼까", "item": f"{SITE}/"},
        {"@type": "ListItem", "position": 2, "name": f"{f['region']} 축제", "item": f"{SITE}{region_path if region_path in HUBS else '/'}"},
        {"@type": "ListItem", "position": 3, "name": name, "item": url}]}

    station = near_station(lat, lng)
    info = [("기간", f"{period} · {days}일간"), ("운영 시간", hours), ("장소", place),
            ("주소", addr), ("가까운 역", station), ("요금", "무료" if f.get("free") is True else fee),
            ("주최", host), ("문의", tel)]
    info_html = "".join(f"<div><dt>{k}</dt><dd>{e(v)}</dd></div>" for k, v in info if v)
    if home:
        info_html += f'<div><dt>홈페이지</dt><dd><a href="{e(home)}" target="_blank" rel="noopener">{e(home.split("//", 1)[1].rstrip("/"))}</a></dd></div>'

    maps = ""
    if lat and lng:
        q = e(name)
        maps = (f'<div class="maps"><a class="btn" href="https://map.kakao.com/link/map/{q},{e(lat)},{e(lng)}" target="_blank" rel="noopener">카카오맵</a>'
                f'<a class="btn" href="https://map.kakao.com/link/to/{q},{e(lat)},{e(lng)}" target="_blank" rel="noopener">길찾기</a></div>')

    prog_html = ""
    if programs:
        prog_html = f"<section><h2>프로그램</h2>{programs}</section>"
    if sub and (sub_html := render_program(sub)):
        prog_html += f"<section><h2>부대 행사</h2>{sub_html}</section>"

    gallery = ""
    if photos:
        gallery = "<section><h2>사진</h2><div class=\"gal\">" + "".join(
            f'<figure><img src="{e(p["originimgurl"].replace("http://", "https://"))}" alt="{e(p.get("imgname") or name)}" loading="lazy" width="400" height="300"></figure>'
            for p in photos) + "</div><p class=\"src\">사진 출처: 한국관광공사 (공공누리 제" + ("1" if photos[0].get("cpyrhtDivCd") == "Type1" else "3") + "유형) · 원본을 자르지 않고 실었어요</p></section>"

    rel = related(items, f, today)
    rel_html = ""
    if rel:
        rel_html = "<section><h2>함께 가볼 만한 축제</h2><div class=\"rel\">" + "".join(
            f'<a href="/festival/{e(x["id"])}/"><b>{e(x["name"])}</b><span>{e(x["region"])} · {x["start"][5:].replace("-", ".")}~{x["end"][5:].replace("-", ".")}</span></a>'
            for x in rel) + "</div></section>"

    hero_bg = f"linear-gradient(135deg,{g1},{g2})"
    og_img = f"{SITE}{og}" if og else cover
    kogl = "1" if cover_kind == "Type1" else "3"
    hero_html = (f'<div class="hero ph"><img src="{e(cover)}" alt="{e(cover_title)}" fetchpriority="high"></div>'
                 f'<p class="wrap hcredit">사진: 한국관광공사 「{e(cover_title)}」 · 공공누리 제{kogl}유형 · 원본 그대로</p>'
                 if cover else f'<div class="hero" role="img" aria-label="{e(name)}"></div>')
    og_meta = ""
    if og_img:
        og_meta = (f'<meta property="og:image" content="{e(og_img)}">'
                   + ('<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">' if og else "")
                   + f'<meta name="twitter:card" content="summary_large_image"><meta name="twitter:image" content="{e(og_img)}">')
    cal_html = (f'<div class="maps cal"><a class="btn" href="{e(gcal_link(f, addr, url))}" target="_blank" rel="noopener">＋ 구글 캘린더</a>'
                f'<a class="btn" href="/festival/{e(f["id"])}/event.ics" download="{e(f["id"])}.ics">＋ 내 캘린더 (아이폰·아웃룩)</a></div>')
    notice_html = f'<p class="notice">ⓘ {e(notice)}</p>' if notice else ""
    overview_html = "".join(f"<p>{e(p)}</p>" for p in re.split(r"\n+", overview) if p.strip())

    ended = f["end"] < today
    ended_html = ""
    if ended:
        cal_html = ""  # 지난 일정은 캘린더에 넣을 이유가 없다
        nxt = next_edition(f, items, today)
        more = (f'<a class="next" href="/festival/{e(nxt["id"])}/">다음 일정 보기: {e(nxt["name"])} ({kdate(nxt["start"])}~) →</a>' if nxt
                else '<span>다음 일정이 관광공사에 올라오면 가볼까에도 바로 반영돼요. 아래에서 지금 갈 만한 축제를 골라 보세요.</span>')
        ended_html = f'<div class="ended"><b>{kdate(f["end"])}에 끝난 축제예요.</b>{more}</div>'
        if rel_html:
            rel_html = rel_html.replace("함께 가볼 만한 축제", "지금 갈 만한 비슷한 축제")
    wx_html = ""
    wx_rows = [(d, w[f["region"]]) for d, w in WX.items() if f["region"] in w and f["start"] <= d <= f["end"]]
    if wx_rows:
        wx_html = (f'<div class="wx"><b>이번 주말 날씨 · {e(f["region"])}</b>'
                   + "".join(f'<span><em>{wx_day(d)}</em>{e(wx_text(w))}</span>' for d, w in wx_rows)
                   + '<small>기상청 예보 · 매일 새벽 갱신. 지역 대표 지점 기준이라 축제 장소와 다를 수 있어요.</small></div>')
    gear = "" if ended else gear_html(f, today, wx_rows)
    summary = "" if ended else summary_html(f, items, today, days, station, wx_rows, region_path)
    stay_html = ""
    stay = None if ended else stay_for(addr)
    if stay:
        stay_html = (f'<div class="stay"><a class="btn stay-btn" href="{e(stay["url"])}" target="_blank" rel="sponsored nofollow noopener">'
                     f'<span class="si">🏨</span><span class="st"><b>{e(stay["label"])} 근처 숙소 찾기</b>'
                     '<small>아고다에서 요금·빈방 확인</small></span><span class="sa">→</span></a>'
                     '<small><b>[제휴 링크]</b> 아고다 제휴 링크예요. 이 링크로 예약하면 가볼까가 아고다로부터 일부 수수료를 받아요. 예약하는 분이 추가로 내는 비용은 없어요.</small></div>')
    review_html = ""
    if posts := REVIEWS.get(f["id"]):
        visited = any(x["tip"] for x in posts)
        review_html = (f'<section class="review"><h2>{"가볼까가 직접 다녀왔어요" if visited else "가볼까 블로그에서 더 보기"}</h2>'
                       + "".join((f'<p class="tip">💡 {e(x["tip"])}</p>' if x["tip"] else "")
                                 + f'<a href="{e(x["path"])}">{e(x["title"])} →</a>' for x in posts)
                       + "</section>")
    save_btn = f'<button type="button" class="btn sbtn save" data-save="{e(f["id"])}" aria-pressed="false">♡ 찜하기</button>'
    share_html = SHARE_HTML.replace("</div>", save_btn + "</div>")
    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{e(title)}</title>
<meta name="description" content="{e(description)}">
<link rel="canonical" href="{url}">
{'<meta name="robots" content="noindex,follow">' if ended else ""}
<meta property="og:type" content="article">
<meta property="og:title" content="{e(name)} {year} | 가볼까">
<meta property="og:description" content="{e(description)}">
<meta property="og:url" content="{url}">
{og_meta}
<meta property="og:locale" content="ko_KR">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Black+Han+Sans&family=Noto+Sans+KR:wght@400;500;700&family=IBM+Plex+Mono:wght@500&display=swap">
<script type="application/ld+json">{json.dumps(event_ld, ensure_ascii=False)}</script>
<script type="application/ld+json">{json.dumps(crumbs_ld, ensure_ascii=False)}</script>
<style>
:root{{--bg:#f4f6fa;--surface:#fff;--surface-2:#edf0f6;--line:#dfe3ec;--fg:#16192a;--muted:#646a82;--night:#14205a;--lantern:#ff6b4a;--good:#1f9d6b;
  --f-display:"Black Han Sans","Noto Sans KR",system-ui,sans-serif;--f-body:"Noto Sans KR",system-ui,-apple-system,"Malgun Gothic",sans-serif;--f-mono:"IBM Plex Mono",ui-monospace,Consolas,monospace;color-scheme:light}}
@media (prefers-color-scheme:dark){{:root:not([data-theme="light"]){{--bg:#0e1120;--surface:#161a2c;--surface-2:#1f2440;--line:#2b3150;--fg:#eef0fa;--muted:#9aa0bb;--night:#0a1030;--lantern:#ff8366;color-scheme:dark}}}}
*{{box-sizing:border-box}}
html{{padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px)}}
body{{margin:0;background:var(--bg);color:var(--fg);font-family:var(--f-body);font-size:15px;line-height:1.7}}
a{{color:inherit}} img{{max-width:100%}}
.wrap{{max-width:860px;margin:0 auto;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px))}}
.top{{background:var(--night);color:#f2f4ff}}
.top .wrap{{display:flex;align-items:center;gap:12px;height:56px}}
.logo{{font-family:var(--f-display);font-size:20px;text-decoration:none}} .logo b{{color:var(--lantern);font-weight:400}}
.top .sp{{flex:1}} .top a.back{{font-size:13px;opacity:.85;text-decoration:none}}
.hero{{height:clamp(220px,42vw,380px);background:{hero_bg};background-size:cover;background-position:center;position:relative}}
.hero:not(.ph)::after{{content:"";position:absolute;inset:0;background:linear-gradient(180deg,rgba(0,0,0,0) 40%,rgba(0,0,0,.35))}}
.hero.ph{{display:flex;align-items:center;justify-content:center}}
.hero.ph img{{max-width:100%;max-height:100%;width:auto;height:auto;object-fit:contain;display:block}}
.hcredit{{font-size:11px;color:var(--muted);margin:6px auto 0;text-align:right}}
.hcredit+main .head{{margin-top:10px}}
.head{{margin-top:-64px;position:relative;z-index:1;background:var(--surface);border:1px solid var(--line);border-radius:18px;padding:22px 22px 18px}}
.crumbs{{font-size:12px;color:var(--muted);margin:0 0 6px}} .crumbs a{{text-decoration:none}}
h1{{font-family:var(--f-display);font-weight:400;font-size:clamp(26px,5vw,38px);line-height:1.2;margin:0;text-wrap:balance}}
.chips{{display:flex;gap:6px;flex-wrap:wrap;margin-top:10px}}
.chip{{font-size:12px;border-radius:999px;padding:3px 10px;background:var(--surface-2)}}
.chip.dd{{background:var(--lantern);color:#fff;font-weight:700}} .chip.th{{color:#fff;background:{g2}}}
dl.info{{display:grid;grid-template-columns:1fr 1fr;gap:10px 20px;margin:18px 0 0}}
dl.info div{{min-width:0}} dl.info dt{{font-size:12px;color:var(--muted)}} dl.info dd{{margin:0;font-weight:500;overflow-wrap:anywhere}}
@media (max-width:600px){{dl.info{{grid-template-columns:1fr}}}}
.maps{{display:flex;gap:8px;flex-wrap:wrap;margin-top:16px}} .maps.cal{{margin-top:8px}}
.btn{{border:1px solid var(--line);background:var(--surface);border-radius:10px;padding:7px 14px;font-size:13px;font-weight:700;text-decoration:none}}
.btn:hover{{border-color:var(--lantern)}}
section{{margin-top:34px}}
h2{{font-size:20px;margin:0 0 12px}}
.notice{{font-size:13px;color:var(--muted);background:var(--surface-2);border-radius:10px;padding:8px 12px}}
.about p{{margin:0 0 12px;max-width:70ch}}
.program{{display:flex;flex-direction:column;gap:12px}}
.pgroup{{background:var(--surface);border:1px solid var(--line);border-radius:14px;padding:14px 16px;display:flex;flex-direction:column;gap:10px}}
.pgroup h3{{margin:0;font-size:16px;display:flex;align-items:center;gap:8px}}
.pgroup h3::before{{content:"";width:4px;height:16px;border-radius:2px;background:{g2}}}
.pgroup p{{margin:0;max-width:70ch}}
.kv{{display:grid;grid-template-columns:96px minmax(0,1fr);gap:10px;font-size:14px}}
.kv .k{{color:var(--muted);font-size:13px;padding-top:1px}}
@media (max-width:560px){{.kv{{grid-template-columns:1fr;gap:2px}}}}
.chips{{display:flex;flex-wrap:wrap;gap:6px}}
.chips span{{font-size:13px;background:var(--surface-2);border-radius:8px;padding:3px 10px}}
ul.plist,ol.plist{{margin:0;padding-left:20px;display:flex;flex-direction:column;gap:4px}}
.pnote{{font-size:12px;color:var(--muted)}}
.plabel{{font-weight:700;font-size:14px;margin-top:4px !important}}
h3.psub{{margin:6px 0 -4px;font-size:15px}}
.gal{{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px}}
@media (max-width:600px){{.gal{{grid-template-columns:1fr 1fr}}}}
.gal figure{{margin:0;aspect-ratio:4/3;border-radius:10px;overflow:hidden;background:var(--surface-2);max-width:100%}}
.gal figure{{display:flex;align-items:center;justify-content:center}}
.gal img{{width:100%;height:100%;object-fit:contain;display:block}}
.src{{font-size:11px;color:var(--muted);margin-top:8px}}
.rel{{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:10px}}
.rel a{{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:12px 14px;text-decoration:none;display:flex;flex-direction:column;gap:2px}}
.rel a:hover{{border-color:var(--lantern)}} .rel span{{font-size:12px;color:var(--muted)}}
{GEAR_CSS}
.wx{{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:12px 16px;margin:14px 0;display:flex;flex-direction:column;gap:2px;font-size:14px}}
.wx b{{font-size:14px;margin-bottom:2px}} .wx em{{font-style:normal;color:var(--muted);display:inline-block;width:52px}} .wx small{{color:var(--muted);font-size:11px;margin-top:4px}}
.sum{{background:var(--surface-2);border-radius:12px;padding:12px 16px;margin:14px 0 0}} .sum>b{{display:block;font-size:14px;margin-bottom:4px}}
.sum ul{{margin:0;padding-left:18px;font-size:14px;line-height:1.6}} .sum li{{margin:2px 0}} .sum a{{color:var(--lantern);font-weight:700;text-decoration:none}}
.ended{{background:var(--surface);border:1px solid var(--line);border-left:4px solid var(--lantern);border-radius:12px;padding:12px 16px;margin:0 0 14px;display:flex;flex-direction:column;gap:4px;font-size:14px}}
.review{{background:var(--surface);border:1px solid var(--line);border-left:4px solid var(--lantern);border-radius:12px;padding:14px 16px;margin:18px 0;display:flex;flex-direction:column;gap:8px}}
.review h2{{margin:0;font-size:16px}} .review .tip{{margin:0;font-size:15px;line-height:1.5}} .review a{{font-weight:700;color:var(--lantern);text-decoration:none;font-size:14px}}
.ended b{{font-size:15px}} .ended span{{color:var(--muted)}} .ended .next{{font-weight:700;color:var(--lantern);text-decoration:none}}
.stay{{margin-top:14px;padding-top:14px;border-top:1px dashed var(--line);display:flex;flex-direction:column;align-items:flex-start;gap:6px}}
.stay>small{{font-size:13px;line-height:1.5;color:var(--muted)}} .stay>small b{{color:var(--fg)}}
.stay-btn{{display:flex;align-items:center;gap:12px;width:100%;box-sizing:border-box;padding:14px 16px;border:0;border-radius:14px;background:var(--night);color:#fff;font-size:16px;box-shadow:0 4px 14px rgba(20,32,90,.25)}}
.stay-btn:hover{{filter:brightness(1.15)}} .stay-btn .si{{font-size:26px;line-height:1}} .stay-btn .st{{display:flex;flex-direction:column;gap:2px;flex:1;text-align:left}}
.stay-btn .st small{{font-size:12.5px;font-weight:500;color:rgba(255,255,255,.75)}} .stay-btn .sa{{font-size:20px;color:var(--lantern)}}
.cta{{margin-top:34px;text-align:center;display:flex;flex-direction:column;align-items:center;gap:14px}}
.cta-q{{margin:0;color:var(--muted);font-size:14px}} .cta .share{{margin:0;justify-content:center}}
.cta a{{display:inline-block;background:var(--night);color:#fff;border-radius:12px;padding:12px 22px;font-weight:700;text-decoration:none}}
{SHARE_CSS}
footer{{margin-top:48px;border-top:1px solid var(--line);padding-block:24px 40px;color:var(--muted);font-size:12px}}
.fnav{{display:flex;flex-wrap:wrap;gap:6px 14px;margin-bottom:8px}} .fnav a{{text-decoration:none}} .fnav a:hover{{text-decoration:underline}}
</style>
</head>
<body>
<header class="top"><div class="wrap"><a class="logo" href="/">가볼<b>까</b></a><span class="sp"></span><a class="back" href="/">← 축제 캘린더</a></div></header>
{hero_html}
<main class="wrap">
  <div class="head">
    <p class="crumbs"><a href="/">가볼까</a> › {hub_link(region_path, f"{f['region']} 축제")} › {hub_link(f"/theme/{f['theme']}/", th_name)}</p>
    <h1>{e(name)}</h1>
    {ended_html}
    <div class="chips"><span class="chip dd" id="dday">{"종료" if ended else ""}</span><span class="chip th">{e(th_name)}</span><span class="chip">{e(f['region'])}</span>{'<span class="chip">무료</span>' if f.get('free') is True else ''}</div>
    {summary}
    {share_html}
    <dl class="info">{info_html}</dl>
    {wx_html}
    {gear}
    {maps}
    {cal_html}
    {stay_html}
  </div>
  {review_html}
  {rel_html if ended else ""}
  <section class="about"><h2>축제 소개</h2>{notice_html}{overview_html or '<p>소개 정보가 아직 없어요.</p>'}</section>
  {prog_html}
  {"" if gear else COUPANG_HTML}
  {gallery}
  {"" if ended else rel_html}
  <div class="cta"><a href="/">다른 축제 일정 보기 →</a></div>
  <footer><nav class="fnav"><a href="/">축제 캘린더</a><a href="/guide/">축제 모아보기</a>{hub_link(region_path, f"{f['region']} 축제") if region_path in HUBS else ""}<a href="/about/">소개</a><a href="/privacy/">개인정보처리방침</a><a href="/terms/">이용약관</a><a href="/contact/">문의</a></nav>정보 출처: 한국관광공사 TourAPI · 마지막 확인 {e(today)}<br>일정과 요금은 주최 측 사정으로 바뀔 수 있어요. 방문 전 공식 안내를 확인하세요.</footer>
</main>
<script>
(function(){{
  var s=new Date("{f['start']}T00:00:00+09:00"), en=new Date("{f['end']}T23:59:59+09:00"), now=new Date(), el=document.getElementById("dday");
  var d=Math.ceil((s-now)/864e5);
  el.textContent = now>en ? "종료" : now>=s ? "진행 중" : "D-"+d;
}})();
</script>
{SHARE_JS}
{SAVE_JS}
<script defer src="https://static.cloudflareinsights.com/beacon.min.js" data-cf-beacon='{{"token": "5b5a16e3a70e461e8b40a0dcea46a81f"}}'></script>
</body>
</html>
"""


def lastmod(f: dict, fallback: str) -> str:
    m = f.get("modified", "")
    return f"{m[:4]}-{m[4:6]}-{m[6:8]}" if re.fullmatch(r"\d{8,14}", m) else fallback


def write_sitemap(items: list[dict], today: str, extra: list[tuple[str, str, str]] = ()) -> None:
    urls = [f"  <url><loc>{SITE}/</loc><lastmod>{today}</lastmod><changefreq>daily</changefreq></url>"]
    urls += [f"  <url><loc>{SITE}{p}</loc><lastmod>{lm}</lastmod><changefreq>{cf}</changefreq></url>" for p, lm, cf in extra]
    urls += [f"  <url><loc>{SITE}/festival/{f['id']}/</loc><lastmod>{lastmod(f, today)}</lastmod></url>" for f in items]
    xml = "\n".join(['<?xml version="1.0" encoding="UTF-8"?>',
                     '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">', *urls, "</urlset>", ""])
    (ROOT / "sitemap.xml").write_text(xml, encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="이 contentid 하나만 만든다")
    args = ap.parse_args()
    data_path = ROOT / "data" / "festivals.json"
    data = json.loads(data_path.read_text(encoding="utf-8"))
    items = data["items"]
    today = datetime.now(api.KST).date().isoformat()
    key = api.service_key() if os.environ.get("TOUR_API_KEY") else None
    targets = [f for f in items if not args.only or f["id"] == args.only]
    if not targets:
        sys.exit(f"{args.only} 축제를 찾지 못했어요.")

    import build_site  # 모아보기·블로그·소개 페이지 (API 호출 없음)
    from og_images import OgMaker  # 링크 공유 이미지 (바뀐 축제만 새로 그림)
    HUBS.update(build_site.hub_paths(items, today))
    REVIEWS.update(build_site.festival_reviews())
    WX.update(load_weather(today))
    try:
        STAY.update(json.loads(STAY_PATH.read_text(encoding="utf-8")).get("areas", {}))
    except (OSError, ValueError):
        pass
    fetcher = Fetcher(key)
    og = OgMaker()
    for f in targets:
        d = fetcher.get(f)
        fee_text = d.get("intro", {}).get("usetimefestival", "")
        if fee_text:  # 상세에서 받은 요금으로 목록도 채운다 (요금 전용 호출 없음)
            f["free"], f["fee"] = api.parse_fee(fee_text)
        out = OUT_DIR / f["id"] / "index.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        th_name, g1, _ = THEME.get(f["theme"], THEME["etc"])
        og_url = og.festival(f, th_name, g1)
        out.write_text(render(f, d, items, today, og_url), encoding="utf-8")
        addr = d.get("common", {}).get("addr1") or f["place"]
        (out.parent / "event.ics").write_text(ics(f, addr, f"{SITE}/festival/{f['id']}/"), encoding="utf-8", newline="")

    if not args.only:
        # 목록에서 빠진(끝난) 축제: 저장해 둔 정보와 상세로 페이지를 계속 만든다
        archive = json.loads(ARCHIVE_PATH.read_text(encoding="utf-8")) if ARCHIVE_PATH.exists() else {}
        current = {f["id"] for f in items}
        cut = (date.fromisoformat(today) - timedelta(days=ARCHIVE_DAYS)).isoformat()
        archive = {k: v for k, v in archive.items() if k not in current and v["end"] >= cut}
        archived = [a for a in archive.values() if (DETAIL_DIR / f"{a['id']}.json").exists()]
        for f in archived:
            d = json.loads((DETAIL_DIR / f"{f['id']}.json").read_text(encoding="utf-8"))
            th_name, g1, _ = THEME.get(f["theme"], THEME["etc"])
            out = OUT_DIR / f["id"] / "index.html"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(render(f, d, items, today, og.festival(f, th_name, g1)), encoding="utf-8")
        archive.update({f["id"]: f for f in items})  # 오늘 목록도 넣어 둔다 (내일 빠지면 보관 목록이 됨)
        ARCHIVE_PATH.write_text(json.dumps(dict(sorted(archive.items())), ensure_ascii=False, indent=0), encoding="utf-8")
        keep = current | {f["id"] for f in archived}
        removed = 0
        for page_dir in OUT_DIR.iterdir() if OUT_DIR.exists() else []:
            if page_dir.is_dir() and page_dir.name not in keep:
                shutil.rmtree(page_dir)
                removed += 1
        # 끝난 축제 페이지는 남겨 두되(링크 깨짐 방지) 검색에서는 빼고(noindex) 사이트맵에도 넣지 않는다
        write_sitemap([f for f in items if f["end"] >= today], today, build_site.build(items, today, og))
        print(f"  끝나서 목록에서 빠진 축제 페이지 {len(archived)}개 유지, 보관 기간 지난 페이지 {removed}개 삭제, sitemap.xml 갱신")
    og.finish(prune_prefix=None if args.only else "festival/")
    print(f"  공유 이미지 새로 그림 {og.drawn}장")
    data_path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"페이지 {len(targets)}개 생성 · 상세 새로 받음 {fetcher.fetched}건(API {fetcher.fetched * 3}회) · 저장본 재사용 {fetcher.reused}건")


if __name__ == "__main__":
    main()
