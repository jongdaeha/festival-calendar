# 직접 쓰는 글 넣는 곳

여기에 파일을 넣고 GitHub에 올리면(또는 매일 새벽 자동 갱신 때) 페이지로 만들어져요.
GitHub 웹에서 바로 써도 돼요: 저장소 → `content/blog` 폴더 → **Add file → Create new file**.

## 블로그 글: `content/blog/<영문-이름>.md`

- 파일 이름이 주소가 돼요. `hwacheon-guide.md` → `gabolkka.com/blog/hwacheon-guide/`
  - 영문 소문자, 숫자, `-` 만 쓰세요.
  - `_` 로 시작하는 파일은 페이지로 만들지 않아요.
- 맨 위 `---` 사이에 제목, 날짜, 요약을 써요. `draft: true` 를 넣으면 아직 올리지 않아요.
- 글 본문에 `[[축제:번호]]` 를 넣으면, 그 축제 상세 페이지에 이 글로 가는 링크 박스가 자동으로 생겨요.
  - 맨 위 `---` 사이에 `tip-번호: 한 줄 팁` 을 적으면 박스에 팁도 보여 주고, 제목이 "가볼까가 직접 다녀왔어요"로 바뀌어요.
  - 예: `tip-1095732: 토요일 저녁엔 입장 대기 2시간, 평일 저녁엔 바로 입장했어요.`
- 블로그 글이 하나라도 있어야 메뉴에 **블로그**가 나타나요.
- `_template.md` 를 복사해서 시작하면 편해요.
- 미리보기: `PREVIEW_DRAFTS=1 python scripts/build_pages.py` 로 만들면 초안도 페이지가 돼요 (올리기 전에 원래대로 다시 만들 것).

### 쓸 수 있는 문법

| 쓰는 법 | 결과 |
|---|---|
| `## 소제목`, `### 작은 제목` | 제목 |
| `**굵게**` | **굵게** |
| `[링크 글자](https://...)` | 링크 |
| `- 항목` / `1. 항목` | 목록 |
| `> 인용` | 인용문 |
| `![사진 설명](/images/파일.jpg)` | 사진 (사진 파일은 `images/` 폴더에) |
| `[[축제:507599]]` | 축제 카드 (숫자는 축제 페이지 주소의 번호) |
| `\| 제목 \| 제목 \|` 다음 줄 `\|---\|---\|` | 표 (휴대폰에서는 옆으로 밀어서 봄) |
| 목록 앞에 공백 2칸 `  - 항목` | 하위 항목 |

## 모아보기 소개글: `content/intro/<페이지>.md`

월별, 지역별, 테마별 페이지 맨 위에 직접 쓴 소개를 붙여요. 없으면 자동 요약만 나와요.

| 파일 이름 | 붙는 페이지 |
|---|---|
| `month-2026-12.md` | /month/2026-12/ |
| `region-seoul.md` | /region/seoul/ |
| `theme-winter.md` | /theme/winter/ |

지역 이름: seoul busan daegu incheon gwangju daejeon ulsan sejong gyeonggi gangwon chungbuk chungnam jeonbuk jeonnam gyeongbuk gyeongnam jeju
테마 이름: xmas light winter food perform exhibit tradition nature sport etc

## 좋은 글을 쓰는 요령 (애드센스 심사 기준)

- 다른 사이트에 없는 내용을 담아요. 직접 가본 경험, 찍은 사진, 비교, 추천 이유처럼요.
- 글 하나에 1,000자 이상, 소제목으로 나눠서 읽기 쉽게 써요.
- 관광공사 소개글이나 다른 블로그 글을 그대로 옮기지 않아요.
- AI로 초안을 써도 되지만, 본인 경험과 판단을 꼭 더해요.
