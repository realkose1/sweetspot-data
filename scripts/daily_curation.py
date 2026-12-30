#!/usr/bin/env python3
"""몇관몇열 큐레이션 데이터 일일 자동 점검 (GitHub Actions에서 매일 실행).

Claude API(웹 검색 포함)로 curated.json의 영화 데이터를 사실 확인하고,
공식 출처로 확인된 변경만 적용한 뒤 dataTimestamp를 갱신한다.

안전 장치 (앱 쪽 CuratedFeedValidator와 같은 정신):
- 영화(works)의 허용된 필드만 수정 가능. 상영관(halls) 데이터·영화 삭제는 자동화 범위 밖.
- 모든 변경은 스크립트가 재검증 (필드 화이트리스트, 날짜 형식, 알려진 포맷 코드).
- 한 번에 MAX_CHANGES개 초과 변경 제안 시 전체 거부 (모델 폭주 방어).
- 파싱/검증 실패 시 아무것도 쓰지 않고 실패 종료 → Actions 로그에 표시.

## 작품 추가 (2026-09-20~, docs/screening-contract.md "봇 동작" 2)

`screening.py`가 KOBIS에서 프리미엄 접미사로 걸렸는데 `kobis_movies.json`에 없는
`movieCd`를 후보로 넘긴다. 예전에는 프롬프트가 작품 추가를 아예 금지했지만, 이제는
하루 최대 MAX_ADDITIONS편까지 **극장 수가 많은 후보부터** 추가할 수 있다.

추가는 프롬프트의 부탁이 아니라 `validate_additions()`가 보증한다. 필수 필드가
하나라도 비면 그 추가는 거부된다 — 특히 `tmdbId`는 TMDB 검색으로 확정된 정수여야
한다. 이것이 **콘서트 실황·라이브뷰잉·스포츠 중계를 걸러내는 실질적인 장치**다.
KOBIS 특수관 편성의 상당수가 그런 콘텐츠이고(아이유 콘서트가 26개 극장의 IMAX·
ScreenX·4DX에 걸려 있었다), 그것들은 TMDB 영화 DB에 없다.

후보는 처리(추가 또는 이유를 달아 거절)하면 `screening_state.json`의
`handledCandidates`에 날짜와 함께 남아 일정 기간 다시 제안되지 않는다. 모델이
아무 판단도 하지 않은 후보도 "확인되지 않음"으로 처리 기록을 남긴다 — 그러지
않으면 같은 후보로 매일 유료 단계가 켜진다.

## 배지는 KOBIS 관측으로만 (2026-09-24~)

그날 봇이 KOBIS에서 SUPERPLEX 1곳만 잡힌 `residentevil`을 배지 다섯 개
(IMAX190·DOLBY·4DX·SCREENX·DOLBYVISION)와 "IMAX·돌비 시네마·4DX·ScreenX 특별관으로
동시 개봉했어요" 훅으로 추가했다. 전부 지어낸 것이었다. 검증기가 "badges ⊇ 관측"만
봤기 때문에 남는 배지가 통과했고, 배지 다섯 개가 1.0 앱의 배지 줄을 넘쳐 영화 탭
레이아웃을 모든 사용자에게서 깨뜨렸다. 이제 검증기가 강제한다(프롬프트는 부탁):

- 새 작품: badges == 그 movieCd의 프리미엄 접미사 관측 집합 (`premiumFormats`). 정확히.
- 기존 작품: 늘어난 배지마다 screening.py가 남긴 관측(`observedPremiumFormats`)에 있어야 한다.
- 작품 배지에 SUPERPLEX·DOLBYVISION 금지(관 속성), 최대 4개, recommendedFormat ∈ badges,
  hook·meta가 badges에 없는 포맷을 이름으로 부르면 거부 — `audit_feed.work_problems`.

## 개봉 전 작품은 한국 공지 근거로도 (2026-12-07~)

KOBIS 창은 개봉 이틀 전부터만 보이므로 위 규칙만으로는 개봉 예정작이 앱의 "개봉
카운트다운"에 들어갈 수 없다. 그래서 **개봉일이 오늘보다 뒤인 작품에 한해서** 한국
상영 공지를 배지 근거로 받는다. 위 사고가 다시 나지 않게, 근거는 모델의 말이 아니라
파이썬이 그 URL을 직접 받아 확인한 것만 친다(upcoming.py 머리말 "근거 검증"):

- 새 개봉 예정작(`upcomingAdditions`): precheck가 TMDB discover로 찾아 title(koTitle)·en·
  date·run·genre까지 확정해 둔 후보만. 그 값들은 모델 응답이 아니라 후보 값으로 덮어쓴다
  — 근거는 후보 A의 제목으로 확인하고 표시는 모델이 쓴 B의 제목으로 나가는 일이 없게.
  badges = 검증을 통과한 포맷만(`validate_upcoming_additions`). 남는 것이 없으면 거절 →
  7일 뒤 재제안. 한 번에 MAX_UPCOMING_ADDITIONS편.
- 피드에 이미 있는 미개봉 작품의 배지 증가: KOBIS 관측 **또는** 검증된 공지. "미개봉"은
  원래 date와 **이번 응답이 바꾼 date** 둘 다 오늘보다 뒤일 때만이다 — 같은 응답에서
  개봉일을 오늘 이전으로 고치면서 공지 근거 배지를 다는 길을 막는다(`prerelease_ids`).
  검증 못 한 포맷은 버리고, 그 때문에 그 작품이 작품 규칙(배지 상한·추천 포맷·hook·meta
  불변식)에 어긋나면 그 작품의 변경만 통째로 뺀다(`screen_prerelease_badge_changes`) —
  페이지 하나를 못 받았다고 그날 다른 작품의 변경까지 버리지 않는다.
- 개봉한 작품은 위 "KOBIS 관측으로만" 그대로다.
- 통과한 근거 중 **최종 피드 badges에 남은 포맷**만 announced_formats.json에 남는다.

모델 응답의 항목 하나가 모양이 틀려도(format이 목록, value가 숫자 등) 그 항목만
거절하고 이유를 남긴다. 첫 판에서는 그런 항목 하나가 TypeError로 실행 전체를 죽여
감사·커밋까지 건너뛰었다(codex 검토). 개봉한 작품의 규칙 위반(관측 없는 배지 등)은
예전처럼 전체 거부다 — 그건 모양이 아니라 내용이 틀린 것이고, 09-24 사고 이후 빨간
실행으로 드러나게 둔 것이다.

## 이미 있는 작품에는 매핑만 (2026-12-07~)

후보를 TMDB로 확정한 tmdbId가 이미 피드에 있으면 그건 새 작품이 아니라 movieCd
매핑이 빠진 작품이다(개봉 예정작은 movieCd 없이 먼저 들어온다). 모델에게 넘기지
않고 매핑한다 — `screening.automap_known_works`. 보통은 precheck가 Claude 없이
먼저 끝내 두고, 여기서는 그날 precheck가 TMDB를 못 불렀을 때의 두 번째 그물이다.
이 그물이 실패해도(깨진 kobis_movies.json 등) 경고만 남기고 큐레이션은 계속한다.
신규 추가 후보도 프롬프트에 싣기 전에 kobis_movies.json의 매핑·ignore와 대조해
뺀다(오래된 후보 파일 대비, `taken_movie_cds`).

같은 작품·같은 필드의 변경이 여럿이면 마지막 값 하나로 접은 뒤 검증하고 이슈를
쓴다(`fold_changes`) — 되돌린 중간값이 이슈에 남지 않게.
"""

import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from anthropic import Anthropic

import audit_feed
import screening
import tmdb_resolve
import upcoming

KST = timezone(timedelta(hours=9))
REPO_ROOT = Path(__file__).resolve().parent.parent
CURATED = REPO_ROOT / "curated.json"

# ios/Sources/Models/FormatData.swift의 FormatCode raw value와 동일해야 한다.
# DOLBYVISION은 2026-09-20에 추가했다 — 돌비 시네마 전용관이 아닌 Dolby Atmos관
# 코드이고, screening.py가 그 관의 상영을 이 코드로 낸다. 앱 enum에는 원래 있었다.
KNOWN_CODES = {"IMAX43", "IMAX190", "DOLBY", "DOLBYVISION", "SCREENX", "4DX",
               "SUPERPLEX", "STD"}
# 관이 그런 관이라서 붙는 포맷. 작품의 속성이 아니므로 "작품 배지가 KOBIS에서 본
# 포맷을 모두 포함해야 한다"는 규칙에서 빼 준다 (계약 "관 속성 포맷" 절).
HALL_ATTRIBUTE_CODES = {"SUPERPLEX", "DOLBYVISION"}
# 작품 배지로 쓸 수 없는 코드와 개수 상한 — 발행 감사(audit_feed.py)와 같은 값.
FORBIDDEN_WORK_BADGES = set(audit_feed.FORBIDDEN_WORK_BADGES)
MAX_BADGES = audit_feed.MAX_BADGES
MUTABLE_FIELDS = {"date", "run", "meta", "hook", "open", "premiumEnd", "badges", "recommendedFormat"}
DATE_FIELDS = {"date", "premiumEnd"}
NULLABLE_FIELDS = {"date", "run", "hook", "open", "premiumEnd"}
MAX_CHANGES = 6
# 추가 1편에 웹검색이 여럿 든다(개봉일·상영시간·TMDB id·hook 근거). 검색 상한이
# 6회이므로 하루 2편이 현실적인 한계다. 남은 후보는 다음 실행으로 넘긴다.
MAX_ADDITIONS = 2
# 개봉 예정작(공지 근거) 추가 상한. KOBIS 후보 추가(MAX_ADDITIONS)와 따로 센다 —
# 두 경로의 근거 확인 방식이 다르고, 한쪽 후보가 다른 쪽 자리를 먹지 않게 하려는 것.
# 2편이면 하루 최대 4편이 늘지만, 개봉 예정 후보는 "처음 볼 때"와 주 1회 재제안에만
# 실리므로 실제로는 드물다.
MAX_UPCOMING_ADDITIONS = 2
# 웹 검색 상한. 기본 6회(2026-08 첫 실행에서 12회에 입력 ~33만 토큰 → 6회로 묶음).
# 개봉 예정 후보가 실린 날만 후보당 1회 늘린다(최대 upcoming.MAX_OFFER=3 → 9회).
# 후보 하나에 "작품명 IMAX 개봉" 같은 한국어 검색 1~2회면 공지를 찾거나 없음을
# 확인할 수 있고, 검색 1회는 $0.01 + 결과 토큰(캐시 읽기 단가)으로 회당 $0.02~0.04다.
# 최악에도 실행당 +$0.1 남짓이고, 그런 날은 "처음 보는 개봉 예정작"이 있는 날과
# 주 1회 재제안이 겹친 날뿐이다.
BASE_WEB_SEARCHES = 6
UPCOMING_SEARCHES_PER_CANDIDATE = 1
DATE_RE = re.compile(r"^\d{4}\.\d{2}\.\d{2}$")
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
SLUG_RE = re.compile(r"[^a-z0-9]+")
# 추가 시 모델이 반드시 채워야 하는 필드. 하나라도 비면 그 추가를 거부한다.
ADDITION_REQUIRED = ("movieCd", "title", "en", "date", "run", "genre", "meta",
                     "badges", "recommendedFormat", "hook", "tmdbId", "pc1", "pc2")
# 개봉 예정작 추가의 필수 필드. title·en·run·genre는 모델 값이 아니라 TMDB 확정값을 쓰므로
# 여기 없다(run·genre는 개봉 두 달 전이면 TMDB에 없을 수 있다 — 앱에서 optional).
UPCOMING_REQUIRED = ("tmdbId", "date", "meta", "badges", "recommendedFormat",
                     "hook", "pc1", "pc2", "evidence")

# kobis_movies.json 쓰기와 이슈 파일은 screening.py로 옮겼다 — precheck(무료 단계)도
# 자동 매핑에 같은 함수를 쓰는데, 이 모듈은 anthropic SDK를 import한다.
add_movie_mapping = screening.add_movie_mapping
record_changes = screening.record_changes


def slug_from_en(en: str) -> str:
    """영문 제목 → 소문자 ascii work id. 기존 id 규칙을 그대로 재현한다
    ("TOY STORY 5" → toystory5, "KING'S WARDEN" → kingswarden)."""
    return SLUG_RE.sub("", (en or "").lower())


def is_unreleased(work: dict, today) -> bool:
    """개봉일이 오늘보다 뒤인가. 개봉일이 없거나 today가 없으면 False(= 개봉한 쪽 규칙)."""
    if today is None:
        return False
    release = screening.parse_curated_date(work.get("date"))
    return bool(release and release > today)


def prerelease_ids(changes: list, works_by_id: dict, today) -> set:
    """공지 근거 배지를 받을 수 있는 작품 — 원래 date와 이번 응답의 date 변경값이
    **모두** 오늘보다 뒤인 것. date 변경을 null이나 이상한 값으로 하면 빠진다.

    codex 검토에서 재현된 길: 12월 9일 개봉 작품의 date를 같은 응답에서 12월 6일로
    고치면서 IMAX를 공지 근거로 더하면, 원래 date로만 판단해 통과했고 최종 피드에는
    이미 개봉한 작품이 KOBIS 관측 없는 배지를 달고 나갔다.
    """
    if today is None:
        return set()
    out = {wid for wid, w in works_by_id.items() if is_unreleased(w, today)}
    for ch in changes or []:
        if not isinstance(ch, dict) or ch.get("field") != "date" or ch.get("workId") not in out:
            continue
        value = ch.get("value")
        new = screening.parse_curated_date(value) if isinstance(value, str) else None
        if not (new and new > today):
            out.discard(ch["workId"])
    return out


def _as_list(v) -> list:
    return v if isinstance(v, list) else []


def sanitize_changes(changes) -> tuple:
    """모양이 틀린 변경을 걸러 낸다. (남길 것, [(대상, 이유)]).

    모양이 틀린 항목이 있는 작품은 그 작품의 변경을 **전부** 뺀다 — 같은 작품의
    badges만 빠지고 hook만 남으면 hook이 없는 포맷을 부르게 되는 식으로 반쪽 상태가
    생긴다. workId조차 읽을 수 없는 항목은 그 항목만 뺀다.
    """
    if not isinstance(changes, list):
        return [], ([("changes", f"목록이 아님({type(changes).__name__})")] if changes else [])
    bad_works, dropped = {}, []
    for ch in changes:
        if not isinstance(ch, dict):
            dropped.append(("?", f"변경 항목이 객체가 아님: {ch!r}"[:200]))
            continue
        wid, field, value = ch.get("workId"), ch.get("field"), ch.get("value")
        if not isinstance(wid, str):
            dropped.append(("?", f"workId가 문자열이 아님: {wid!r}"[:200]))
            continue
        why = None
        if not isinstance(field, str):
            why = f"field가 문자열이 아님: {field!r}"
        elif not isinstance(ch.get("source"), str):
            why = f"{field}: source가 문자열이 아님"
        elif field == "badges":
            if not (isinstance(value, list) and all(isinstance(v, str) for v in value)):
                why = f"badges 값이 문자열 목록이 아님: {value!r}"
        elif value is not None and not isinstance(value, str):
            why = f"{field} 값이 문자열이 아님: {value!r}"
        if why and wid not in bad_works:
            bad_works[wid] = why[:200]
    kept = []
    for ch in changes:
        if not isinstance(ch, dict) or not isinstance(ch.get("workId"), str):
            continue
        if ch["workId"] in bad_works:
            continue
        kept.append(ch)
    dropped.extend((wid, f"그 작품의 변경 전부 뺌 — {why}") for wid, why in bad_works.items())
    return kept, dropped


def fold_changes(changes: list, works_by_id: dict) -> tuple:
    """같은 작품·같은 필드의 변경이 여럿이면 마지막 값 하나로 접는다. (접은 목록, 알림).

    첫 판은 변경을 차례로 반영하며 하나마다 이슈 항목을 만들어, `STD → IMAX190 → STD`
    처럼 되돌린 중간값이 이슈 `value`에 남았다(codex 2차 검토). 접은 변경은 마지막
    변경의 자리·값·이유·출처를 쓰고 근거(evidence)는 모두 모은다 — 앞 변경에서 근거를
    댄 포맷이 마지막 값에 남아 있을 수 있다. 접은 값이 지금 값과 같으면 뺀다.
    sanitize_changes를 지난 목록(workId·field가 문자열)을 받는다.
    """
    groups: dict = {}
    for i, ch in enumerate(changes):
        groups.setdefault((ch["workId"], ch["field"]), []).append(i)
    keep, notes = {}, []
    for (wid, field), idx in groups.items():
        last = changes[idx[-1]]
        if len(idx) == 1:
            keep[idx[-1]] = last
            continue
        merged = dict(last)
        evidence = [e for i in idx if isinstance(changes[i].get("evidence"), list)
                    for e in changes[i]["evidence"]]
        if evidence:
            merged["evidence"] = evidence
        if wid in works_by_id and merged.get("value") == works_by_id[wid].get(field):
            notes.append(f"{wid}.{field}: 변경 {len(idx)}건이 지금 값으로 돌아옴 — 뺌")
            continue
        notes.append(f"{wid}.{field}: 변경 {len(idx)}건을 마지막 값으로 접음")
        keep[idx[-1]] = merged
    return [keep[i] for i in sorted(keep)], notes


def taken_movie_cds(path: Path = None) -> "dict | None":
    """kobis_movies.json에서 이미 주인이 있는 movieCd → workId(ignore는 "").
    파일을 못 읽거나 모양이 틀리면 None — 호출한 쪽이 후보를 보류한다."""
    try:
        doc = json.loads((path or screening.MOVIES_MAP).read_text(encoding="utf-8"))
        works = doc.get("works") or {}
        if not isinstance(works, dict):
            return None
        taken = {cd: "" for cd in screening.build_ignore_set(doc)}
        for wid, spec in works.items():
            if isinstance(spec, dict) and spec.get("movieCd") is not None:
                taken[str(spec["movieCd"])] = wid
        return taken
    except (OSError, ValueError, AttributeError, TypeError):
        return None


def _as_int(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def _evidence_rules() -> str:
    return f"""## 개봉 전 공지 근거 (evidence) 규칙

개봉 전 작품은 KOBIS 편성이 아직 없으므로, 배지를 **한국 상영 공지**로만 정합니다.
배지에 넣는 포맷마다 근거 하나: `{{"format": "IMAX190", "source": "https://...", "quote": "..."}}`

- 근거가 되는 것: CGV·롯데시네마·메가박스 공지, IMAX·배급사 보도자료, 국내 언론 기사 중
  **한국에서 그 포맷으로 상영·개봉한다**는 문장.
- 근거가 아닌 것: "Filmed for IMAX"·IMAX 카메라 촬영 같은 제작 사실, 북미·미국·해외 개봉,
  해외 기사, 루머·전망 기사, "IMAX 상영 없이"처럼 **그 포맷으로 상영하지 않는다**는 문장.
  "특별관 동시 개봉"이라는 말만 있고 포맷 이름이 없으면 근거가 아닙니다.
- `quote`는 그 페이지 본문에서 **한 글자도 바꾸지 않고** 옮긴 한 문장({upcoming.QUOTE_MIN_CHARS}~{upcoming.QUOTE_MAX_CHARS}자)입니다.
  **한 문장 안에** 세 가지가 모두 있어야 합니다: ① 작품 제목(한국어나 영어), ② 그 포맷 이름(IMAX/아이맥스,
  돌비 시네마/Dolby Cinema, 4DX/MX4D/4D, ScreenX/스크린X), ③ 상영·개봉을 말하는 말("개봉", "상영",
  "예매", "선보인다", "관객을 만난다" 등). 제목이 앞 문장에만 있으면 근거가 아닙니다.
  메뉴·태그 문구는 근거가 아닙니다. 번역·요약·말줄임 금지. 문장을 중간에서 자르지 말고 **문장 전체**를
  옮기세요. 두 문장을 이어 붙이면 근거가 아닙니다.
- 검증기가 `source`를 직접 내려받아 quote가 본문에 그대로 있는지 보고, 위 세 가지와 함께 **quote가 든
  문장 전체**에서 포맷 이름 바로 앞뒤의 부정 표현(없이·제외·취소 등)과 해외 지역(북미·미국·중국·일본·
  유럽·프랑스·영국 같은 해외 나라 이름, 해외·글로벌 등)이 없는지 봅니다. quote에 "국내"·"한국"이 없으면 페이지가 한국어 기사여야 합니다. 어긋나면 그 포맷은 버립니다.
- 자바스크립트로 그리는 예매·이벤트 페이지는 검증기가 본문을 읽지 못합니다.
  **본문이 HTML에 그대로 있는 국내 기사·보도자료**를 우선하세요.
- IMAX는 기본 `IMAX190`. `IMAX43`은 quote가 **1.43:1 상영을 직접** 말할 때만입니다("1.43:1"·"1.43 대 1"
  같은 화면비 표기. "용산"만으로는 안 됩니다). 개봉 후에는 KOBIS 편성으로 IMAX43이 붙으니 애매하면 IMAX190으로 두세요.
- `DOLBY`는 **돌비 시네마**만입니다. "돌비 애트모스"는 관 속성이라 근거가 아닙니다.
  4DX·MX4D·4D 상영 → `4DX`. ScreenX → `SCREENX`.
- 같은 응답에서 그 작품의 `date`를 오늘 이전으로 바꾸면 공지 근거 배지는 받지 않습니다(이미 개봉한 작품은 KOBIS 편성만 근거).
- hook은 근거로 확인된 사실 한 문장이고, badges에 없는 포맷의 이름을 쓰지 않습니다."""


def _upcoming_section(upcoming_candidates: list, today: datetime, horizon: int) -> str:
    lo = (today + timedelta(days=1)).strftime("%Y.%m.%d")
    hi = (today + timedelta(days=horizon)).strftime("%Y.%m.%d")
    up_json = json.dumps(upcoming_candidates, ensure_ascii=False, indent=1)
    return f"""## 개봉 예정 후보 (작품 추가 검토 — 개봉 전)

아래는 TMDB가 한국 극장 개봉일(type 3)을 {lo}~{hi} 사이로 잡고 있는 화제작 중 위 목록에 없는
것입니다. KOBIS 상영표는 개봉 이틀 전에야 보이므로, 이 작품들은 위 "공지 근거"로만 배지를 답니다.
`tmdbId`·`en`·`date`·`run`·`genre`는 **TMDB API로 이미 확정한 값**입니다 — 검색하지 말고 그대로
옮겨 적으세요. 검증기는 그 값들을 위 값으로 씁니다.

{up_json}

- **한 번에 최대 {MAX_UPCOMING_ADDITIONS}편.** date가 이른 것부터 봅니다. 후보당 웹 검색 1~2회면 충분합니다
  ("작품명 IMAX 개봉"처럼 한국어로).
- 근거가 있는 포맷이 **하나도 없으면** 추가하지 말고 `upcomingRejected`에 이유를 적으세요. 아직 한국
  공지가 없는 것은 정상이고, 7일 뒤 다시 올라옵니다. 근거 없이 배지를 짐작해 넣지 마세요.
- 필드: `tmdbId` · `title`(koTitle 그대로 — 검증기가 koTitle로 덮어씁니다) · `date` · `meta`("`date` 개봉 · `run` · 장르", run이 null이면
  "`date` 개봉 · 장르") · `badges`(근거가 있는 포맷만. STD·SUPERPLEX·DOLBYVISION 금지, 최대 {MAX_BADGES}개) ·
  `recommendedFormat`(badges 안의 값) · `hook` · `pc1`·`pc2` · `evidence`(badges의 포맷마다 하나) ·
  `source`(대표 근거 URL) · `open`(체인이 예매 오픈을 공지했을 때만 한 줄, 아니면 null).
- 추가하지 않은 후보는 **전부** `upcomingRejected`에 `{{"tmdbId": 123, "reason": "..."}}`로 적으세요."""


def build_prompt(works: list, candidates: list, today: datetime,
                 observed_by_work: dict = None, upcoming_candidates: list = None,
                 unreleased_ids: list = None, web_searches: int = BASE_WEB_SEARCHES,
                 horizon: int = upcoming.DEFAULT_HORIZON_DAYS) -> str:
    works_json = json.dumps(works, ensure_ascii=False, indent=1)
    cand_json = json.dumps(candidates, ensure_ascii=False, indent=1)
    observed_json = json.dumps(observed_by_work or {}, ensure_ascii=False)
    upcoming_candidates = upcoming_candidates or []
    unreleased_ids = unreleased_ids or []
    # 개봉 전 규칙은 해당 작품이 있는 날만 싣는다 — 프롬프트가 길수록 검색마다 다시
    # 읽히는 입력이 는다(캐시돼도 0은 아니다).
    prerelease_rule = ""
    if unreleased_ids:
        prerelease_rule = f"""
   **예외 — 미개봉 작품** ({', '.join(unreleased_ids)}): 아직 KOBIS 편성이 보이지 않는 작품입니다.
   이 작품들은 **한국 상영 공지**가 있으면 배지를 늘릴 수 있습니다. 그 badges 변경에는 새로 더하는
   포맷마다 `evidence`를 붙입니다(아래 "개봉 전 공지 근거" 규칙). 검증을 통과하지 못한 포맷은 버려지고,
   그 때문에 같은 작품의 hook·recommendedFormat이 규칙에 어긋나면 그 작품의 변경 전체가 빠집니다."""
    evidence_rules = _evidence_rules() + "\n\n---\n\n" if (unreleased_ids or upcoming_candidates) else ""
    upcoming_section = (_upcoming_section(upcoming_candidates, today, horizon) + "\n\n---\n\n"
                        if upcoming_candidates else "")
    return f"""당신은 한국 특수 상영관(IMAX · 돌비 시네마 · ScreenX · 4DX) 정보 앱 '몇관몇열'의 데이터 큐레이터입니다.
오늘 날짜: {today.strftime('%Y년 %m월 %d일')} (KST)

아래는 현재 발행 중인 영화 데이터입니다:

{works_json}

임무: 웹 검색으로 아래 항목을 확인하고, 변경이 필요한 필드만 제안하세요.

1. premiumEnd — 각 영화의 특수관 상영 종료가 극장 체인(CGV · 롯데시네마 · 메가박스) 공지나 공식 보도로 **명시적으로** 확인된 경우에만 "yyyy.MM.dd"로 설정합니다. 스크린 수 감소, 예매율, 추측으로는 절대 설정하지 않습니다.
2. date — 미개봉작의 개봉일이 공식적으로 변경/확정된 경우 "yyyy.MM.dd"로 수정합니다.
3. hook — 아래 두 경우에 씁니다. 한 문장, 담백하게.
   (a) 현재 문구가 사실과 어긋나게 된 경우 갱신 (예: 이미 종료된 IMAX 상영을 '상영 중'처럼 표현).
   (b) **badges를 STD에서 특수관 포맷으로 올리는 경우, 같은 응답에서 hook도 반드시 함께 제안합니다.**
       앱은 특수관 목록의 각 작품 아래에 이 한 줄을 띄웁니다. 배지만 올리고 hook을 비워두면
       그 작품만 설명 없이 덩그러니 놓입니다. hook이 비어도 되는 것은 badges가 STD일 때뿐입니다.
       내용은 "어느 포맷으로 볼지" 판단에 도움이 되는 확인된 사실이어야 합니다 — 확정된 개봉 포맷,
       촬영·마스터링 방식, 화면비 같은 것. 홍보 문구나 줄거리 요약이 아닙니다.
4. badges / recommendedFormat — **배지는 KOBIS 편성 관측에서만 옵니다.** 기존 작품에 배지를 추가할 수
   있는 것은 아래 "KOBIS 관측" 목록에 그 작품의 그 코드가 있을 때뿐입니다. 뉴스·보도자료·예매 페이지·
   "특별관 동시 개봉" 같은 기사 문구로 포맷을 추론하지 마세요. 목록에 없는 코드를 넣으면 발행 전체가
   거부됩니다.{prerelease_rule}
   KOBIS 관측(작품별, 프리미엄 접미사로 실제 편성된 포맷): {observed_json}
   badges 값은 다음 코드만 사용: IMAX43, IMAX190, DOLBY, SCREENX, 4DX, STD.
   **SUPERPLEX·DOLBYVISION은 작품 배지로 쓸 수 없습니다** — 관이 그런 관이라는 뜻이지 작품의 포맷이 아닙니다.
   **배지는 작품당 최대 {MAX_BADGES}개입니다** — 앱의 배지 줄이 그 이상을 담지 못합니다.
   recommendedFormat은 badges 안의 값이어야 합니다("일반관으로 충분"이라는 판단일 때만 STD).
   **badges는 줄어들지 않습니다** — 상영이 끝난 것은 배지를 지우는 게 아니라 premiumEnd로 적습니다(이력).
   검증기가 이것을 강제하므로 기존 값을 뺀 badges를 제안하면 발행 전체가 실패합니다.
5. meta — 카드에 그대로 찍히는 한 줄이며 `날짜 개봉 · 상영시간 · 장르` 형식입니다(예: "2026.08.05 개봉 · 172분 · 액션/어드벤처").
   date를 바꾸면 meta의 날짜도 같은 값으로 맞추고, badges를 STD에서 올리면 meta에 남아 있는
   "일반관" 표기를 실제 상영시간·장르로 바꿉니다. **meta는 badges와 모순되면 안 됩니다** —
   특수관 배지를 단 작품의 meta가 "일반관"이라고 말하는 상태가 실제로 있었습니다.

절대 규칙:
- **hook과 meta는 badges에 없는 포맷을 이름으로 부르지 않습니다.** IMAX/아이맥스, 돌비/Dolby, 4DX,
  ScreenX/스크린X를 적으려면 그 포맷이 그 작품의 badges에 있어야 합니다. 검증기가 거부합니다.
- 확인되지 않은 정보는 절대 만들지 않습니다. 불확실하면 변경하지 않습니다. "변경 없음"이 완벽하게 정상적인 결과입니다.
- 출처 URL이 없는 변경은 제안하지 않습니다.
- 영화 **삭제**와 상영관(halls) 데이터는 이 자동화의 범위 밖입니다. 상영관 개·폐관 소식은 notices에만 적으세요.
- 뉴스 기사·블로그 문장을 그대로 옮기지 않습니다. 사실만 추려 새로 씁니다.
- 웹 검색은 최대 {web_searches}회입니다. 여러 작품을 한 검색어로 묶는 등 꼭 필요한 확인에만 아껴 쓰세요. 검색으로 확인 못 한 작품은 변경하지 않으면 됩니다.

---

## KOBIS 특수관 후보 (작품 추가 검토)

아래는 어제·오늘·내일 전국 특수관 편성에서 `(IMAX)`·`(4D)`·`(ScreenX)`·`(DOLBYCINEMA)` 접미사로
실제로 잡혔는데 위 목록에 없는 콘텐츠입니다. `formats`는 KOBIS에서 프리미엄 접미사로 관측된 포맷 —
**그 작품의 badges가 될 수 있는 유일한 값**입니다. `theaterCount`는 그 편성이 걸린 극장 수입니다(많을수록
큰 편성). 나머지 필드는 **TMDB API로 이미 확정한 값**입니다.

{cand_json}

**`tmdbId`·`en`·`date`·`run`·`genre`는 이미 TMDB API로 확정해 위에 적어 두었습니다.**
그 다섯 개는 **그대로 옮겨 적으세요.** 검색해서 확인하지 마세요 — 이미 확인된 값이고,
검증기가 `tmdbId`와 `date`가 위 값과 다르면 그 추가를 거부합니다. 웹 검색 예산은
`hook`과 `meta`에만 쓰면 됩니다.

이 중 **영화인 것만** `additions`로 추가하세요. 규칙:

- **한 번에 최대 {MAX_ADDITIONS}편.** theaterCount가 큰 것부터 봅니다.
- **영화가 아닌 것은 추가하지 않습니다.** 콘서트 실황·라이브뷰잉·뮤지컬·스포츠 중계·팬미팅은
  이 앱의 대상이 아닙니다. TMDB에 있다고 영화인 것은 아닙니다 — 콘서트 실황도 TMDB에 등재된
  것이 있습니다. 위 `genre`와 제목을 보고 판단하세요.
- 추가할 작품마다 아래를 모두 채웁니다. 하나라도 확인 못 하면 그 작품은 넣지 말고 `rejected`에
  이유를 적으세요. 검증기가 빈 필드를 거부하므로 "일단 넣고 나중에"는 불가능합니다.
  - `movieCd`·`tmdbId`·`en`·`date`·`run`·`genre` — **위 값을 그대로.**
  - `title` — 한국어 제목. 위 `koTitle`을 쓰되, KOBIS 표기(`kobisNm`)가 이번 편성을 더 잘
    설명하면(예: 재개봉 행사명) 그쪽을 써도 됩니다.
  - `meta` — "`date` 개봉 · `run` · 장르" 형식. 반드시 `date`로 시작해야 합니다.
    `reReleaseDate`가 있으면 "`date` 개봉(`reReleaseDate` 재개봉) · …"처럼 적습니다.
  - `badges` — 위 후보의 `formats`와 **정확히 같게** 적습니다. 빼지도 더하지도 마세요. 뉴스에서
    "IMAX·4DX 동시 개봉"을 읽었더라도 `formats`에 없으면 넣지 않습니다 — 검증기가 그 추가를 거부합니다.
    `formats`가 {MAX_BADGES}개를 넘으면 그 작품은 `rejected`로 넘기세요(사람이 고릅니다).
  - `recommendedFormat` — `badges` 안의 값 하나.
  - **재개봉작이면** `date`는 그대로 **원래** 한국 개봉일입니다(위 값). 재개봉 날짜는
    `reReleaseDate`에 있을 때만 쓰고, 없으면 meta·hook에 날짜 없이 "재개봉"만 적습니다.
    재개봉 날짜를 새로 만들어 넣지 않습니다.
  - `dateType`이 3이 아니면(2=디지털/1=시사회) 한국 *극장* 개봉일이 TMDB에 없다는 뜻입니다.
    그 경우 meta에 개봉일을 단정하지 말고 `rejected`로 넘기는 편이 낫습니다.
  - `hook` — 웹으로 확인된 한 문장. "어느 포맷으로 볼지" 판단에 쓰이는 사실만(촬영 포맷,
    마스터링, 화면비). 홍보 문구·줄거리 금지. 비울 수 없습니다. `badges`에 없는 포맷의 이름을
    쓰지 않습니다("IMAX·4DX 특별관으로 동시 개봉" 같은 문장은 badges가 그 포맷을 모두 담을 때만).
  - `pc1`·`pc2` — 카드 배경 그라디언트용 어두운 hex 2개("#1b3550" 형식). 포스터 색감에서 고르면
    됩니다. 사실 주장이 아니므로 판단해서 채우세요.
  - `source` — 근거 URL 하나.
- 추가하지 않기로 한 후보는 **전부** `rejected`에 `{{"movieCd": "...", "reason": "..."}}`로 적으세요.
  이유가 남지 않으면 같은 후보가 매일 다시 올라옵니다.

---

{evidence_rules}{upcoming_section}응답 마지막에 아래 형식의 json 코드블록을 정확히 하나만 출력하세요:

```json
{{"changes": [{{"workId": "...", "field": "...", "value": "...", "reason": "...", "source": "https://...", "evidence": [{{"format": "...", "source": "https://...", "quote": "..."}}]}}],
 "additions": [{{"movieCd": "...", "title": "...", "en": "...", "date": "yyyy.MM.dd", "run": "...", "genre": "...", "meta": "...", "badges": ["..."], "recommendedFormat": "...", "hook": "...", "tmdbId": 123456, "pc1": "#______", "pc2": "#______", "reason": "...", "source": "https://..."}}],
 "rejected": [{{"movieCd": "...", "reason": "..."}}],
 "upcomingAdditions": [{{"tmdbId": 123456, "title": "...", "en": "...", "date": "yyyy.MM.dd", "run": null, "genre": "...", "meta": "...", "badges": ["..."], "recommendedFormat": "...", "hook": "...", "pc1": "#______", "pc2": "#______", "open": null, "evidence": [{{"format": "...", "source": "https://...", "quote": "..."}}], "reason": "...", "source": "https://..."}}],
 "upcomingRejected": [{{"tmdbId": 123456, "reason": "..."}}],
 "notices": ["사람 확인이 필요한 사항"],
 "summary": "오늘 점검 요약 한두 문장"}}
```

`evidence`는 미개봉 작품의 badges 변경과 `upcomingAdditions`에만 붙입니다. 변경이 없으면
changes·additions·upcomingAdditions는 빈 배열로 두세요."""


def extract_result(text: str) -> dict:
    blocks = re.findall(r"```json\s*(.*?)```", text, re.DOTALL)
    if not blocks:
        raise ValueError("응답에서 json 코드블록을 찾지 못함")
    return json.loads(blocks[-1])


def validate_hook_invariant(works: list) -> None:
    """특수관 배지를 단 작품에는 반드시 hook이 있어야 한다.

    2026-09-08에 실제로 깨진 불변식이다. 봇이 모아나·미니언즈의 badges를 STD에서
    IMAX190/SCREENX/4DX로 올렸는데 hook은 건드리지 않아서, 두 작품이 앱의 "지금
    특수관에서" 목록에 금색 한 줄 없이 올라왔다. 형제 카드에는 전부 있는 줄이라
    빠진 것이 눈에 띈다.

    앱 쪽 `FormatData.Work.recommendedFormat` 주석이 이미 이 불변식을 문서로
    적어두고 있었다 — "hook이 nil이고 badges가 [.standard]일 때"만 예외라고. 문서에만
    있고 어디서도 강제하지 않았던 것이 문제였으므로, 여기서 기계적으로 막는다.

    프롬프트에도 같은 규칙을 넣었지만(3-b) 프롬프트는 부탁이고 이 함수는 보증이다.
    모델이 잊으면 발행이 실패하고 Actions 로그에 남는다 — 조용히 빈 줄이 나가는
    것보다 낫다.
    """
    offenders = [
        w["id"] for w in works
        if w.get("badges") != ["STD"] and not (w.get("hook") or "").strip()
    ]
    if offenders:
        raise ValueError(
            f"특수관 배지가 있는데 hook이 비어 있음: {', '.join(offenders)} — "
            "badges를 올릴 때는 hook도 함께 제안해야 한다 (프롬프트 3-b)"
        )


def fill_run_from_meta(works: list) -> None:
    """run이 비었는데 meta에 상영시간이 있으면 run을 채운다.

    듄: 파트 3와 어벤져스: 둠스데이는 상영시간이 나오기 전에 추가됐고, 나중에 봇이
    meta만 "150분"으로 고치고 run은 null로 남겼다. iOS 앱(1.0.6까지)은 run이 없으면
    영화 상세의 개봉일·장르 줄을 통째로 숨긴다 (2026-12-31).
    """
    for w in works:
        if w.get("run"):
            continue
        m = re.search(r"(?:^|· )(\d{2,3}분)(?= ·|$)", w.get("meta") or "")
        if m:
            w["run"] = m.group(1)


def validate_meta_invariant(works: list) -> None:
    """meta 한 줄이 같은 레코드의 date·badges와 모순되지 않아야 한다.

    meta는 date/run/genre를 문자열로 한 번 더 적어둔 비정규화 필드다. 앱은
    `ReleaseDateStore.effectiveMeta(for:)`로 표시 시점에 맨 앞 날짜만 갈아끼우고
    나머지는 그대로 쓰므로, 뒤쪽이 틀어지면 그대로 화면에 나간다.

    2026-09-08에 실제로 그렇게 됐다. 봇이 모아나·미니언즈의 badges를 STD에서
    특수관 포맷으로 올리면서 meta는 "2026.07.08 개봉 · 일반관" 그대로 뒀고,
    앱에서 IMAX·SCREENX·4D 배지 바로 아래에 "일반관"이라고 적힌 카드가 나왔다.

    두 가지만 본다. 둘 다 자동으로 판정 가능한 모순이다:
      - meta가 그 작품의 date로 시작하는가
      - 특수관 배지를 달고도 meta가 "일반관"이라 말하고 있지 않은가
    상영시간·장르가 맞는지는 여기서 알 수 없다 — 그건 프롬프트(5)의 몫이다.
    """
    problems = []
    for w in works:
        meta = (w.get("meta") or "").strip()
        if not meta:
            problems.append(f"{w['id']}: meta 비어 있음")
            continue
        date = w.get("date")
        if date and not meta.startswith(date):
            problems.append(f"{w['id']}: meta가 date({date})로 시작하지 않음 — {meta!r}")
        if w.get("badges") != ["STD"] and "일반관" in meta:
            problems.append(f"{w['id']}: 특수관 배지({w.get('badges')})인데 meta가 '일반관' — {meta!r}")
    if problems:
        raise ValueError("meta 불일치: " + " / ".join(problems))


def validate_changes(changes: list, works_by_id: dict,
                     observed_by_work: dict = None, announced_by_work: dict = None,
                     today=None) -> None:
    """`changes`를 검증한다. 하나라도 틀리면 전체 거부(ValueError).

    `observed_by_work`는 screening.py가 상태 파일에 남긴 작품별 프리미엄 접미사
    관측이다. 주어지면 늘어나는 배지마다 거기 있어야 한다. main()은 항상 dict를
    넘긴다(없으면 빈 dict — 관측이 없으면 배지를 늘릴 수 없다). None은 관측 검사를
    건너뛴다는 뜻이고 단위 시험에서만 쓴다.

    `announced_by_work`({workId: 코드 집합})는 이번 실행에서 **검증을 통과한** 한국
    공지 근거다(screen_prerelease_badge_changes가 만든다). 원래 개봉일과 이번 응답의
    개봉일이 모두 `today`보다 뒤인 작품(prerelease_ids)에만 관측 대신 근거로 쳐 준다 —
    개봉한 작품은 KOBIS 관측만 근거다.

    모양이 틀린 항목은 먼저 sanitize_changes로 걸러져 들어온다고 가정한다. 그래도
    타입 때문에 TypeError가 나지 않게 값 검사는 isinstance부터 한다.
    """
    prerelease = prerelease_ids(changes, works_by_id, today)
    if len(changes) > MAX_CHANGES:
        raise ValueError(f"변경 제안 {len(changes)}건 > 허용치 {MAX_CHANGES}건 — 전체 거부")
    for ch in changes:
        if not isinstance(ch, dict):
            raise ValueError(f"변경 항목이 객체가 아님: {ch!r}"[:200])
        wid, field, value = ch.get("workId"), ch.get("field"), ch.get("value")
        if not isinstance(wid, str) or not isinstance(field, str):
            raise ValueError(f"workId·field가 문자열이 아님: {wid!r}.{field!r}"[:200])
        if wid not in works_by_id:
            raise ValueError(f"알 수 없는 workId: {wid!r}")
        if field not in MUTABLE_FIELDS:
            raise ValueError(f"수정 불가 필드: {field!r} (workId={wid})")
        if not str(ch.get("source") or "").startswith("http"):
            raise ValueError(f"출처 URL 누락: {wid}.{field}")
        if value is None:
            if field not in NULLABLE_FIELDS:
                raise ValueError(f"{field}은(는) null 불가 (workId={wid})")
        elif field in DATE_FIELDS:
            if not isinstance(value, str) or not DATE_RE.match(value):
                raise ValueError(f"날짜 형식 오류: {wid}.{field} = {value!r}")
        elif field == "badges":
            if (not isinstance(value, list) or not value
                    or not all(isinstance(v, str) and v in KNOWN_CODES for v in value)):
                raise ValueError(f"badges 값 오류: {wid} = {value!r}")
            # 배지는 이력이다 — 늘기만 한다. 끝난 상영은 premiumEnd로 적는다
            # (계약 "봇 동작" 3: "배지는 지우지 않는다"). 프롬프트 4에도 있지만
            # 프롬프트는 부탁이고 이 줄이 보증이다.
            dropped = set(works_by_id[wid].get("badges") or []) - set(value)
            # STD는 "특수관 포맷 없음"이라는 표시지 상영 이력이 아니다. 특수관 코드로
            # 올리면서 STD를 빼는 것은 줄어드는 게 아니다(프롬프트 3-b "STD에서 올리는
            # 경우"). 2026-12-07 전에는 이것도 거부해서, STD로 먼저 넣어 둔 개봉
            # 예정작이 공지를 받아도 배지를 올릴 수 없었다. 올라가는 코드 자체는 아래
            # 관측·근거 검사를 그대로 지난다.
            if any(v != "STD" for v in value):
                dropped.discard("STD")
            if dropped:
                raise ValueError(
                    f"badges에서 {', '.join(sorted(dropped))}가 빠졌다 (workId={wid}) — "
                    f"배지는 줄어들 수 없다. 종료는 premiumEnd로 적는다")
            forbidden = sorted(set(value) & FORBIDDEN_WORK_BADGES)
            if forbidden:
                raise ValueError(f"badges에 관 속성 코드 {forbidden} (workId={wid}) — "
                                 "SUPERPLEX·DOLBYVISION은 작품 배지가 될 수 없다")
            if len(value) > MAX_BADGES:
                raise ValueError(f"badges {len(value)}개 > {MAX_BADGES}개 (workId={wid}) "
                                 f"— 1.0 앱의 배지 줄이 넘친다")
            if len(set(value)) != len(value):
                raise ValueError(f"badges에 중복 코드: {wid} = {value!r}")
            if observed_by_work is not None:
                seen = set(observed_by_work.get(wid) or [])
                backing = "관측"
                if announced_by_work and wid in prerelease:
                    seen |= set(announced_by_work.get(wid) or [])
                    backing = "관측·검증된 공지"
                added = set(value) - set(works_by_id[wid].get("badges") or []) - {"STD"}
                unbacked = sorted(added - seen)
                if unbacked:
                    raise ValueError(
                        f"badges에 추가한 {unbacked}가 KOBIS에서 관측되지 않았다 "
                        f"(workId={wid}, {backing} {sorted(seen)}) — 배지는 KOBIS 편성"
                        f"(미개봉작은 검증된 한국 공지)으로만 는다")
        elif field == "recommendedFormat":
            if not isinstance(value, str) or value not in KNOWN_CODES:
                raise ValueError(f"recommendedFormat 값 오류: {wid} = {value!r}")
        else:
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field} 값이 빈 문자열 (workId={wid})")

    # 필드별 검사가 끝나면 변경을 **모두 반영한 모습**으로 작품 단위 규칙을 본다.
    # recommendedFormat과 badges가 한 배치에서 같이 바뀔 수 있고, hook이 badges에
    # 없는 포맷을 부르는지는 두 필드를 함께 봐야 알 수 있다.
    after = {}
    for ch in changes:
        wid = ch["workId"]
        after.setdefault(wid, dict(works_by_id[wid]))[ch["field"]] = ch["value"]
    problems = [p for w in after.values() for p in audit_feed.work_problems(w)]
    if problems:
        raise ValueError("변경 반영 후 작품 규칙 위반: " + " / ".join(problems))


def validate_additions(additions: list, works_by_id: dict, candidates: list,
                       resolved_by_cd: dict = None) -> tuple:
    """새 작품 추가를 기계적으로 검증하고 (work, meta) 목록을 만든다.

    프롬프트로 부탁한 것과 별개로 여기서 전부 다시 본다. 특히:

    - `tmdbId`가 확정된 정수여야 한다. 이 한 줄이 콘서트 실황·라이브뷰잉·
      스포츠 중계를 걸러내는 실질적인 장치다 — KOBIS 특수관 편성에는 그런
      콘텐츠가 적지 않고(전국 26개 극장의 IMAX·ScreenX·4DX에 걸려 있던
      아이유 콘서트), TMDB 영화 DB에는 없다.
    - `badges`가 KOBIS에서 실제로 본 포맷을 모두 담아야 한다. 단 SUPERPLEX·
      DOLBYVISION은 뺀다 — 계약의 "관 속성 포맷"이고 작품의 속성이 아니다.
      (영화가 SUPERPLEX용으로 마스터링되는 게 아니라 관이 그런 관이다.)
    - work id는 모델이 고르지 않는다. `en`에서 기계적으로 만든다.

    반환은 (통과한 work 목록, [(movieCd, 거절 이유), ...])이다. 부실한 추가는
    예외를 던지지 않는다 — 한 편이 부실하다고 그 날 점검 전체를 버릴 이유는
    없고, 그 후보는 거절로 기록되어 다음 기회에 다시 올라온다. `changes`의
    검증은 반대로 하나라도 틀리면 전체를 거부한다(기존 동작 유지).
    """
    by_cd = {str(c.get("movieCd")): c for c in candidates}
    resolved_by_cd = resolved_by_cd or {}
    taken = set(works_by_id)
    accepted, rejected = [], []
    additions = _as_list(additions)

    def cd_of(add):
        return str(add.get("movieCd") or "") if isinstance(add, dict) else ""

    if len(additions) > MAX_ADDITIONS:
        # 넘치는 쪽은 잘라낸다. 폭주 방어이자 검색 예산 보호.
        for extra in additions[MAX_ADDITIONS:]:
            rejected.append((cd_of(extra),
                             f"한 번에 {MAX_ADDITIONS}편까지만 추가한다 — 다음 실행으로 넘김"))
        additions = additions[:MAX_ADDITIONS]

    for add in additions:
        movie_cd = cd_of(add)
        try:
            if not isinstance(add, dict):
                raise ValueError(f"추가 항목이 객체가 아님: {add!r}"[:200])
            cand = by_cd.get(movie_cd)
            if cand is None:
                raise ValueError(f"후보 목록에 없는 movieCd: {movie_cd!r}")
            missing = [f for f in ADDITION_REQUIRED
                       if add.get(f) is None
                       or (isinstance(add[f], str) and not add[f].strip())
                       or (isinstance(add[f], list) and not add[f])]
            if missing:
                raise ValueError(f"필수 필드 누락: {', '.join(missing)}")
            if not str(add.get("source") or "").startswith("http"):
                raise ValueError("출처 URL 누락")
            for key in ("title", "en", "run", "genre", "meta", "hook", "recommendedFormat"):
                if not isinstance(add[key], str):
                    raise ValueError(f"{key}가 문자열이 아님: {add[key]!r}")

            tmdb_id = add["tmdbId"]
            if isinstance(tmdb_id, bool) or not isinstance(tmdb_id, int) or tmdb_id <= 0:
                raise ValueError(f"tmdbId가 확정된 정수가 아님: {tmdb_id!r} — "
                                 "TMDB에 없는 콘텐츠(콘서트 실황·라이브뷰잉 등)는 추가하지 않는다")
            if not DATE_RE.match(str(add["date"])):
                raise ValueError(f"date 형식 오류: {add['date']!r} (yyyy.MM.dd)")
            # 같은 tmdbId가 이미 있으면 새 작품이 아니라 매핑이 빠진 작품이다
            # (automap_known_works가 먼저 거르지만, 모델이 en을 바꿔 다른 id로 넣는
            # 것까지 막는 마지막 줄).
            if any(w.get("tmdbId") == tmdb_id for w in works_by_id.values()):
                raise ValueError(f"tmdbId {tmdb_id}가 이미 피드에 있음 — 중복 추가 금지")

            # 사전 확정값과 다르면 모델이 지어낸 것이다. tmdbId와 date 둘 다
            # TMDB API가 결정론적으로 답한 값이므로 협상의 여지가 없다.
            pre = resolved_by_cd.get(movie_cd)
            if pre:
                if tmdb_id != pre["tmdbId"]:
                    raise ValueError(f"tmdbId가 사전 확정값과 다름: {tmdb_id} != "
                                     f"{pre['tmdbId']} — 확정값을 그대로 써야 한다")
                if str(add["date"]) != pre["date"]:
                    raise ValueError(f"date가 사전 확정값과 다름: {add['date']!r} != "
                                     f"{pre['date']!r} — 확정값을 그대로 써야 한다")

            badges = add["badges"]
            if (not isinstance(badges, list)
                    or not all(isinstance(b, str) and b in KNOWN_CODES for b in badges)):
                raise ValueError(f"badges 값 오류: {badges!r}")
            # 배지 = 프리미엄 접미사 관측, 정확히. 모자라도(관측 누락) 남아도(지어냄)
            # 거부한다. 2026-09-24 residentevil은 관측 없이 다섯 개를 달았다.
            observed = screening.premium_formats_of(cand)
            if not observed:
                raise ValueError("KOBIS 프리미엄 접미사 관측이 없음 — 배지 근거가 없다 "
                                 f"(관측 포맷: {cand.get('formats')}, 관 속성은 근거가 아님)")
            forbidden = sorted(set(badges) & FORBIDDEN_WORK_BADGES)
            if forbidden:
                raise ValueError(f"badges에 관 속성 코드 {forbidden} — "
                                 "SUPERPLEX·DOLBYVISION은 작품 배지가 될 수 없다")
            if len(set(badges)) != len(badges):
                raise ValueError(f"badges에 중복 코드: {badges!r}")
            lacking = observed - set(badges)
            if lacking:
                raise ValueError(f"KOBIS에서 본 포맷 {', '.join(sorted(lacking))}가 "
                                 f"badges에 없음 (본 포맷: {sorted(observed)})")
            extra = set(badges) - observed
            if extra:
                raise ValueError(f"KOBIS에서 관측되지 않은 배지 {sorted(extra)} "
                                 f"(관측: {sorted(observed)}) — 배지는 관측과 정확히 같아야 한다")
            if len(badges) > MAX_BADGES:
                raise ValueError(f"badges {len(badges)}개 > {MAX_BADGES}개 — 1.0 앱의 배지 줄이 "
                                 "넘친다. 사람이 고를 것")
            if add["recommendedFormat"] not in badges:
                raise ValueError(f"recommendedFormat {add['recommendedFormat']!r}이 "
                                 f"badges {badges} 안에 없음")
            for key in ("pc1", "pc2"):
                if not HEX_RE.match(str(add[key])):
                    raise ValueError(f"{key} 색상 형식 오류: {add[key]!r} (#rrggbb)")

            work_id = slug_from_en(add["en"])
            if not work_id:
                raise ValueError(f"en에서 work id를 만들 수 없음: {add['en']!r}")
            if work_id in taken:
                raise ValueError(f"work id {work_id!r}가 이미 있음 — en을 확인할 것")
            taken.add(work_id)

            work = {
                "id": work_id,
                "title": add["title"].strip(),
                "en": add["en"].strip(),
                "pc1": add["pc1"],
                "pc2": add["pc2"],
                "date": add["date"],
                "run": add["run"].strip(),
                "genre": add["genre"].strip(),
                "meta": add["meta"].strip(),
                "badges": list(badges),
                "hook": add["hook"].strip(),
                "open": add.get("open") or None,
                "tmdbId": tmdb_id,
                "recommendedFormat": add["recommendedFormat"],
                "premiumEnd": None,
                "_movieCd": movie_cd,
                "_source": add["source"],
                "_reason": add.get("reason", ""),
            }
            # hook·meta가 badges에 없는 포맷을 부르는지 등 작품 단위 규칙.
            problems = audit_feed.work_problems(work)
            if problems:
                raise ValueError(" / ".join(problems))
            accepted.append(work)
        except Exception as e:  # noqa: BLE001 — 한 편만 거절(docstring)
            rejected.append((movie_cd, str(e) if isinstance(e, ValueError)
                             else f"{type(e).__name__}: {e}"))
    return accepted, rejected


def screen_prerelease_badge_changes(changes: list, works_by_id: dict,
                                    observed_by_work: dict, today, checker) -> tuple:
    """미개봉 작품의 배지 증가를 한국 공지 근거로 거른다. validate_changes 앞에서 부른다.

    KOBIS 관측이 없는 코드를 미개봉 작품(prerelease_ids — 원래 date와 이번 응답의
    date가 모두 today 뒤)에 더하는 badges 변경마다 `evidence`를 checker로 검증한다
    (네트워크). 통과 못 한 코드는 그 변경에서 버린다. 버린 결과 늘어나는 코드가 없으면
    그 badges 변경을 뺀다.

    그다음 이렇게 거른 작품마다, 그 작품의 변경만 떼어 validate_changes(필드 검사 +
    작품 규칙: 배지 4개 상한, recommendedFormat ∈ badges, hook·meta가 없는 포맷을 부르지
    않기)와 hook·meta 불변식(특수관 배지면 hook 필수, meta가 date로 시작하고 "일반관"이
    아님)을 돌려 본다. 하나라도 걸리면 **그 작품의 변경을 통째로** 뺀다. 이 둘은 main()에서
    피드 전체에 다시 돌고 걸리면 그날 실행 전체를 버리므로, 웹 근거 하나가 부실하다고
    다른 작품의 정상 변경까지 잃지 않게 여기서 미리 자른다 — 첫 판은 work_problems만
    봐서, STD 작품에 IMAX·4DX를 제안하고 IMAX만 통과한 경우 hook이 비었거나 meta에
    "일반관"이 남은 것을 놓쳤고 결국 전체가 거부됐다(codex 검토).

    개봉한 작품의 변경은 건드리지 않는다(관측 없는 배지는 validate_changes가 전체 거부).
    어떤 입력에도 예외를 밖으로 내지 않는다 — 처리 중 예외가 난 작품은 변경을 뺀다.

    반환 (남길 changes, {workId: {code: 근거}}, 로그 메시지 목록).
    """
    prerelease = prerelease_ids(changes, works_by_id, today)
    kept = list(changes)
    announced: dict = {}
    notes: list = []
    screened, dropped_works = set(), set()
    for i, ch in enumerate(changes):
        wid = ch.get("workId") if isinstance(ch, dict) else None
        try:
            if not isinstance(ch, dict) or ch.get("field") != "badges" \
                    or not isinstance(ch.get("value"), list):
                continue
            work = works_by_id.get(wid) if isinstance(wid, str) else None
            if not work or not is_unreleased(work, today):
                continue
            old = set(work.get("badges") or [])
            added = [b for b in ch["value"] if isinstance(b, str) and b not in old and b != "STD"]
            unbacked = set(added) - set((observed_by_work or {}).get(wid) or [])
            if not unbacked:
                continue
            if wid not in prerelease:
                # 원래는 미개봉인데 이 응답이 date를 오늘 이전(또는 null)으로 바꿨다. 공지
                # 근거를 쳐 줄 수 없고, 그대로 두면 validate_changes가 그날 전체를 버린다.
                # 이 작품의 변경만 뺀다(date 변경도 함께 — 사람이 보게 로그에 남는다).
                dropped_works.add(wid)
                notes.append(f"{wid} 변경 전체를 뺌 — 같은 응답이 개봉일을 오늘 이전으로 바꿔 "
                             f"공지 근거 배지 {sorted(unbacked)}를 받을 수 없음(KOBIS 관측만 근거)")
                continue
            screened.add(wid)
            verified, failures = checker.verify(
                ch.get("evidence"), [work.get("title"), work.get("en")], wanted=unbacked)
            for f in failures:
                notes.append(f"{wid} {f['format'] or '(포맷 없음)'} 근거 버림 — {f['why']} ({f['source'] or '출처 없음'})")
            missing = unbacked - set(verified)
            for code in sorted(missing - {f["format"] for f in failures}):
                notes.append(f"{wid} {code} 근거(evidence) 없음 — 버림")
            if verified:
                announced.setdefault(wid, {}).update(verified)
            if not missing:
                continue
            value = [b for b in ch["value"] if b not in missing]
            if not [b for b in value if b not in old and b != "STD"]:
                kept[i] = None
                notes.append(f"{wid} badges 변경 취소 — 근거가 남은 새 포맷이 없음")
            else:
                kept[i] = dict(ch, value=value)
                notes.append(f"{wid} badges {ch['value']} → {value} (근거 없는 포맷을 뺌)")
        except Exception as e:  # noqa: BLE001 — 그 작품만 뺀다
            dropped_works.add(wid)
            notes.append(f"{wid} 변경 전체를 뺌 — 공지 근거 처리 중 오류 {type(e).__name__}: {e}")
    kept = [c for c in kept if c is not None]

    # 거른 작품마다 그 작품의 변경만으로 전체 검증을 미리 돌린다(docstring).
    for wid in sorted(screened - dropped_works, key=str):
        mine = [c for c in kept if isinstance(c, dict) and c.get("workId") == wid]
        try:
            validate_changes(mine, {wid: works_by_id[wid]}, observed_by_work or {},
                             {wid: set(announced.get(wid) or {})}, today)
            after = dict(works_by_id[wid])
            for c in mine:
                after[c["field"]] = c["value"]
            validate_hook_invariant([after])
            validate_meta_invariant([after])
        except Exception as e:  # noqa: BLE001 — ValueError가 보통, 그 밖도 그 작품만
            dropped_works.add(wid)
            notes.append(f"{wid} 변경 전체를 뺌 — 공지 근거로 거른 뒤 작품 규칙 위반: {e}")
    kept = [c for c in kept
            if not (isinstance(c, dict) and c.get("workId") in dropped_works)]
    for wid in dropped_works:
        announced.pop(wid, None)
    return kept, announced, notes


def validate_upcoming_additions(additions: list, works_by_id: dict, offered: list,
                                verified_by_tmdb: dict) -> tuple:
    """개봉 예정작 추가를 검증하고 (work 목록, [(tmdbId, 거절 이유)])를 만든다 (순수 함수).

    `offered`는 이번 실행 프롬프트에 실은 후보(upcoming.offerable), `verified_by_tmdb`는
    tmdbId별로 **이미 검증을 통과한** 근거 {code: 근거}다(검증은 main()이 먼저 한다).

    - 후보 목록에 있는 tmdbId만, 피드에 없는 것만.
    - tmdbId·title·en·date·run·genre는 모델 값이 아니라 후보의 TMDB 확정값을 쓴다. 근거는
      후보의 제목으로 확인했으니 표시 제목도 그것이어야 한다(첫 판은 모델의 title을 그대로
      저장해, A의 기사·id에 B의 제목을 넣어도 통과했다 — codex 검토). 모델의 date가
      확정값과 다르면 다른 작품과 헷갈린 것이므로 거부한다.
    - badges는 검증된 근거가 있는 코드만 남긴다. 남는 게 없으면 거부(→ 7일 뒤 재제안).
      일부를 뺀 결과 recommendedFormat·hook·meta가 어긋나면 고쳐 쓰지 않고 거부한다 —
      편집 판단(추천 포맷·문구)을 기계가 대신 짓지 않는다.
    - meta는 date로 시작해야 하고 "일반관"을 말하면 안 된다. 여기서 보는 이유:
      validate_meta_invariant는 실패하면 그날 실행 전체를 버린다.
    - 한 편이 부실해도 예외를 던지지 않는다(validate_additions와 같은 이유).
    """
    by_id = {c["tmdbId"]: c for c in offered}
    taken_ids = set(works_by_id)
    taken_tmdb = {w.get("tmdbId") for w in works_by_id.values()}
    accepted, rejected = [], []
    additions = _as_list(additions)
    verified_by_tmdb = verified_by_tmdb if isinstance(verified_by_tmdb, dict) else {}
    if len(additions) > MAX_UPCOMING_ADDITIONS:
        for extra in additions[MAX_UPCOMING_ADDITIONS:]:
            tid = _as_int(extra.get("tmdbId")) if isinstance(extra, dict) else None
            rejected.append((tid, f"한 번에 {MAX_UPCOMING_ADDITIONS}편까지만 추가한다 — 다음 실행으로 넘김"))
        additions = additions[:MAX_UPCOMING_ADDITIONS]

    for add in additions:
        tmdb_id = _as_int(add.get("tmdbId")) if isinstance(add, dict) else None
        try:
            if not isinstance(add, dict):
                raise ValueError("항목이 객체가 아님")
            cand = by_id.get(tmdb_id)
            if cand is None:
                raise ValueError(f"개봉 예정 후보 목록에 없는 tmdbId: {add.get('tmdbId')!r}")
            if tmdb_id in taken_tmdb:
                raise ValueError(f"tmdbId {tmdb_id}가 이미 피드에 있음")
            missing = [f for f in UPCOMING_REQUIRED
                       if add.get(f) is None
                       or (isinstance(add[f], str) and not add[f].strip())
                       or (isinstance(add[f], list) and not add[f])]
            if missing:
                raise ValueError(f"필수 필드 누락: {', '.join(missing)}")
            if str(add["date"]) != cand["date"]:
                raise ValueError(f"date가 TMDB 확정값과 다름: {add['date']!r} != {cand['date']!r}")

            badges = add["badges"]
            if (not isinstance(badges, list)
                    or not all(isinstance(b, str) and b in KNOWN_CODES for b in badges)):
                raise ValueError(f"badges 값 오류: {badges!r}")
            if len(set(badges)) != len(badges):
                raise ValueError(f"badges에 중복 코드: {badges!r}")
            not_premium = sorted(set(badges) & (FORBIDDEN_WORK_BADGES | {"STD"}))
            if not_premium:
                raise ValueError(f"badges에 {not_premium} — 개봉 예정작 배지는 공지된 특수관 "
                                 "포맷만(STD·관 속성 코드 불가)")
            verified = verified_by_tmdb.get(tmdb_id) or {}
            kept_badges = [b for b in badges if b in verified]
            dropped = [b for b in badges if b not in verified]
            if not kept_badges:
                raise ValueError(f"검증을 통과한 한국 공지 근거가 있는 포맷이 없음 "
                                 f"(제안 {badges}) — 배지 없이 추가하지 않는다")
            if len(kept_badges) > MAX_BADGES:
                raise ValueError(f"badges {len(kept_badges)}개 > {MAX_BADGES}개 — 사람이 고를 것")
            rec = add["recommendedFormat"]
            if rec not in kept_badges:
                raise ValueError(f"recommendedFormat {rec!r}이 근거가 남은 badges "
                                 f"{kept_badges} 안에 없음" + (f" (뺀 포맷 {dropped})" if dropped else ""))
            for key in ("meta", "hook", "recommendedFormat"):
                if not isinstance(add[key], str):
                    raise ValueError(f"{key}가 문자열이 아님: {add[key]!r}")
            meta = add["meta"].strip()
            if not meta.startswith(cand["date"]):
                raise ValueError(f"meta가 date({cand['date']})로 시작하지 않음 — {meta!r}")
            if "일반관" in meta:
                raise ValueError(f"특수관 배지인데 meta가 '일반관' — {meta!r}")
            for key in ("pc1", "pc2"):
                if not HEX_RE.match(str(add[key])):
                    raise ValueError(f"{key} 색상 형식 오류: {add[key]!r} (#rrggbb)")
            if not str(add.get("source") or "").startswith("http"):
                raise ValueError("출처 URL 누락")

            work_id = slug_from_en(cand["en"])
            if not work_id:
                raise ValueError(f"en에서 work id를 만들 수 없음: {cand['en']!r}")
            if work_id in taken_ids:
                raise ValueError(f"work id {work_id!r}가 이미 있음")
            open_line = add.get("open")
            open_line = (open_line.strip() or None) if isinstance(open_line, str) else None

            work = {
                "id": work_id,
                "title": cand["koTitle"],
                "en": cand["en"],
                "pc1": add["pc1"],
                "pc2": add["pc2"],
                "date": cand["date"],
                "run": cand.get("run"),
                "genre": cand.get("genre"),
                "meta": meta,
                "badges": kept_badges,
                "hook": add["hook"].strip(),
                "open": open_line,
                "tmdbId": tmdb_id,
                "recommendedFormat": rec,
                "premiumEnd": None,
                "_evidence": {b: verified[b] for b in kept_badges},
                "_dropped": dropped,
                "_source": add["source"],
                "_reason": add.get("reason", ""),
                "_modelTitle": add.get("title"),
            }
            problems = audit_feed.work_problems(work)
            if problems:
                raise ValueError(" / ".join(problems)
                                 + (f" (근거 없어 뺀 포맷 {dropped})" if dropped else ""))
            taken_ids.add(work_id)
            taken_tmdb.add(tmdb_id)
            accepted.append(work)
        except Exception as e:  # noqa: BLE001 — 한 편만 거절(docstring)
            rejected.append((tmdb_id, str(e) if isinstance(e, ValueError)
                             else f"{type(e).__name__}: {e}"))
    return accepted, rejected


def main() -> int:
    data = json.loads(CURATED.read_text(encoding="utf-8"))
    works_by_id = {w["id"]: w for w in data["works"]}
    today = datetime.now(KST)

    # 후보는 screening.py가 만든 목록에서, 아직 처리하지 않은 것만. 극장 수가 큰
    # 것부터 MAX_ADDITIONS편만 프롬프트에 넣는다 — 검색 예산이 6회뿐이므로 후보를
    # 전부 던지면 아무것도 제대로 확인하지 못한다. 남은 것은 다음 실행 몫이다.
    state = screening.load_state_file()
    pool = screening.offerable_candidates(
        screening.load_candidates_file(), state, today.date())

    # 비영화 편성은 프롬프트에 넣지 않고 여기서 자른다. 모델에게 "이건 콘서트다"를
    # 확인시키는 데 웹 검색 6회를 쓸 이유가 없다. 자른 것도 처리 기록에 남겨
    # MAX_ADDITIONS 자리를 차지하지 않게 한다.
    offered = []
    for cand in pool:
        if not screening.premium_formats_of(cand):
            # 옛 후보 파일(관 속성 관에서만 본 것)이 남아 있을 때. 배지 근거가 없는
            # 후보는 모델에게 보이지도 않는다 — 보이면 배지를 지어낸다(09-24).
            screening.mark_candidate_handled(
                state, cand["movieCd"], "rejected",
                "KOBIS 프리미엄 접미사 관측 없음 — 배지 근거 없음", today.date())
            print(f"::warning::후보 제외 {cand['movieCd']} {cand['kobisNm']} — "
                  f"프리미엄 접미사 관측 없음 (formats {cand.get('formats')})")
            continue
        keyword = screening.nonfilm_reason(cand["kobisNm"])
        if keyword:
            screening.mark_candidate_handled(
                state, cand["movieCd"], "rejected",
                f"nonfilm-keyword: {keyword}", today.date())
            print(f"::warning::후보 제외 {cand['movieCd']} {cand['kobisNm']} — "
                  f"비영화 키워드 {keyword!r} (영화라면 kobis_movies.json에 직접 넣을 것)")
            continue
        offered.append(cand)

    # 오래된 후보 파일 대비(codex 2차 검토): 수집이 실패해 어제 후보가 남은 사이에 그
    # movieCd를 손으로 매핑했거나 ignore에 넣었으면, 신규 추가 경로로 다시 채택해 매핑을
    # 덮을 수 있었다. 프롬프트에 싣기 전에 kobis_movies.json과 대조해 뺀다. 그 파일을
    # 못 읽으면 대조할 수 없으므로 이번 실행의 작품 추가를 통째로 보류한다(처리 기록
    # 없음 — 파일이 고쳐지면 같은 후보가 다시 올라온다).
    taken = taken_movie_cds()
    if taken is None:
        if offered:
            print("::warning::kobis_movies.json을 읽지 못함 — 매핑·ignore 대조 불가, "
                  f"이번 실행의 작품 추가를 건너뛴다 (후보 {len(offered)}편 보류)")
        offered = []
    else:
        kept = []
        for cand in offered:
            owner = taken.get(str(cand["movieCd"]))
            if owner is None:
                kept.append(cand)
                continue
            if owner == "":
                action, why = "rejected", "kobis_movies.json ignore(영구 제외)에 있음"
            else:
                action, why = "mapped", f"이미 {owner}에 매핑돼 있음"
            screening.mark_candidate_handled(state, cand["movieCd"], action, why, today.date())
            print(f"::warning::후보 제외 {cand['movieCd']} {cand['kobisNm']} — {why} (오래된 후보 파일)")
        offered = kept

    # TMDB로 tmdbId·en·date·run·genre를 미리 확정한다. 이걸 모델에게 맡겼더니
    # 2026-09-21·22에 후보 세 편이 "검색 예산 안에 TMDB id를 확인하지 못함"으로
    # 거절됐다 — API가 결정론적으로 답하는 질문에 웹 검색 6회를 쓴 것이다.
    token = os.environ.get("TMDB_READ_TOKEN", "").strip()
    needs_human = []
    auto_issues = []
    if not token:
        # 토큰 없이 모델에게 떠넘기면 위의 그 실패가 그대로 재현된다. 차라리
        # 이번 실행의 후보 단계를 통째로 건너뛴다 — 처리 기록을 남기지 않으므로
        # 토큰이 돌아오면 같은 후보가 그대로 다시 올라온다.
        if offered:
            print("::warning::TMDB_READ_TOKEN 없음 — 후보 사전 확정 불가, "
                  f"이번 실행의 작품 추가를 건너뛴다 (후보 {len(offered)}편 보류)")
        offered, resolved_by_cd = [], {}
    else:
        ok, needs_human = tmdb_resolve.resolve_all(token, offered)
        for r in needs_human:
            screening.mark_candidate_handled(
                state, r["movieCd"], "needsHuman", r["reason"], today.date())
            print(f"::warning::사람 확인 필요 {r['movieCd']} {r['kobisNm']} — {r['reason']}")
        # 이미 피드에 있는 작품(대개 미리 넣은 개봉 예정작)이면 매핑만 하고 모델에게
        # 넘기지 않는다. precheck가 보통 먼저 끝내 두므로 여기는 두 번째 그물이다.
        # 실패해도(깨진 kobis_movies.json 등) 큐레이션은 계속한다 — 첫 판은 후보가 0건인
        # 날에도 여기서 예외가 나 감사·커밋까지 건너뛰었다(codex 2차 검토). 그때는 피드에
        # 이미 있는 tmdbId의 후보만 이번에 보류한다(새 작품으로 싣지 않는다).
        try:
            _mapped, _human, ok, auto_issues, reverted = screening.automap_known_works(
                ok, data["works"], state, today.date(), horizon_days=upcoming.horizon_days())
        except Exception as e:  # noqa: BLE001 — 부가 작업이 큐레이션을 막지 않게
            feed_ids = upcoming.curated_tmdb_ids(data["works"])
            held = [r for r in ok if r.get("tmdbId") in feed_ids]
            ok = [r for r in ok if r.get("tmdbId") not in feed_ids]
            auto_issues, reverted = [], set()
            print(f"::warning::자동 매핑 실패 — 이번엔 건너뛰고 큐레이션은 계속한다 "
                  f"(피드에 있는 작품의 후보 {len(held)}편 보류; {type(e).__name__}: {e})")
        if reverted:
            # 은퇴 되돌림은 매핑·screening_changes.json과 함께 바로 저장한다. 아래 모델
            # 호출이 실패해 끝에서 저장하지 못하면 매핑만 남고 premiumEnd가 그대로
            # 남는다 — 다음 날엔 이미 매핑돼 후보로 다시 오지 않아 되돌릴 기회가 없다.
            screening.write_json(CURATED, data)
            screening.save_state_file(state)
        resolved_by_cd = {r["movieCd"]: r for r in ok}
        offered = [c for c in offered if str(c["movieCd"]) in resolved_by_cd]

    offered = offered[:MAX_ADDITIONS]
    prompt_candidates = []
    for c in offered:
        r = resolved_by_cd[str(c["movieCd"])]
        prompt_candidates.append({
            "movieCd": c["movieCd"], "kobisNm": c["kobisNm"],
            # 배지 근거(프리미엄 접미사 관측)만 보여 준다. 관 속성 코드를 보여 주면
            # 모델이 그걸 배지로 옮긴다.
            "formats": sorted(screening.premium_formats_of(c)),
            "theaterCount": c["theaterCount"],
            "tmdbId": r["tmdbId"], "koTitle": r["koTitle"], "en": r["en"],
            "date": r["date"], "dateType": r["dateType"],
            "reReleaseDate": r["reReleaseDate"], "run": r["run"], "genre": r["genre"],
        })
        print(f"후보 확정 {c['movieCd']} {r['koTitle']} → tmdbId {r['tmdbId']} "
              f"/ {r['date']}(type {r['dateType']})"
              + (f" / 재개봉 {r['reReleaseDate']}" if r["reReleaseDate"] else "")
              + f" / {r['run']} / {r['genre']}")

    observed_by_work = state.get("observedPremiumFormats") or {}

    # 개봉 예정 후보 — precheck가 TMDB로 확정해 upcoming_candidates.json에 남긴 것 중
    # 피드에 없고, 오늘 KOBIS 후보로 확정된 작품이 아니고(관측이 있으면 그쪽 경로가 더
    # 강한 근거다), 쿨다운이 지난 것. **거른 다음** 아직 실린 적 없는 것 먼저·개봉 순으로
    # upcoming.MAX_OFFER편(upcoming.py 머리말 "트리거와 비용"). 이 단계는 TMDB를 다시
    # 부르지 않는다(토큰이 없어도 실린다).
    up_doc = upcoming.load_doc()
    up_before = json.dumps(up_doc, ensure_ascii=False, sort_keys=True)
    kobis_tmdb = {r["tmdbId"] for r in resolved_by_cd.values()}
    prompt_upcoming = upcoming.offerable(
        up_doc, upcoming.curated_tmdb_ids(data["works"]), today.date(), exclude=kobis_tmdb)
    # seen = 실제로 실은 후보 + KOBIS와 겹쳐 명시적으로 뺀 후보. 저장은 실행이 끝까지
    # 간 뒤에만 한다 — 중간에 죽으면 다음 날 같은 후보로 다시 켜진다(재시도).
    upcoming.mark_seen(up_doc, [c["tmdbId"] for c in prompt_upcoming], today.date())
    upcoming.mark_seen(up_doc, [c["tmdbId"] for c in up_doc.get("candidates") or []
                                if c["tmdbId"] in kobis_tmdb], today.date())
    for c in prompt_upcoming:
        print(f"개봉 예정 후보 {c['tmdbId']} {c['koTitle']} / {c['en']} / {c['date']} "
              f"/ {c.get('run')} / {c.get('genre')}")
    unreleased_ids = sorted(w["id"] for w in data["works"] if is_unreleased(w, today.date()))
    web_searches = BASE_WEB_SEARCHES + UPCOMING_SEARCHES_PER_CANDIDATE * len(prompt_upcoming)

    client = Anthropic()
    # cache_control: 웹 검색은 검색할 때마다 누적된 대화 전체를 다시 입력으로
    # 처리하므로, 프롬프트 캐싱 없이는 입력 토큰이 검색 횟수에 따라 눈덩이처럼
    # 불어난다 (첫 실행에서 확인: 12회 검색에 입력 ~33만 토큰). 캐시된 부분은
    # 기본 단가의 ~10%로 재사용된다. max_uses는 기본 6 — 8편 점검에 충분. 개봉 예정
    # 후보가 실린 날만 늘린다(BASE_WEB_SEARCHES 주석).
    with client.messages.stream(
        model="claude-sonnet-5-6",
        max_tokens=32000,
        # 5.5의 기본 effort는 high였고 5.6은 medium이다. 점검 깊이가 얕아지지 않게 적어 둔다.
        output_config={"effort": "high"},
        cache_control={"type": "ephemeral"},
        tools=[{"type": "web_search_20260209", "name": "web_search",
                "max_uses": web_searches}],
        messages=[{"role": "user",
                   "content": build_prompt(data["works"], prompt_candidates, today,
                                           observed_by_work, prompt_upcoming,
                                           unreleased_ids, web_searches,
                                           upcoming.horizon_days())}],
    ) as stream:
        message = stream.get_final_message()

    u = message.usage
    searches = getattr(getattr(u, "server_tool_use", None), "web_search_requests", 0) or 0
    cache_read = getattr(u, "cache_read_input_tokens", 0) or 0
    cache_write = getattr(u, "cache_creation_input_tokens", 0) or 0
    # claude-sonnet-5-6 단가 ($/1M): 입력 2 · 캐시 쓰기(5분) 2.5 · 캐시 읽기 0.2 · 출력 10, 검색 $0.01/회
    cost = (u.input_tokens * 2 + cache_write * 2.5 + cache_read * 0.2 + u.output_tokens * 10) / 1e6 + searches * 0.01
    print(f"토큰: 입력 {u.input_tokens:,} / 캐시쓰기 {cache_write:,} / 캐시읽기 {cache_read:,} / 출력 {u.output_tokens:,} / 검색 {searches}회")
    print(f"예상 비용(정가 기준): ${cost:.2f}")

    if message.stop_reason == "refusal":
        print("::error::모델이 요청을 거부함 (stop_reason=refusal)")
        return 1
    if message.stop_reason == "max_tokens":
        print("::error::응답이 max_tokens에서 잘림 — 결과를 신뢰할 수 없어 중단")
        return 1

    text = "".join(b.text for b in message.content if b.type == "text")
    result = extract_result(text)
    if not isinstance(result, dict):
        raise ValueError(f"응답 json이 객체가 아님({type(result).__name__}) — 결과를 신뢰할 수 없어 중단")
    # 칸마다 모양이 틀리면 빈 목록으로 본다(그 칸만 버린다).
    additions = _as_list(result.get("additions"))
    rejected = _as_list(result.get("rejected"))
    upcoming_adds = _as_list(result.get("upcomingAdditions"))
    upcoming_rejected = _as_list(result.get("upcomingRejected"))
    notices = [n for n in _as_list(result.get("notices")) if isinstance(n, str)]
    summary = result.get("summary") if isinstance(result.get("summary"), str) else ""

    # 모양이 틀린 변경은 그 작품 것만 뺀다(머리말 마지막 문단).
    changes, malformed = sanitize_changes(result.get("changes") or [])
    for target, why in malformed:
        print(f"::warning::변경 거절 {target}: {why}")
    # 같은 작품·필드의 변경은 마지막 값 하나로 접은 뒤 검증하고 이슈를 쓴다.
    changes, folded = fold_changes(changes, works_by_id)
    for n in folded:
        print(f"변경 접음 {n}")

    # 미개봉 작품의 공지 근거 배지 — 검증 못 한 포맷을 먼저 걸러 낸 뒤 기존 검증기로.
    checker = upcoming.EvidenceChecker()
    changes, announced_by_work, notes = screen_prerelease_badge_changes(
        changes, works_by_id, observed_by_work, today.date(), checker)
    for n in notes:
        print(f"::warning::공지 근거: {n}")
    validate_changes(changes, works_by_id, observed_by_work,
                     {wid: set(v) for wid, v in announced_by_work.items()}, today.date())

    issue_entries = list(auto_issues)
    # 장부(announced_formats.json)는 맨 끝에 최종 badges를 보고 쓴다(항목 8).
    evidence_by_work: dict = {}      # workId → (tmdbId, {code: 근거})
    for ch in changes:
        work = works_by_id[ch["workId"]]
        old_value = work.get(ch["field"])
        work[ch["field"]] = ch["value"]
        print(f"변경: {ch['workId']}.{ch['field']}: {old_value!r} -> {ch['value']!r}")
        print(f"  이유: {ch.get('reason', '')}")
        print(f"  출처: {ch['source']}")
        if ch["field"] == "badges":
            entry = {
                "kind": "badgeChange", "workId": ch["workId"],
                "field": "badges", "value": ch["value"], "previous": old_value,
                "reason": ch.get("reason", ""), "source": ch["source"],
            }
            evidence = announced_by_work.get(ch["workId"])
            if evidence:
                # 이슈 본문의 evidence는 맨 끝에 최종 badges로 다시 거른다(항목 8).
                entry["evidence"] = list(evidence.values())
                evidence_by_work[ch["workId"]] = (work.get("tmdbId"), evidence)
                for ev in evidence.values():
                    print(f"  공지 근거 {ev['format']}: {ev['source']} — {ev['quote']!r}")
            issue_entries.append(entry)

    accepted, add_rejects = validate_additions(
        additions, works_by_id, prompt_candidates, resolved_by_cd)
    for movie_cd, why in add_rejects:
        print(f"::warning::추가 거부 {movie_cd}: {why}")

    for work in accepted:
        movie_cd = work.pop("_movieCd")
        source = work.pop("_source")
        reason = work.pop("_reason")
        data["works"].append(work)
        works_by_id[work["id"]] = work
        # 매핑표에도 넣어야 다음 screening.py 실행이 이 작품을 상영 중으로 잡는다.
        # 넣지 않으면 같은 movieCd가 영원히 후보로 다시 올라온다. kobisNm은 모델이
        # 쓴 제목이 아니라 KOBIS가 실제로 보낸 제목을 그대로 둔다 — 제목 매칭은
        # 보조 수단이고, 그 보조 수단은 KOBIS 표기와 맞아야 쓸모가 있다.
        kobis_nm = next((c["kobisNm"] for c in offered
                         if str(c["movieCd"]) == movie_cd), work["title"])
        add_movie_mapping(work["id"], movie_cd, kobis_nm)
        screening.mark_candidate_handled(state, movie_cd, "added",
                                         f"{work['id']} 추가", today.date())
        print(f"추가: {work['id']} ({work['title']} / {work['en']}) "
              f"movieCd={movie_cd} tmdbId={work['tmdbId']} badges={work['badges']}")
        print(f"  이유: {reason}")
        print(f"  출처: {source}")
        issue_entries.append({
            "kind": "newWork", "workId": work["id"], "title": work["title"],
            "movieCd": movie_cd, "tmdbId": work["tmdbId"],
            "badges": work["badges"], "recommendedFormat": work["recommendedFormat"],
            "hook": work["hook"], "reason": reason, "source": source,
        })

    # 모델이 거절한 것 + 검증기가 거부한 것 + 아무 말 없이 지나간 것을 모두
    # 처리 기록에 남긴다. 마지막 경우를 빼먹으면 같은 후보로 매일 유료 단계가
    # 켜진다 — precheck의 트리거 6이 이 기록을 보고 판단하기 때문이다.
    verdicts = {str(r.get("movieCd")): (r.get("reason") or "이유 없음")
                for r in rejected if isinstance(r, dict)}
    verdicts.update({cd: why for cd, why in add_rejects})
    added_cds = {e["movieCd"] for e in issue_entries if e["kind"] == "newWork"}
    for r in needs_human:
        issue_entries.append({
            "kind": "needsHuman", "movieCd": r["movieCd"], "kobisNm": r["kobisNm"],
            "reason": r["reason"], "candidates": r.get("candidates") or [],
        })
    for cand in offered:
        movie_cd = str(cand["movieCd"])
        if movie_cd in added_cds:
            continue
        screening.mark_candidate_handled(
            state, movie_cd, "rejected",
            verdicts.get(movie_cd, "이번 실행에서 영화로 확인되지 않음"), today.date())

    # 개봉 예정작 — 근거를 먼저 받아 확인하고(네트워크), 검증기는 그 결과만 본다.
    # 근거를 볼 후보는 프롬프트에 실은 것 중 상한 안의 것뿐이다. 제목은 TMDB 확정값만
    # 쓴다 — 모델이 쓴 title로 페이지를 맞춰 보면 다른 작품 기사로도 통과할 수 있다.
    up_by_id = {c["tmdbId"]: c for c in prompt_upcoming}
    verified_by_tmdb, failures_by_tmdb = {}, {}
    for add in upcoming_adds[:MAX_UPCOMING_ADDITIONS]:
        tid = _as_int(add.get("tmdbId")) if isinstance(add, dict) else None
        cand = up_by_id.get(tid)
        if cand is None or not isinstance(add.get("badges"), list):
            continue
        try:
            verified, failures = checker.verify(
                add.get("evidence"), [cand["koTitle"], cand["en"], cand.get("originalTitle")],
                wanted={b for b in add["badges"] if isinstance(b, str)})
        except Exception as e:  # noqa: BLE001 — checker는 예외를 내지 않지만, 내더라도 이 한 편만
            verified, failures = {}, [{"format": None, "source": None,
                                       "why": f"근거 확인 중 오류 {type(e).__name__}: {e}"}]
        verified_by_tmdb[tid], failures_by_tmdb[tid] = verified, failures
        for f in failures:
            print(f"::warning::공지 근거: {cand['koTitle']}({tid}) {f['format'] or '(포맷 없음)'} 버림 — "
                  f"{f['why']} ({f['source'] or '출처 없음'})")
    up_accepted, up_rejects = validate_upcoming_additions(
        upcoming_adds, works_by_id, prompt_upcoming, verified_by_tmdb)
    for tid, why in up_rejects:
        print(f"::warning::개봉 예정 추가 거부 {tid}: {why}")

    for work in up_accepted:
        evidence = work.pop("_evidence")
        dropped = work.pop("_dropped")
        source = work.pop("_source")
        reason = work.pop("_reason")
        model_title = work.pop("_modelTitle")
        data["works"].append(work)
        works_by_id[work["id"]] = work
        # kobis_movies.json 매핑은 아직 없다(movieCd가 없다). 개봉 이틀 전 KOBIS에
        # 뜨면 precheck가 tmdbId로 알아보고 자동 매핑한다(screening.automap_known_works).
        upcoming.mark_handled(up_doc, work["tmdbId"], "added", f"{work['id']} 추가",
                              today.date())
        evidence_by_work[work["id"]] = (work["tmdbId"], evidence)
        if isinstance(model_title, str) and model_title.strip() and model_title.strip() != work["title"]:
            print(f"  제목은 TMDB 값을 씀: 모델 {model_title.strip()!r} → {work['title']!r}")
        print(f"개봉 예정 추가: {work['id']} ({work['title']} / {work['en']}) "
              f"{work['date']} tmdbId={work['tmdbId']} badges={work['badges']}"
              + (f" (근거 없어 뺀 포맷 {dropped})" if dropped else ""))
        for ev in evidence.values():
            print(f"  공지 근거 {ev['format']}: {ev['source']} — {ev['quote']!r}")
        issue_entries.append({
            "kind": "newWork", "upcoming": True, "workId": work["id"],
            "title": work["title"], "tmdbId": work["tmdbId"], "date": work["date"],
            "badges": work["badges"], "recommendedFormat": work["recommendedFormat"],
            "hook": work["hook"], "evidence": list(evidence.values()),
            "droppedFormats": [f for f in failures_by_tmdb.get(work["tmdbId"], [])],
            "reason": reason, "source": source,
        })

    # 추가하지 않은 개봉 예정 후보는 전부 처리 기록에 남긴다 — 7일 쿨다운. 근거 검증
    # 실패 사유도 붙인다(다음에 이슈·로그를 볼 사람이 "왜 또 안 들어갔나"를 알 수 있게).
    up_verdicts = {_as_int(r.get("tmdbId")): str(r.get("reason") or "이유 없음")
                   for r in upcoming_rejected if isinstance(r, dict)}
    up_verdicts.update({tid: why for tid, why in up_rejects if tid is not None})
    added_tmdb = {w["tmdbId"] for w in up_accepted}
    for c in prompt_upcoming:
        if c["tmdbId"] in added_tmdb:
            continue
        why = up_verdicts.get(c["tmdbId"], "이번 실행에서 판단되지 않음")
        fails = failures_by_tmdb.get(c["tmdbId"])
        if fails:
            why += " / 근거 검증: " + "; ".join(f"{f['format']} {f['why']}" for f in fails[:4])
        why = why[:500]
        upcoming.mark_handled(up_doc, c["tmdbId"], "rejected", why, today.date())

    # 변경을 적용한 *뒤* 검사한다 — 이 실행이 badges를 올려놓고 hook을 빠뜨렸는지가
    # 관심사이므로, 반영 전 상태가 아니라 반영 후 상태를 봐야 한다. 새로 추가한
    # 작품도 같은 불변식을 지나간다.
    validate_hook_invariant(data["works"])
    fill_run_from_meta(data["works"])
    validate_meta_invariant(data["works"])
    # 발행 직전 감사(audit_feed.py)와 같은 규칙을 쓰기 전에 한 번 더. 여기서
    # 걸리면 아무것도 쓰지 않는다.
    problems = audit_feed.audit(data["works"])
    if problems:
        raise ValueError("피드 감사 실패: " + " / ".join(problems))

    # 공지 근거 장부 — **최종 피드 badges에 남은 포맷만**(항목 8). 같은 응답의 뒤 변경이
    # 배지를 되돌렸거나(["IMAX190"] 다음 ["STD"]) 다른 경로로 빠졌으면 적지 않는다.
    # 이슈 본문의 evidence도 같은 기준으로 거른다.
    announced_doc = upcoming.load_announced()
    announced_before = json.dumps(announced_doc, ensure_ascii=False, sort_keys=True)
    for wid, (tmdb_id, evidence) in evidence_by_work.items():
        final = (works_by_id.get(wid) or {}).get("badges") or []
        upcoming.record_announced(announced_doc, wid, tmdb_id, evidence, today.date(),
                                  final_badges=final)
    for entry in issue_entries:
        if entry.get("evidence") and entry.get("workId") in works_by_id:
            final = set(works_by_id[entry["workId"]].get("badges") or [])
            entry["evidence"] = [ev for ev in entry["evidence"] if ev.get("format") in final]

    # 변경이 없어도 '이 날짜에 점검됨'을 앱의 "N월 N일 기준" 라벨에 반영한다.
    data["dataTimestamp"] = today.strftime("%Y-%m-%dT%H:%M:%S+09:00")
    screening.write_json(CURATED, data)
    screening.save_state_file(state)
    if json.dumps(up_doc, ensure_ascii=False, sort_keys=True) != up_before:
        upcoming.save_doc(up_doc)
    if json.dumps(announced_doc, ensure_ascii=False, sort_keys=True) != announced_before:
        upcoming.save_announced(announced_doc)
    record_changes(issue_entries, data["dataTimestamp"])

    # notices는 이슈로 만들지 않는다 — 매일 열리던 "확인 필요" 이슈를 폐지했다
    # (계약 "봇 동작" 4). Actions 로그와 단계 요약에만 남긴다.
    if notices:
        print("\n확인 필요:")
        for n in notices:
            print(f"  - {n}")

    print(f"\n점검 완료 — 변경 {len(changes)}건, 추가 {len(accepted)}편, "
          f"추가 거부 {len(add_rejects)}건, 개봉 예정 추가 {len(up_accepted)}편"
          f"(후보 {len(prompt_upcoming)}편, 거부 {len(up_rejects)}건), "
          f"근거 페이지 확인 {checker.fetches}회, 확인 필요 {len(notices)}건")
    if summary:
        print(f"요약: {summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
