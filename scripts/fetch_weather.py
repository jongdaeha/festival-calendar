"""이번 주말(토·일) 지역별 날씨를 기상청 예보로 받아 data/weather.json 에 저장한다.

- 공공데이터포털의 기상청_단기예보 / 기상청_중기예보 조회서비스 (축제 API 와 같은 인증키 TOUR_API_KEY)
- 3일 안쪽 날짜는 단기예보(지역 대표 지점 격자), 그보다 먼 날짜는 중기예보(광역 예보구역)
- 실패해도 사이트 갱신이 멈추지 않게 오류는 파일에 적고 정상 종료한다. 날씨가 없으면 화면에서 숨긴다.
"""
from __future__ import annotations

import json
import time
import http.client
import math
import os
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "weather.json"
KST = timezone(timedelta(hours=9))
SHORT = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getVilageFcst"
MID_LAND = "https://apis.data.go.kr/1360000/MidFcstInfoService/getMidLandFcst"
MID_TA = "https://apis.data.go.kr/1360000/MidFcstInfoService/getMidTa"

# 지역: (대표 지점 위도, 경도, 중기 육상예보 구역, 중기 기온 지점)
REGIONS = {
    "서울": (37.5665, 126.9780, "11B00000", "11B10101"),
    "인천": (37.4563, 126.7052, "11B00000", "11B20201"),
    "경기": (37.2636, 127.0286, "11B00000", "11B20601"),  # 수원
    "강원": (37.8813, 127.7298, "11D10000", "11D10301"),  # 춘천 (영서)
    "대전": (36.3504, 127.3845, "11C20000", "11C20401"),
    "세종": (36.4800, 127.2890, "11C20000", "11C20404"),
    "충남": (36.6013, 126.6608, "11C20000", "11C20104"),  # 홍성
    "충북": (36.6424, 127.4890, "11C10000", "11C10301"),  # 청주
    "광주": (35.1595, 126.8526, "11F20000", "11F20501"),
    "전남": (34.8118, 126.3922, "11F20000", "21F20801"),  # 목포
    "전북": (35.8242, 127.1480, "11F10000", "11F10201"),  # 전주
    "대구": (35.8714, 128.6014, "11H10000", "11H10701"),
    "경북": (36.5684, 128.7294, "11H10000", "11H10501"),  # 안동
    "부산": (35.1796, 129.0756, "11H20000", "11H20201"),
    "울산": (35.5384, 129.3114, "11H20000", "11H20101"),
    "경남": (35.2279, 128.6811, "11H20000", "11H20301"),  # 창원
    "제주": (33.4996, 126.5312, "11G00000", "11G00201"),
}


def grid(lat: float, lng: float) -> tuple[int, int]:
    """위경도 → 기상청 단기예보 격자(nx, ny). 기상청 공개 변환식(LCC)."""
    re_, g, s1, s2, olon, olat, xo, yo = 6371.00877 / 5.0, 5.0, 30.0, 60.0, 126.0, 38.0, 43, 136
    r = math.radians
    sn = math.log(math.cos(r(s1)) / math.cos(r(s2))) / math.log(math.tan(math.pi / 4 + r(s2) / 2) / math.tan(math.pi / 4 + r(s1) / 2))
    sf = math.tan(math.pi / 4 + r(s1) / 2) ** sn * math.cos(r(s1)) / sn
    ro = re_ * sf / math.tan(math.pi / 4 + r(olat) / 2) ** sn
    ra = re_ * sf / math.tan(math.pi / 4 + r(lat) / 2) ** sn
    th = r(lng) - r(olon)
    th = (th + math.pi) % (2 * math.pi) - math.pi
    th *= sn
    return int(ra * math.sin(th) + xo + 0.5), int(ro - ra * math.cos(th) + yo + 0.5)


def get(url: str, params: dict, key: str) -> list[dict]:
    q = urllib.parse.urlencode({"serviceKey": key, "pageNo": 1, "numOfRows": 1000, "dataType": "JSON", **params})
    last = None
    for _ in range(3):
        try:
            with urllib.request.urlopen(f"{url}?{q}", timeout=30) as r:
                text = r.read().decode("utf-8", "replace")
            break
        except (OSError, http.client.HTTPException) as err:  # URLError·연결 끊김·타임아웃 모두
            last = err
            time.sleep(3)
    else:
        raise RuntimeError(f"네트워크 오류 {last}")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        raise RuntimeError("JSON 이 아닌 응답 (인증키·활용신청 확인): " + text[:200].replace("\n", " "))
    header = data.get("response", {}).get("header", {})
    if header.get("resultCode") != "00":
        raise RuntimeError(f"API 오류 {header.get('resultCode')} {header.get('resultMsg')}")
    items = (data["response"].get("body") or {}).get("items") or {}
    item = items.get("item", []) if isinstance(items, dict) else []
    return item if isinstance(item, list) else [item]


def icon_of(text: str) -> str:
    if "눈" in text and "비" in text:
        return "🌨️"
    if "눈" in text:
        return "❄️"
    if "비" in text or "소나기" in text:
        return "🌧️"
    if "흐" in text:
        return "☁️"
    if "구름" in text:
        return "⛅"
    return "☀️"


SKY = {"1": "맑음", "3": "구름많음", "4": "흐림"}
PTY = {"1": "비", "2": "비/눈", "3": "눈", "4": "소나기"}


def short_days(items: list[dict]) -> dict[str, dict]:
    """단기예보 → 날짜별 요약 (낮 9~18시 기준 하늘·강수, 최저·최고 기온)."""
    by: dict[str, dict[str, list]] = {}
    for it in items:
        by.setdefault(it["fcstDate"], {}).setdefault(it["category"], []).append((it["fcstTime"], it["fcstValue"]))
    out = {}
    for d, cat in by.items():
        day = lambda c: [v for t, v in cat.get(c, []) if "0900" <= t <= "1800"]
        sky, pty, pop = day("SKY"), [p for p in day("PTY") if p != "0"], [int(p) for p in day("POP")]
        temps = [float(v) for _, v in cat.get("TMP", [])]
        tmn = [float(v) for _, v in cat.get("TMN", [])] or ([min(temps)] if len(temps) >= 20 else [])
        tmx = [float(v) for _, v in cat.get("TMX", [])] or ([max(temps)] if len(temps) >= 20 else [])
        if not sky or not tmn or not tmx:
            continue  # 하루가 다 안 담긴 날(오늘 일부·마지막 날)은 중기예보로
        text = PTY[Counter(pty).most_common(1)[0][0]] if pty else SKY.get(Counter(sky).most_common(1)[0][0], "맑음")
        out[f"{d[:4]}-{d[4:6]}-{d[6:]}"] = {"sky": text, "icon": icon_of(text), "min": round(tmn[0]), "max": round(tmx[0]),
                                             "pop": max(pop) if pop else None, "src": "단기"}
    return out


def mid_day(land: dict, ta: dict, n: int) -> dict | None:
    """중기예보 n일 뒤 요약. 오전·오후 중 비 올 확률이 높은 쪽 날씨를 쓴다."""
    if f"wf{n}Am" in land:
        am, pm = (land[f"wf{n}Am"], land.get(f"rnSt{n}Am")), (land[f"wf{n}Pm"], land.get(f"rnSt{n}Pm"))
        text, pop = max([am, pm], key=lambda x: int(x[1] or 0))
        pop = max(int(am[1] or 0), int(pm[1] or 0))
    elif f"wf{n}" in land:
        text, pop = land[f"wf{n}"], int(land.get(f"rnSt{n}") or 0)
    else:
        return None
    if ta.get(f"taMin{n}") in (None, "") or ta.get(f"taMax{n}") in (None, ""):
        return None
    return {"sky": text, "icon": icon_of(text), "min": round(float(ta[f"taMin{n}"])), "max": round(float(ta[f"taMax{n}"])),
            "pop": pop, "src": "중기"}


def weekend(today: date) -> list[date]:
    sat = today - timedelta(days=1) if today.weekday() == 6 else today + timedelta(days=(5 - today.weekday()) % 7)
    return [d for d in (sat, sat + timedelta(days=1)) if d >= today]


def main() -> None:
    key = urllib.parse.unquote(os.environ.get("TOUR_API_KEY", "").strip())
    if not key:
        print("날씨: TOUR_API_KEY 가 없어 건너뜀")
        return
    now = datetime.now(KST)
    today = now.date()
    days = weekend(today)
    hm = now.strftime("%H%M")
    # 단기: 02시 발표(02:10 이후 제공)가 오늘 0시~모레까지 하루 전체를 담는다
    sbase = (today, "0200") if hm >= "0215" else (today - timedelta(days=1), "2300")
    # 중기: 06시·18시 발표
    mbase = (today, "1800") if hm >= "1810" else (today, "0600") if hm >= "0610" else (today - timedelta(days=1), "1800")
    tmfc = mbase[0].strftime("%Y%m%d") + mbase[1]
    errors: list[str] = []
    # 중기예보 발표시각 확인: 최근 발표부터 거슬러 올라가며 자료가 있는 tmFc 를 쓴다 (결과는 파일에 남김)
    probe: list[str] = []
    cands = [tmfc]
    for _ in range(3):
        cands.append((datetime.strptime(cands[-1], "%Y%m%d%H%M") - timedelta(hours=12)).strftime("%Y%m%d%H%M"))
    for c in cands:
        for url, rid in ((MID_LAND, "11B00000"), (MID_TA, "11B10101"), (MID_LAND.replace("getMidLandFcst", "getMidFcst"), "108")):
            params = {"regId": rid, "tmFc": c} if "getMidFcst" not in url else {"stnId": rid, "tmFc": c}
            try:
                n = len(get(url, params, key))
                probe.append(f"{url.rsplit('/', 1)[1]} {c}: {n}건")
            except RuntimeError as err:
                probe.append(f"{url.rsplit('/', 1)[1]} {c}: {err}")
        if probe[-3].endswith("건") and probe[-2].endswith("건"):
            tmfc = c
            break
    mdate = datetime.strptime(tmfc[:8], "%Y%m%d").date()

    result: dict[str, dict[str, dict]] = {d.isoformat(): {} for d in days}
    land_cache: dict[str, dict] = {}
    for region, (lat, lng, land_id, ta_id) in REGIONS.items():
        got: dict[str, dict] = {}
        try:
            nx, ny = grid(lat, lng)
            got = short_days(get(SHORT, {"base_date": sbase[0].strftime("%Y%m%d"), "base_time": sbase[1], "nx": nx, "ny": ny}, key))
        except (RuntimeError, KeyError, ValueError) as err:
            errors.append(f"단기 {region}: {err}")
        need = [d for d in days if d.isoformat() not in got]
        # 중기예보는 주말이 가까우면 안 쓰이지만, 지역 번호가 맞는지 매번 확인해 오류를 남긴다
        try:
            if land_id not in land_cache:
                land_cache[land_id] = (get(MID_LAND, {"regId": land_id, "tmFc": tmfc}, key) or [{}])[0]
                if len(land_cache) == 1:  # 응답에 며칠 뒤까지 들어 있는지 기록 (예: wf4Am…wf10)
                    probe.append("육상 항목: " + " ".join(k for k in land_cache[land_id] if k.startswith("wf")))
            ta = (get(MID_TA, {"regId": ta_id, "tmFc": tmfc}, key) or [{}])[0]
            if not land_cache[land_id].get("regId") or not ta.get("regId"):
                errors.append(f"중기 {region}: 빈 응답 (구역 {land_id} / 지점 {ta_id})")
            for d in need:
                if (w := mid_day(land_cache[land_id], ta, (d - mdate).days)):
                    got[d.isoformat()] = w
        except (RuntimeError, KeyError, ValueError) as err:
            errors.append(f"중기 {region}: {err}")
        for d in days:
            if d.isoformat() in got:
                result[d.isoformat()][region] = got[d.isoformat()]

    filled = sum(len(v) for v in result.values())
    if not filled and OUT.exists():
        print(f"날씨: 받은 예보가 없어 기존 파일 유지. 오류 {errors[:3]}")
        old = json.loads(OUT.read_text(encoding="utf-8"))
        old["errors"], old["midProbe"] = errors[:20], probe
        OUT.write_text(json.dumps(old, ensure_ascii=False, indent=1), encoding="utf-8")
        return
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"updatedAt": now.isoformat(timespec="minutes"), "shortBase": f"{sbase[0]} {sbase[1]}",
                               "midBase": tmfc, "days": result, "errors": errors[:20], "midProbe": probe}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"날씨: {len(days)}일 × 지역 {filled}건 저장, 오류 {len(errors)}건")


if __name__ == "__main__":
    try:
        main()
    except Exception as err:  # 날씨는 부가 기능이라 실패해도 사이트 갱신을 막지 않는다
        print(f"날씨: 실패해서 건너뜀 ({type(err).__name__}: {err})")
