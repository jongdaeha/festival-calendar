"""서울 열린데이터광장 '서울시 문화행사 정보'(culturalEventInfo)를 받아 data/seoul_events.json 에 저장한다.

관광공사 TourAPI 보다 서울 행사가 훨씬 많고 빨리 올라온다. 사이트의 서울 페이지와 정보 글에 쓴다.
- 인증키: 환경변수 SEOUL_API_KEY (GitHub Secret). 파일에 적지 않는다.
- 키가 없으면 공개 샘플 키로 5건만 받아 형식만 확인한다(--sample 과 같음). 이때는 저장하지 않는다.
- 실패하면 기존 파일을 그대로 두고 종료 코드 0 으로 끝낸다(사이트 갱신을 막지 않는다).

  SEOUL_API_KEY=키 python scripts/fetch_seoul.py
  python scripts/fetch_seoul.py --sample
"""
from __future__ import annotations

import html
import http.client
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "seoul_events.json"
STATIONS = ROOT / "data" / "subway_stations.json"   # 수도권 지하철역 좌표 (가까운 역 표시용)
RESERVE = ROOT / "data" / "seoul_reserve.json"     # 서울시 공공서비스예약: 아이랑 갈 체험·교육
RESERVE_SERVICES = ("ListPublicReservationCulture", "ListPublicReservationEducation")
RESERVE_KID = ("어린이", "유아", "초등", "가족", "아동", "유치", "미취학")
STATION_DAYS = 30                                   # 역은 잘 안 바뀌어서 한 달에 한 번만 새로 받는다
KST = timezone(timedelta(hours=9))
BASE = "http://openapi.seoul.go.kr:8088"
PAGE = 1000          # 한 번에 받을 수 있는 최대 건수
AHEAD_DAYS = 120     # 오늘부터 이 기간 안에 시작하는 행사만 보관
LONG_DAYS = 120      # 이보다 긴 행사(상설 전시 등)는 long 으로 표시

# 보관할 분류: 축제 전부, 체험, 전시. 공연(뮤지컬·콘서트 등)은 어린이 행사만 남긴다.
KEEP_CODES = ("교육/체험", "전시/미술")


def keep(row: dict) -> bool:
    code = row.get("CODENAME", "")
    if code.startswith("축제") or code in KEEP_CODES:
        return True
    return "어린이" in (row.get("THEMECODE") or "")


def ymd(s: str | None) -> str | None:
    m = re.match(r"(\d{4}-\d{2}-\d{2})", s or "")
    return m.group(1) if m else None


def get(key: str, start: int, end: int, service: str = "culturalEventInfo") -> dict:
    url = f"{BASE}/{urllib.parse.quote(key)}/json/{service}/{start}/{end}/"
    last = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                data = json.loads(r.read().decode("utf-8", "replace"))
            body = data.get(service)
            if not body:  # 인증키 오류 등은 RESULT 만 온다
                res = data.get("RESULT", {})
                raise RuntimeError(f"API 오류 {res.get('CODE')} {res.get('MESSAGE')}")
            code = body.get("RESULT", {}).get("CODE")
            if code not in ("INFO-000", None):
                raise RuntimeError(f"API 오류 {code} {body['RESULT'].get('MESSAGE')}")
            return body
        except (OSError, http.client.HTTPException, json.JSONDecodeError) as err:
            # 오류 메시지에 URL(인증키 포함)을 넣지 않는다
            last = type(err).__name__
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"네트워크 오류 {last}")


def slim(row: dict) -> dict:
    m = re.search(r"cultcode=(\d+)", row.get("HMPG_ADDR") or "")
    start, end = ymd(row.get("STRTDATE")), ymd(row.get("END_DATE"))
    def f(x):
        try:
            return round(float(x), 6)
        except (TypeError, ValueError):
            return None
    return {
        "id": m.group(1) if m else "",
        "title": (row.get("TITLE") or "").strip(),
        "cat": row.get("CODENAME", ""),
        "theme": row.get("THEMECODE", ""),
        "gu": row.get("GUNAME", ""),
        "place": (row.get("PLACE") or "").strip(),
        "org": row.get("ORG_NAME", ""),
        "start": start,
        "end": end,
        "time": (row.get("PRO_TIME") or "").strip(),
        "target": (row.get("USE_TRGT") or "").strip(),
        "fee": (row.get("USE_FEE") or "").strip(),
        "free": row.get("IS_FREE") == "무료",
        "long": bool(start and end and (date.fromisoformat(end) - date.fromisoformat(start)).days > LONG_DAYS),
        "link": row.get("HMPG_ADDR", ""),
        "orgLink": row.get("ORG_LINK", ""),
        "lat": f(row.get("LAT")),
        "lng": f(row.get("LOT")),
    }


def fetch_stations(key: str) -> None:
    """서울시 역사마스터 정보(subwayStationMaster): 역 이름·노선·좌표. 같은 역은 노선을 합친다."""
    if STATIONS.exists():
        old = json.loads(STATIONS.read_text(encoding="utf-8")).get("updatedAt", "")
        if old and (datetime.now(KST).date() - date.fromisoformat(old[:10])).days < STATION_DAYS:
            return
    body = get(key, 1, PAGE, "subwayStationMaster")
    by: dict[str, dict] = {}
    for r in body.get("row", []):
        name = (r.get("BLDN_NM") or "").strip()
        try:
            lat, lng = float(r["LAT"]), float(r["LOT"])
        except (KeyError, TypeError, ValueError):
            continue
        if not name or not (33 < lat < 39 and 124 < lng < 132):
            continue
        st = by.setdefault(name, {"name": name, "lines": [], "lat": round(lat, 6), "lng": round(lng, 6)})
        line = (r.get("ROUTE") or "").strip()
        if line and line not in st["lines"]:
            st["lines"].append(line)
    if len(by) < 100:
        print(f"지하철역: {len(by)}곳뿐이라 기존 파일 유지")
        return
    STATIONS.write_text(json.dumps({"updatedAt": datetime.now(KST).isoformat(timespec="minutes"),
                                    "source": "서울 열린데이터광장 서울시 역사마스터 정보", "items": sorted(by.values(), key=lambda x: x["name"])},
                                   ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"지하철역: {len(by)}곳 저장")


def fetch_reserve(key: str) -> None:
    """서울시 공공서비스예약(문화체험·교육강좌) 중 아이·가족 대상이고 아직 접수가 안 끝난 것만 저장한다."""
    now = datetime.now(KST).strftime("%Y-%m-%d %H:%M")
    out, total = [], 0
    for svc in RESERVE_SERVICES:
        body = get(key, 1, PAGE, svc)
        total += int(body.get("list_total_count") or 0)
        for r in body.get("row", []):
            target = " ".join((r.get("USETGTINFO") or "").split())
            if not any(w in target for w in RESERVE_KID):
                continue
            rb, re_ = (r.get("RCPTBGNDT") or "")[:16], (r.get("RCPTENDDT") or "")[:16]
            state = (r.get("SVCSTATNM") or "").strip()
            if not re_ or re_ < now or state in ("접수종료", "예약마감", "마감", "취소"):
                continue
            def f(x):
                try:
                    return round(float(x), 6)
                except (TypeError, ValueError):
                    return None
            out.append({
                "id": r.get("SVCID", ""),
                "title": html.unescape((r.get("SVCNM") or "").strip()),
                "cat": f'{r.get("MAXCLASSNM", "")}/{r.get("MINCLASSNM", "")}',
                "state": state,
                "free": (r.get("PAYATNM") or "").strip() == "무료",
                "place": html.unescape((r.get("PLACENM") or "").replace(">", " ").strip()),
                "gu": r.get("AREANM", ""),
                "target": target,
                "start": ymd(r.get("SVCOPNBGNDT")), "end": ymd(r.get("SVCOPNENDDT")),
                "rcptStart": rb, "rcptEnd": re_,
                "link": r.get("SVCURL", ""),
                "lat": f(r.get("Y")), "lng": f(r.get("X")),
            })
    if total == 0:
        print("서울 공공예약: 받은 게 없어 기존 파일 유지")
        return
    out.sort(key=lambda x: x["rcptEnd"])
    RESERVE.write_text(json.dumps({"updatedAt": datetime.now(KST).isoformat(timespec="minutes"),
                                   "source": "서울 열린데이터광장 서울시 공공서비스예약 정보", "items": out},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"서울 공공예약: 전체 {total}건 중 아이·가족 대상 접수 전·중 {len(out)}건 저장 (무료 {sum(x['free'] for x in out)})")


def main() -> None:
    key = os.environ.get("SEOUL_API_KEY", "").strip()
    sample = "--sample" in sys.argv or not key
    if sample:
        body = get("sample", 1, 5)
        print(f"서울 문화행사(샘플 키): 전체 {body.get('list_total_count')}건 중 5건 확인, 저장하지 않음")
        for r in body.get("row", []):
            s = slim(r)
            print(f"  {s['cat']} | {s['gu']} | {s['start']}~{s['end']} | {s['title'][:40]}")
        return
    try:
        fetch_stations(key)
    except Exception as err:  # 역 좌표는 없어도 된다
        print(f"지하철역: 실패해서 건너뜀 ({type(err).__name__}: {err})")
    try:
        fetch_reserve(key)
    except Exception as err:  # 공공예약도 없어도 된다
        print(f"서울 공공예약: 실패해서 건너뜀 ({type(err).__name__}: {err})")
    today = datetime.now(KST).date()
    horizon = (today + timedelta(days=AHEAD_DAYS)).isoformat()
    first = get(key, 1, PAGE)
    total = int(first.get("list_total_count") or 0)
    rows = list(first.get("row", []))
    for s in range(PAGE + 1, total + 1, PAGE):
        rows += get(key, s, min(s + PAGE - 1, total)).get("row", [])
    items, seen = [], set()
    for r in rows:
        if not keep(r):
            continue
        it = slim(r)
        if not it["start"] or not it["end"] or it["end"] < today.isoformat() or it["start"] > horizon:
            continue
        k = it["id"] or (it["title"], it["start"], it["place"])
        if k in seen:
            continue
        seen.add(k)
        items.append(it)
    if not items:
        print(f"서울 문화행사: 받은 {len(rows)}건 중 남길 행사가 0건이라 기존 파일 유지")
        return
    items.sort(key=lambda x: (x["start"], x["title"]))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"updatedAt": datetime.now(KST).isoformat(timespec="minutes"), "source": "서울 열린데이터광장 서울시 문화행사 정보",
                               "total": total, "items": items}, ensure_ascii=False, indent=1), encoding="utf-8")
    cats: dict[str, int] = {}
    for it in items:
        cats[it["cat"]] = cats.get(it["cat"], 0) + 1
    print(f"서울 문화행사: 전체 {total}건 받음 → {len(items)}건 저장 "
          f"(무료 {sum(i['free'] for i in items)} · 상설 {sum(i['long'] for i in items)}) "
          + " · ".join(f"{k} {v}" for k, v in sorted(cats.items(), key=lambda x: -x[1])))


if __name__ == "__main__":
    try:
        main()
    except Exception as err:  # 서울 데이터는 부가 기능이라 실패해도 사이트 갱신을 막지 않는다
        print(f"서울 문화행사: 실패해서 건너뜀 ({type(err).__name__}: {err})")
