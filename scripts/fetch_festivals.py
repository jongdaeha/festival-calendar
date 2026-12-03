"""한국관광공사 TourAPI(국문 관광정보 서비스 KorService2)에서 축제 목록을 받아
data/festivals.json 으로 저장한다.

사용법
  TOUR_API_KEY=발급받은키 python scripts/fetch_festivals.py
  python scripts/fetch_festivals.py --from-file tests/sample_response.json   # 저장된 응답으로 테스트
  python scripts/fetch_festivals.py --no-detail                              # 입장료 조회 생략

표준 라이브러리만 쓴다 (GitHub Actions 에서 별도 설치 없이 실행).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

BASE = "https://apis.data.go.kr/B551011/KorService2"
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "festivals.json"
KST = timezone(timedelta(hours=9))

LOOKBACK_DAYS = 120      # 이미 시작한(진행 중인) 축제도 잡기 위해 이만큼 이전부터 조회
KEEP_PAST_DAYS = 31      # 끝난 지 이만큼 지난 축제는 버린다
DETAIL_WINDOW_DAYS = 60  # 입장료 상세 조회는 앞으로 이 기간 안에 열리는 축제만
MAX_DETAIL_CALLS = 200   # 하루 호출 한도를 넘지 않도록 상세 조회 횟수 제한
PAGE_SIZE = 100
MAX_PAGES = 30

REGIONS = [  # (주소 첫 단어 접두어, 짧은 이름) — 위에서부터 먼저 맞는 것
    ("서울", "서울"), ("부산", "부산"), ("대구", "대구"), ("인천", "인천"),
    ("광주", "광주"), ("대전", "대전"), ("울산", "울산"), ("세종", "세종"),
    ("경기", "경기"), ("강원", "강원"),
    ("충청북", "충북"), ("충북", "충북"), ("충청남", "충남"), ("충남", "충남"),
    ("전라북", "전북"), ("전북", "전북"), ("전라남", "전남"), ("전남", "전남"),
    ("경상북", "경북"), ("경북", "경북"), ("경상남", "경남"), ("경남", "경남"),
    ("제주", "제주"),
]

# 테마 분류: 제목 키워드가 먼저, 맞는 게 없으면 API 분류 코드(lclsSystm3)로 정한다.
# 한 행사에 여러 테마가 붙을 수 있고(tags), 첫 번째가 대표 테마(theme)다. 위에 있을수록 우선.
THEMES = [
    ("xmas", ["크리스마스", "산타", "성탄", "마켓", "장터", "장(場)", "플리", "판매전", "그랜드세일", "야시장"]),
    ("light", ["빛", "불꽃", "라이트", "일루미", "트리", "트윙클", "루미", "야경", "등불", "연등", "유등", "초롱",
               "드론", "레이저", "미디어아트", "해맞이", "일출", "랜턴", "나이트", "밤길", "카운트다운"]),
    ("food", ["맛", "먹거리", "음식", "푸드", "라면", "떡볶이", "디저트", "김장", "김치", "곶감", "사과", "군밤",
              "대하", "수산물", "굴축제", "굴구이", "대게", "과메기", "방어", "한우", "딸기", "젓갈", "전어", "꼬막", "막걸리",
              "우리술", "와인", "커피", "빵", "떡", "인삼", "고구마", "감귤", "홍탁", "농식품"]),
    ("winter", ["겨울", "얼음", "눈꽃", "설(雪)", "송어", "산천어", "빙어", "썰매", "스키", "동장군", "윈터"]),
    ("sport", ["마라톤", "러닝", "런트립", "허그런", "RUN", "걷기", "걷자", "트레킹", "트래킹", "체조", "레이스"]),
    ("perform", ["공연", "콘서트", "뮤직", "음악", "영화제", "연극", "춤", "국악", "매직", "버스킹", "라이브",
                 "거리예술", "페스티벌 청춘마이크"]),
    ("exhibit", ["전시", "비엔날레", "박람회", "페어", "Fair", "기획전", "사진", "작품", "투어", "코믹"]),
    ("tradition", ["전통", "민속", "수문장", "파수", "봉수", "의식", "국가유산", "역사", "왕궁", "왕가", "독립",
                   "관찰사", "도자기", "분청"]),
    ("nature", ["꽃", "국화", "매화", "철쭉", "유채", "단풍", "억새", "갈대", "튤립", "철새", "숲", "생태", "동백",
                "정원", "계곡", "바다", "섬 "]),
]
CODE_THEME = [  # (분류 코드 접두어, 테마) — 키워드로 못 정했을 때
    ("EV0103", "food"),     # 특산물 축제
    ("EV0105", "nature"),   # 자연·꽃 축제
    ("EV02", "perform"),    # 공연
    ("EV0301", "exhibit"),  # 전시
    ("EV0302", "exhibit"),  # 박람회
    ("EV0303", "sport"),    # 스포츠
]


LDONG = {  # 법정동 시·도 코드(lDongRegnCd) — 주소가 비어 있을 때 대신 쓴다
    "11": "서울", "26": "부산", "27": "대구", "28": "인천", "29": "광주", "30": "대전", "31": "울산",
    "36": "세종", "41": "경기", "42": "강원", "51": "강원", "43": "충북", "44": "충남", "45": "전북",
    "52": "전북", "46": "전남", "47": "경북", "48": "경남", "50": "제주",
}
LONG_DAYS = 60  # 이보다 긴 행사는 '장기 행사'로 표시 (상설 공연·전시 등)


def region_of(addr: str, ldong: str = "") -> str:
    first = (addr or "").strip().split(" ")[0] if addr else ""
    for prefix, short in REGIONS:
        if first.startswith(prefix):
            return short
    return LDONG.get(str(ldong or "").strip(), "기타")


def themes_of(title: str, code: str = "") -> list[str]:
    text = title.replace("스트리트", "")  # '스트리트' 안의 '트리'가 빛 테마로 잡히지 않게
    flower_text = text.replace("불꽃", "").replace("눈꽃", "")  # '불꽃'·'눈꽃'의 '꽃'은 꽃 축제가 아님
    tags = [t for t, words in THEMES if any(w in (flower_text if t == "nature" else text) for w in words)]
    code = (code or "").strip()
    for prefix, t in CODE_THEME:
        if code.startswith(prefix):
            if t not in tags:
                tags.append(t)
            if t == "exhibit":  # 전시·박람회로 등록된 행사는 전시를 대표 테마로
                tags.remove(t)
                tags.insert(0, t)
            break
    return tags or ["etc"]


def ymd(s: str | None) -> str | None:
    s = (s or "").strip()
    if not re.fullmatch(r"\d{8}", s):
        return None
    return f"{s[:4]}-{s[4:6]}-{s[6:]}"


def service_key() -> str:
    key = os.environ.get("TOUR_API_KEY", "").strip()
    if not key:
        sys.exit("TOUR_API_KEY 환경변수가 비어 있어요. 공공데이터포털에서 받은 인증키를 넣어 주세요.")
    # 포털의 '인코딩' 키를 넣어도 되도록 한 번 디코딩해서 쓴다 (urlencode 가 다시 인코딩함)
    return urllib.parse.unquote(key)


def call(op: str, params: dict, key: str) -> dict:
    q = {"serviceKey": key, "MobileOS": "ETC", "MobileApp": "FestivalCalendar", "_type": "json", **params}
    url = f"{BASE}/{op}?{urllib.parse.urlencode(q)}"
    last_err = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                text = r.read().decode("utf-8", "replace")
            try:
                data = json.loads(text)
            except json.JSONDecodeError:
                # 인증키 오류 등은 _type=json 이어도 XML 로 온다
                raise RuntimeError(f"{op}: JSON 이 아닌 응답 — 인증키나 활용신청 상태를 확인하세요.\n{text[:400]}")
            header = data.get("response", {}).get("header", {})
            if header.get("resultCode") not in (None, "0000"):
                raise RuntimeError(f"{op}: API 오류 {header.get('resultCode')} {header.get('resultMsg')}")
            return data
        except (urllib.error.URLError, TimeoutError) as e:
            last_err = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"{op}: 네트워크 오류 {last_err}")


def items_of(data: dict) -> tuple[list[dict], int]:
    body = data.get("response", {}).get("body", {}) or {}
    items = body.get("items") or {}
    if isinstance(items, str):  # 결과가 없으면 "" 로 오는 경우가 있다
        items = {}
    item = items.get("item") or []
    if isinstance(item, dict):  # 결과가 1건이면 리스트가 아닌 객체로 온다
        item = [item]
    return item, int(body.get("totalCount") or 0)


def fetch_list(key: str, today: date) -> list[dict]:
    start = (today - timedelta(days=LOOKBACK_DAYS)).strftime("%Y%m%d")
    out: list[dict] = []
    for page in range(1, MAX_PAGES + 1):
        data = call("searchFestival2", {"eventStartDate": start, "numOfRows": PAGE_SIZE, "pageNo": page, "arrange": "A"}, key)
        items, total = items_of(data)
        out.extend(items)
        print(f"  목록 {page}페이지: {len(items)}건 (누적 {len(out)}/{total})")
        if not items or len(out) >= total:
            break
    return out


def parse_fee(text: str) -> tuple[bool | None, str]:
    t = re.sub(r"<[^>]+>", " ", text or "").strip()
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\s*(?:^|\s)-\s+", " · ", " " + t).strip(" ·")  # "- 일반 10,000원- 청소년…" 같은 목록 정리
    t = re.sub(r"(\d원)-\s*", r"\1 · ", t)
    if not t:
        return None, ""
    has_price = bool(re.search(r"\d[\d,]*\s*원", t))
    if "무료" in t and not has_price:
        return True, t
    if has_price:
        return False, t
    return None, t


def fetch_fee(key: str, content_id: str) -> tuple[bool | None, str]:
    data = call("detailIntro2", {"contentId": content_id, "contentTypeId": 15}, key)
    items, _ = items_of(data)
    return parse_fee(items[0].get("usetimefestival", "") if items else "")


def normalize(raw: list[dict], today: date) -> list[dict]:
    keep_from = (today - timedelta(days=KEEP_PAST_DAYS)).isoformat()
    seen, out = set(), []
    for it in raw:
        cid = str(it.get("contentid") or "")
        start, end = ymd(it.get("eventstartdate")), ymd(it.get("eventenddate"))
        title = (it.get("title") or "").strip()
        if not cid or not start or not end or not title or cid in seen:
            continue
        if end < keep_from:
            continue
        seen.add(cid)
        addr = (it.get("addr1") or "").strip()
        out.append({
            "id": cid,
            "name": title,
            "start": start,
            "end": end,
            "region": region_of(addr, it.get("lDongRegnCd", "")),
            "long": (date.fromisoformat(end) - date.fromisoformat(start)).days + 1 > LONG_DAYS,
            "place": addr,
            "theme": (tags := themes_of(title, it.get("lclsSystm3", "")))[0],
            "tags": tags,
            "code": (it.get("lclsSystm3") or "").strip(),
            "image": (it.get("firstimage") or "").replace("http://", "https://"),
            "tel": (it.get("tel") or "").strip(),
            "free": None,
            "fee": "",
        })
    out.sort(key=lambda f: (f["start"], f["name"]))
    return out


def load_previous() -> dict[str, dict]:
    try:
        prev = json.loads(OUT.read_text(encoding="utf-8"))
        return {f["id"]: f for f in prev.get("items", [])}
    except (OSError, ValueError, KeyError):
        return {}


def fill_fees(items: list[dict], key: str | None, today: date) -> None:
    prev = load_previous()
    horizon = (today + timedelta(days=DETAIL_WINDOW_DAYS)).isoformat()
    calls = 0
    for f in items:
        old = prev.get(f["id"])
        if old and old.get("fee"):  # 어제 받아 둔 요금은 재사용 (호출 수 절약)
            f["free"], f["fee"] = parse_fee(old["fee"])
            continue
        if not key or f["start"] > horizon or f["end"] < today.isoformat() or calls >= MAX_DETAIL_CALLS:
            continue
        try:
            f["free"], f["fee"] = fetch_fee(key, f["id"])
        except RuntimeError as e:
            print(f"  요금 조회 실패 {f['name']}: {e}")
        calls += 1
    print(f"  요금 상세 조회 {calls}건")


SITE = "https://gabolkka.com/"


def write_sitemap(today: date) -> None:
    """검색엔진에 알려 줄 페이지 목록. 매일 갱신 날짜(lastmod)를 바꿔 '내용이 바뀌었다'고 알린다."""
    xml = "\n".join([
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
        f"  <url><loc>{SITE}</loc><lastmod>{today.isoformat()}</lastmod><changefreq>daily</changefreq></url>",
        "</urlset>",
        "",
    ])
    (ROOT / "sitemap.xml").write_text(xml, encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-file", help="API 대신 저장된 searchFestival2 응답(JSON)을 읽는다")
    ap.add_argument("--no-detail", action="store_true", help="입장료 상세 조회를 건너뛴다")
    ap.add_argument("--today", help="기준일 YYYY-MM-DD (테스트용)")
    args = ap.parse_args()

    today = date.fromisoformat(args.today) if args.today else datetime.now(KST).date()
    if args.from_file:
        raw, _ = items_of(json.loads(Path(args.from_file).read_text(encoding="utf-8")))
        key, source = None, "sample"
    else:
        key, source = service_key(), "tourapi"
        print("축제 목록 받는 중…")
        raw = fetch_list(key, today)

    items = normalize(raw, today)
    if not items:
        sys.exit("받은 축제가 0건이에요. 기존 파일을 덮어쓰지 않고 종료해요.")
    if args.from_file:
        for f in items:  # 샘플 응답에 담아 둔 요금 문구를 그대로 쓴다
            src = next((r for r in raw if str(r.get("contentid")) == f["id"]), {})
            f["free"], f["fee"] = parse_fee(src.get("usetimefestival", ""))
    elif not args.no_detail:
        fill_fees(items, key, today)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "updatedAt": datetime.now(KST).isoformat(timespec="minutes"),
        "source": source,
        "count": len(items),
        "items": items,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"저장 완료: {OUT.relative_to(ROOT)} ({len(items)}건)")
    if not args.from_file:
        write_sitemap(today)


if __name__ == "__main__":
    main()
