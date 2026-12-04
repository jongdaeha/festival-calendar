# 가볼까 — 전국 축제 캘린더 (gabolkka.com)

전국 지역 축제 일정을 날짜·지역·테마별로 보여주는 정적 웹사이트예요.
한국관광공사 TourAPI에서 축제 목록을 **매일 새벽 5시(KST)에 자동으로** 받아와요.

```
GitHub Actions (매일 05:00)
  → scripts/fetch_festivals.py  : TourAPI searchFestival2 / detailIntro2 호출
  → data/festivals.json         : 정리된 축제 목록 저장 후 커밋
  → GitHub Pages                : index.html 이 이 JSON을 읽어 화면 구성
```

서버 비용은 0원이에요 (GitHub 무료 요금제 + 공공데이터 무료 API).

## 파일 구성

| 파일 | 역할 |
|---|---|
| `index.html` | 사이트 화면. `data/festivals.json`을 불러와 달력·카드로 보여줌 |
| `scripts/fetch_festivals.py` | TourAPI 축제 목록 호출 → 지역·테마 분류 → JSON 저장 (표준 라이브러리만 사용) |
| `scripts/build_pages.py` | 축제별 상세 페이지 + sitemap.xml 생성 (바뀐 축제만 상세 API 호출) |
| `festival/<id>/` | 생성된 축제 상세 페이지 |
| `scripts/build_site.py` | 모아보기(월·지역·테마), 블로그, 소개·개인정보처리방침·약관·문의 페이지 생성 (build_pages.py 가 끝에서 부름) |
| `scripts/og_images.py` | 링크 공유 이미지(1200×630) 생성. 바뀐 축제만 다시 그림. Pillow 필요 (`pip install pillow`) |
| `og/` | 생성된 공유 이미지. 관광공사 사진은 공공누리 제3유형(변경 금지)이라 사진 없이 글자 카드로 만듦 |
| `fonts/` | 공유 이미지용 Noto Sans KR 글꼴 (SIL Open Font License, `fonts/OFL.txt`) |
| `content/` | 직접 쓰는 블로그 글과 모아보기 소개글. 쓰는 법은 `content/README.md` |
| `guide/` `month/` `region/` `theme/` `blog/` `about/` `privacy/` `terms/` `contact/` | 생성된 페이지 (직접 고치지 말 것, 매일 다시 만듦) |
| `.github/workflows/update.yml` | 매일 자동 실행 + Pages 배포 |
| `data/festivals.json` | 현재 데이터. 처음엔 테스트용 예시가 들어 있음 |
| `tests/sample_response.json` | API 응답 모양의 예시. 키 없이 스크립트를 시험할 때 사용 |

## 처음 설정 (직접 하셔야 하는 부분)

### 1. TourAPI 인증키 받기
1. [공공데이터포털](https://www.data.go.kr)에 가입하고 로그인
2. **"한국관광공사_국문 관광정보 서비스_GW"** 검색 → **활용신청**
3. 마이페이지 → 개발계정에서 **일반 인증키(Decoding)** 복사
   - 승인은 보통 바로 되지만, 키가 실제로 동작하기까지 1~2시간 걸릴 수 있어요.

### 2. 내 컴퓨터에서 먼저 시험
```powershell
cd D:\project\festival-calendar
$env:TOUR_API_KEY = "복사한_인증키"
python scripts/fetch_festivals.py
```
`저장 완료: data\festivals.json (N건)`이 나오면 성공이에요.
오류가 나면 메시지 그대로 알려주세요. 인증키 문제면 "JSON 이 아닌 응답"이라고 나와요.

### 3. 내 컴퓨터에서 미리 보기
`index.html`을 더블클릭으로 열면 브라우저 보안 때문에 데이터를 못 읽어요. 간단한 서버로 열어 주세요.
```powershell
python -m http.server 8000
```
그다음 브라우저에서 http://localhost:8000 을 열면 돼요.

### 4. GitHub에 올리고 자동화 켜기
1. GitHub에서 새 저장소(public) 생성 후 이 폴더를 push
2. 저장소 **Settings → Secrets and variables → Actions → New repository secret**
   - Name: `TOUR_API_KEY`, Value: 인증키
3. **Settings → Pages → Build and deployment → Source: GitHub Actions**
4. **Actions 탭 → "축제 데이터 갱신 및 배포" → Run workflow** 로 한 번 수동 실행
5. 끝나면 `https://<아이디>.github.io/<저장소이름>/` 에서 사이트 확인

이후로는 매일 새벽 5시에 알아서 갱신돼요.

## 동작 메모
- **기간**: 120일 전에 시작한 축제부터 조회해서 진행 중인 축제도 잡아요. 끝난 지 31일 넘은 축제는 버려요.
- **축제 상세 페이지**: `scripts/build_pages.py`가 축제마다 `festival/<id>/index.html`을 만들어요.
  상세 API(소개·프로그램·사진)는 **관광공사 목록의 수정 시각(`modified`)이 바뀐 축제나 새 축제만** 다시 불러요.
  받은 상세는 `data/details/<id>.json`에 저장해 두고 재사용해요. 평소 하루 호출은 목록 6회 + 바뀐 축제 수 × 3회예요.
  한 번에 새로 받는 축제는 최대 200개(`MAX_FETCH_PER_RUN`)이고, 호출이 실패하면 그날은 저장본으로 만들어요.
- **입장료**: 별도 호출 없이 상세 정보(`usetimefestival`)에서 가져와요.
- **사이트맵**: `build_pages.py`가 메인 + 축제 페이지 전체로 `sitemap.xml`을 만들어요. 목록에서 빠진 축제 페이지는 지워요.
- **테마**: 제목 키워드(`THEMES`)로 먼저 나누고, 없으면 관광공사 분류 코드(`CODE_THEME`, `lclsSystm3`)로 정해요.
  한 축제에 여러 테마(`tags`)가 붙을 수 있고 첫 번째가 대표 테마예요. 틀린 게 보이면 키워드를 추가하면 돼요.
- **지역**: 주소 첫 단어로 분류해요(`REGIONS` 목록).
- **안전장치**: API가 0건을 돌려주거나 오류가 나면 기존 `festivals.json`을 덮어쓰지 않아요.
- **장기 행사**: 60일보다 긴 행사(상설 공연·전시 등)는 `long: true`로 표시하고, 화면에서는 기본으로 숨겨요
  ("장기 행사 포함"을 켜면 보여요).
- **확인 완료 (2026-12-02)**: 실제 키로 호출해서 557건을 받았고, 정리 후 164건이 저장됐어요.

## 수익화 아이디어 (나중에)
- 축제 카드에 근처 숙소 제휴 링크(아고다·야놀자 등) 추가
- 구글 애드센스
- 지역 축제 알림 텔레그램 채널 자동 발송
