"""링크 공유 미리보기 이미지(1200×630)를 만든다. 카카오톡·페이스북·X 에 링크를 붙이면 이 카드가 뜬다.

관광공사 사진은 공공누리 제3유형(변경 금지)이라 글자를 얹거나 자를 수 없다.
그래서 사진 없이 테마 색과 축제 이름·날짜만으로 카드를 그린다.

내용이 바뀐 축제만 다시 그린다 (og/hashes.json 에 내용 지문 저장). Pillow 필요: pip install pillow
"""
from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONT = ROOT / "fonts" / "NotoSansKR.ttf"
OUT = ROOT / "og"
W, H = 1200, 630
VERSION = "1"  # 디자인을 바꾸면 올린다 → 전부 다시 그림
NIGHT, NIGHT2, LANTERN = (20, 32, 90), (10, 16, 48), (255, 107, 74)
DOW = "월화수목금토일"


def font(size: int, weight: int) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(FONT), size)
    f.set_variation_by_axes([weight])
    return f


def rgb(hex_: str) -> tuple[int, int, int]:
    h = hex_.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def wrap(draw: ImageDraw.ImageDraw, text: str, f, width: int) -> list[str]:
    """단어 단위로 줄바꿈하고, 한 단어가 너무 길면 글자 단위로 자른다."""
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if draw.textlength(trial, font=f) <= width:
            cur = trial
            continue
        if cur:
            lines.append(cur)
        cur = ""
        for ch in word:
            if draw.textlength(cur + ch, font=f) > width:
                lines.append(cur)
                cur = ""
            cur += ch
    if cur:
        lines.append(cur)
    return lines


def base(glow: tuple[int, int, int]) -> Image.Image:
    """밤하늘 그라데이션 + 오른쪽 위 테마색 불빛."""
    img = Image.new("RGB", (2, 2))
    img.putdata([NIGHT, NIGHT, NIGHT2, NIGHT2])
    img = img.resize((W, H), Image.BILINEAR)
    light = Image.new("RGB", (W, H), (0, 0, 0))
    d = ImageDraw.Draw(light)
    d.ellipse((W - 520, -300, W + 260, 420), fill=glow)
    d.ellipse((-200, H - 120, 260, H + 260), fill=tuple(int(c * 0.55) for c in glow))
    light = light.filter(ImageFilter.GaussianBlur(120))
    img = Image.blend(img, Image.composite(light, img, light.convert("L").point(lambda v: min(255, v * 2))), 0.75)
    d = ImageDraw.Draw(img)
    for x, y, r in ((980, 120, 5), (1080, 210, 3), (900, 60, 3), (1120, 90, 4), (1010, 300, 2)):  # 작은 등불 점
        d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 230, 200))
    return img


def card(title: str, chip: str, lines: list[str], glow_hex: str, badge: str = "") -> Image.Image:
    glow = rgb(glow_hex)
    img = base(glow)
    d = ImageDraw.Draw(img)
    pad = 72
    # 로고
    logo = font(40, 900)
    d.text((pad, 56), "가볼", font=logo, fill=(242, 244, 255))
    d.text((pad + d.textlength("가볼", font=logo), 56), "까", font=logo, fill=LANTERN)
    # 테마 칩 (+ 무료 배지)
    cf = font(26, 700)
    x, y = pad, 150
    for text, bg, fg in ((chip, glow, NIGHT2), (badge, (31, 157, 107), (255, 255, 255))):
        if not text:
            continue
        tw = d.textlength(text, font=cf)
        d.rounded_rectangle((x, y, x + tw + 36, y + 46), radius=23, fill=bg)
        d.text((x + 18, y + 5), text, font=cf, fill=fg)
        x += tw + 50
    # 제목: 3줄 안에 들어갈 때까지 글자 크기를 줄인다
    for size in (78, 70, 62, 54, 48):
        tf = font(size, 900)
        tl = wrap(d, title, tf, W - pad * 2)
        if len(tl) <= (2 if size > 62 else 3):
            break
    tl = tl[:3]
    y = 226
    for line in tl:
        d.text((pad, y), line, font=tf, fill=(255, 255, 255))
        y += int(size * 1.28)
    # 날짜·장소
    sf = font(32, 500)
    y = max(y + 18, H - 72 - 50 * len(lines))
    for line in lines:
        d.text((pad, y), line, font=sf, fill=(214, 220, 245))
        y += 50
    uf = font(24, 500)
    url = "gabolkka.com"
    d.text((W - pad - d.textlength(url, font=uf), H - 60), url, font=uf, fill=(170, 178, 214))
    return img


def kdate(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.year}.{d.month}.{d.day}({DOW[d.weekday()]})"


class OgMaker:
    """바뀐 것만 다시 그린다."""

    def __init__(self) -> None:
        self.hash_path = OUT / "hashes.json"
        self.hashes = json.loads(self.hash_path.read_text(encoding="utf-8")) if self.hash_path.exists() else {}
        self.used: set[str] = set()
        self.drawn = 0

    def make(self, rel: str, title: str, chip: str, lines: list[str], glow: str, badge: str = "") -> str:
        """rel 예: festival/507599.jpg → 공개 주소(/og/…)를 돌려준다."""
        key = hashlib.sha1(json.dumps([VERSION, title, chip, lines, glow, badge], ensure_ascii=False).encode()).hexdigest()[:12]
        out = OUT / rel
        self.used.add(rel)
        if self.hashes.get(rel) != key or not out.exists():
            out.parent.mkdir(parents=True, exist_ok=True)
            card(title, chip, lines, glow, badge).save(out, "JPEG", quality=86, optimize=True, progressive=True)
            self.hashes[rel] = key
            self.drawn += 1
        return f"/og/{rel}?v={key[:6]}"

    def festival(self, f: dict, theme_name: str, glow: str) -> str:
        period = kdate(f["start"]) if f["start"] == f["end"] else f"{kdate(f['start'])} ~ {kdate(f['end'])}"
        place = " ".join((f.get("place") or "").split()[:2]) or f.get("region", "")
        return self.make(f"festival/{f['id']}.jpg", f["name"], theme_name, [period, place], glow,
                         "무료" if f.get("free") is True else "")

    def finish(self, prune_prefix: str | None = None) -> None:
        """이번에 쓰지 않은 이미지(목록에서 빠진 축제)를 지우고 지문을 저장한다."""
        if prune_prefix:
            for rel in [r for r in self.hashes if r.startswith(prune_prefix) and r not in self.used]:
                (OUT / rel).unlink(missing_ok=True)
                del self.hashes[rel]
        OUT.mkdir(parents=True, exist_ok=True)
        self.hash_path.write_text(json.dumps(self.hashes, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")


if __name__ == "__main__":  # 견본 몇 장
    m = OgMaker()
    m.make("sample/a.jpg", "얼음나라화천 산천어축제", "겨울·눈", ["2027.1.9(토) ~ 2027.1.31(일)", "강원특별자치도 화천군"], "#46b6e8")
    m.make("sample/b.jpg", "2026 이월드 별빛축제 – 빛의 정원 크리스마스 판타지 페스티벌 in 대구", "빛·불꽃",
           ["2026.11.14(토) ~ 2027.2.28(일)", "대구광역시 달서구"], "#f2b01c", "무료")
    print("ok", m.drawn)
