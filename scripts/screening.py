#!/usr/bin/env python3
"""KOBIS 상영스케줄 → `screening.json` (앱이 읽는 "지금 상영 중" 목록).

`docs/screening-contract.md` v1의 "봇 동작" 1~3과 "파일 3/4"를 구현한 것이다.
표준 라이브러리만 쓴다 — 인증·쿠키·CSRF·API 키가 없는 공개 엔드포인트다.

    POST https://www.kobis.or.kr/kobis/business/mast/thea/findSchedule.do
         theaCd=<6자리>&showDt=<yyyyMMdd>
    → {"theater": [...], "schedule": [{"scrnNm", "movieNm", "movieCd", "showTm"}, ...]}

## 판정의 핵심 — 관 이름이 아니라 제목 접미사가 포맷이다

CGV 용산 16관(SCREENX)이 2D 영화를 `(디지털)`로 튼다. 그래서 "이 관에서 이
작품이 포맷 Y로 상영 중"은 `scrnNm`이 그 관이고 **`movieNm` 접미사가 Y**일
때만 성립한다. 예외는 `SUPERPLEX`·`DOLBYVISION`처럼 *관 속성* 포맷이다 —
영화가 그 포맷으로 마스터링되는 게 아니라 관이 그런 관이라서, 이 관에서
`(디지털)`로 걸리면 그 관 속성 코드로 인정한다.

## 계약과 다르게 구현한 두 곳 (앱의 FormatCode가 근거)

- `(4D)` → 계약 표는 "`4DX` 또는 `MX4D`"라고 적었지만 `FormatCode`에 `MX4D`가
  없다. 실제로 MX4D 관(coexMx4d 등 3곳)의 `curated.json` `fmt`도 `["4DX"]`이고
  `MX4D`는 화면 표시용 `badge`일 뿐이다. 그래서 `(4D)`는 언제나 `4DX`를 낸다.
- 관 속성 돌비 코드는 계약 표의 `DOLBY_VISION`이 아니라 `DOLBYVISION`이다
  (`FormatCode.dolbyVision` raw value). 전용 돌비 시네마관의 `DOLBY`와 다른
  코드이며, 섞으면 앱의 포맷 적합도 점수가 틀어진다.

## 매칭할 때 공백

`scrnNm`에 꼬리 공백이 붙어 오는 극장이 있다(005043의 `"10관 "`). 반대로
매핑표에는 머리 공백을 그대로 넣어 만든 패턴이 있다(`"^\\ 4DX관$"` 3곳 —
012057·001298·001289는 KOBIS가 실제로 `" 4DX관"`을 보낸다). 그래서 strip한
이름으로 먼저 맞춰 보고, 안 맞으면 원문으로 한 번 더 맞춘다. 원문으로만
맞은 관은 매핑표를 고치라는 신호로 경고에 남긴다.
(`"Dolby Atoms관"`(002309)은 KOBIS의 오타지만 실제 문자열이므로 패턴이
그대로 오타를 담고 있다 — 고치면 안 된다.)

종료 코드: 0 성공 / 2 발행 불가(매핑·수집 실패) / 3 프리미엄 행 급감(전송
장애 의심). 2·3은 `screening_abort.txt`에 한 줄 이유를 남겨 워크플로우가
이슈로 만든다.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
REPO_ROOT = Path(__file__).resolve().parent.parent

HALLS_MAP = REPO_ROOT / "kobis_halls.json"
MOVIES_MAP = REPO_ROOT / "kobis_movies.json"
CURATED = REPO_ROOT / "curated.json"
SCREENING = REPO_ROOT / "screening.json"
STATE = REPO_ROOT / "screening_state.json"
CANDIDATES = REPO_ROOT / "screening_candidates.json"
CHANGES = REPO_ROOT / "screening_changes.json"
ABORT = REPO_ROOT / "screening_abort.txt"

KOBIS_URL = "https://www.kobis.or.kr/kobis/business/mast/thea/findSchedule.do"

# 브라우저형 헤더. 국내 공공 사이트는 UA나 Referer가 없는 요청을 말없이 버리는
# 경우가 있고, 이 엔드포인트는 페이지 안에서 XHR로 호출되는 것이라 Referer가
# 자연스럽다. robots.txt는 `allow: /`이고 자동 수집 금지 문구도 없다(분석 문서
# 2-4). 초당 한 건 아래로 두드리므로 위장해서 부하를 숨기는 것이 아니다.
REQUEST_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/140.0.0.0 Safari/537.36"),
    "Referer": "https://www.kobis.or.kr/kobis/business/mast/thea/findSchedule.do",
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8",
    "X-Requested-With": "XMLHttpRequest",
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
}

HORIZON_DAYS = 3
# 로컬(한국)에서는 회당 0.44초인데 GitHub 러너(미국)에서는 3.4초가 나온다.
# 2026-09-20 CI dry run: 83곳 × 3일 = 249회에 14분 03초. 성공은 하지만 느리다.
REQUEST_TIMEOUT = 10
# 서버 자체 지연(러너에서 ~3.4초)이 이미 호출 간격을 벌려 주므로 잠깐만 쉰다.
# 이 값이 실제로 의미를 갖는 건 응답이 빠른 곳에서 돌 때(로컬 0.44초)뿐이다.
REQUEST_SLEEP = 0.1
# 전체 벽시계 예산. 넘으면 수집을 멈추고 남은 요청을 실패로 처리한 뒤 아래
# "절반 이상 실패" 규칙이 발행 여부를 정한다. 워크플로우의 step timeout(30분)
# 보다 짧게 둔다 — 러너가 단계를 죽이면 이유를 적을 기회조차 없기 때문이다.
DEFAULT_BUDGET_SECONDS = 25 * 60
# 연속 실패가 이만큼 쌓이면 예산이 남았어도 즉시 접는다. 2026-09-21 실행이
# 정확히 이 경우였다 — KOBIS가 러너에서 아예 응답하지 않아 126회 시도가 전부
# 10초 타임아웃으로 죽었고, 성공이 단 한 건도 없는 채로 예산 25분을 다 썼다.
# 실패는 빈 응답이 아니라 예외다(응답이 오면 스케줄이 비어도 성공으로 센다).
# 그래서 연속 예외 10건은 "이 실행은 가망이 없다"는 뜻이다 — 3분 안에 접고
# 같은 이유를 이슈로 올리는 편이 러너 25분을 태우는 것보다 낫다.
OUTAGE_FAILURE_STREAK = 10
THEATER_FAILURE_ABORT_RATIO = 0.5
PREMIUM_DROP_ABORT_RATIO = 0.5
# 3일 창은 이미 today..today+2를 덮는다. 그래서 연속 3회(같은 날 재실행은 세지
# 않으므로 실질적으로 3일)를 비우면 "예정된 프리미엄 상영이 5일 가까이 전혀
# 없었다"는 뜻이 된다(오늘 창이 비고 → 다음 실행의 창도 비고 → 그다음도 비면,
# 그 사이 실제로 상영이 없었던 날은 최소 이 정도다). moana·minions처럼
# lastPremiumSeen이 아예 없는 작품을 7일까지 기다리면 영영 은퇴하지 못하는
# 문제(2026-09-27)가 있었다 — 그래서 임계값을 낮췄다.
RETIRE_AFTER_EMPTY_RUNS = 3
# 파이프라인이 처음 KOBIS를 수집하기 시작한 날. lastPremiumSeen도 noPremiumSince도
# 없는 레거시 상태(스트릭만 있고 언제부터 비었는지 기록이 없던 시절)의 최후
# 폴백이다 — 그 이전 상영 여부는 이 봇이 관측한 적이 없다.
PIPELINE_START_DATE = "2026-09-19"
# 한 번 처리한(추가했거나 이유를 달아 거절한) 후보를 다시 제안하기까지 기다리는
# 날수. 같은 후보로 매일 유료 단계를 켜지 않기 위한 것이고, 그렇다고 영영
# 잊지도 않는다 — 극장 수가 늘거나 거절 사유가 낡을 수 있다.
CANDIDATE_REOFFER_DAYS = 7

# 작품 접미사 → 앞의 주석 참고. IMAX만 관에 따라 코드가 갈린다.
SUFFIX_IMAX = "IMAX"
SUFFIX_4D = "4D"
SUFFIX_SCREENX = "ScreenX"
SUFFIX_DOLBYCINEMA = "DOLBYCINEMA"
# 작품이 그 포맷으로 만들어졌다는 표시. 후보 발굴의 자격 조건이다 — 아래
# `aggregate()` 주석 참고. 관 속성 포맷(`(디지털)`)은 여기 들어가지 않는다.
PREMIUM_SUFFIXES = frozenset(
    {SUFFIX_IMAX, SUFFIX_4D, SUFFIX_SCREENX, SUFFIX_DOLBYCINEMA})

# 관이 그런 관인 포맷. 이 관에서 `(디지털)`은 "상영 중"이다.
HALL_ATTRIBUTE_FORMATS = ("SUPERPLEX", "DOLBYVISION")

GENERAL_SUFFIX_PREFIX = "디지털"      # "디지털", "디지털 더빙"

# 영화가 아닌 편성을 제목만으로 걸러내는 키워드. KOBIS 특수관 편성에는 콘서트
# 실황·라이브뷰잉·뮤지컬이 적지 않다 — 아이유 콘서트 한 편이 전국 26개 극장의
# IMAX·ScreenX·4DX에 걸려 있었다. 이들을 프롬프트에 넣으면 웹 검색 6회를
# "이건 영화가 아니다"를 확인하는 데 써 버린다.
#
# 최종 방어선은 어디까지나 `tmdbId` 필수 규칙이다. 이 정규식은 그 앞에 두는
# **비용 절감용 사전 필터**이고, 그래서 두 가지를 의도적으로 지켰다:
#   - `더빙`은 넣지 않는다. 더빙판은 영화다.
#   - ASCII 키워드는 단어 경계를 요구한다. `LIVE`를 부분 문자열로 잡으면
#     "DELIVERY"가, `TOUR`는 "DETOUR"가 걸린다.
# 그래도 콘서트 실황 *다큐멘터리*처럼 TMDB에 있는 작품이 이 그물에 걸릴 수
# 있다. 그때는 사람이 kobis_movies.json에 직접 넣으면 된다 — 로그에 이유가
# 남으므로 조용히 사라지지는 않는다.
NONFILM_PATTERNS = (
    "콘서트", "실황", "라이브 ?뷰잉", "뮤지컬", "오페라", "발레", "공연", "팬미팅",
    r"\bCONCERT\b", r"\bLIVE\b", r"\bTOUR\b",
)
NONFILM_RE = re.compile("|".join(NONFILM_PATTERNS), re.IGNORECASE)


def nonfilm_reason(kobis_nm: str):
    """제목이 비영화 키워드에 걸리면 걸린 키워드를, 아니면 None."""
    m = NONFILM_RE.search(kobis_nm or "")
    return m.group(0) if m else None
SUFFIX_RE = re.compile(r"\(([^()]*)\)$")
PRICE_PREFIX_RE = re.compile(r"^\s*\[[^\]]*\]\s*")
RESURVEY_RE = re.compile(r"^\s*RESURVEY\b")


class Abort(Exception):
    """발행을 멈춰야 하는 상태. code는 프로세스 종료 코드."""

    def __init__(self, code: int, reason: str):
        super().__init__(reason)
        self.code = code
        self.reason = reason


# ---------------------------------------------------------------- 제목 파싱

def clean_title(movie_nm: str) -> tuple[str, str | None]:
    """`movieNm` → (접미사·특가 접두를 벗긴 제목, 접미사 또는 None)."""
    nm = html.unescape(movie_nm or "").strip()
    suffix = None
    m = SUFFIX_RE.search(nm)
    if m:
        suffix = m.group(1).strip()
        nm = nm[: m.start()].strip()
    nm = PRICE_PREFIX_RE.sub("", nm).strip()
    return nm, suffix


def hall_imax_code(fmts: set) -> str:
    """관이 1.43:1을 투사하면 IMAX43, 아니면 IMAX190 (계약 표)."""
    return "IMAX43" if "IMAX43" in fmts else "IMAX190"


def format_for_row(suffix: str | None, hall_fmts: set) -> str | None:
    """접미사 + 관 포맷 목록 → 앱 FormatCode. 포맷 상영이 아니면 None."""
    if suffix is None:
        return None
    if suffix == SUFFIX_IMAX:
        return hall_imax_code(hall_fmts)
    if suffix == SUFFIX_4D:
        return "4DX"
    if suffix == SUFFIX_SCREENX:
        return "SCREENX"
    if suffix == SUFFIX_DOLBYCINEMA:
        # 메가박스는 Dolby Atmos관(= 앱의 DOLBYVISION) 상영도 `(DOLBYCINEMA)`로
        # 적는다. 6곳 전부 그렇다. 그대로 `DOLBY`를 내면 돌비 시네마 전용관과
        # 섞여 앱의 포맷 적합도 15점이 잘못 붙는다 — `FormatCode.dolbyVision`
        # 주석이 바로 그걸 막으려고 코드를 나눠 둔 것이므로, 관이 전용관이 아니라
        # 선언했으면 관 쪽을 따른다.
        if "DOLBY" not in hall_fmts and "DOLBYVISION" in hall_fmts:
            return "DOLBYVISION"
        return "DOLBY"
    if suffix.startswith(GENERAL_SUFFIX_PREFIX):
        # 일반 상영. 관 속성 포맷일 때만 인정한다.
        for code in HALL_ATTRIBUTE_FORMATS:
            if code in hall_fmts:
                return code
        return None
    return None   # (VR) 등


def premium_code(suffix: str | None, hall_fmts: set) -> str | None:
    """진짜 프리미엄 접미사 → **작품 배지** 코드. 관 속성 상영이면 None.

    `format_for_row`와 다른 점은 `(DOLBYCINEMA)` 하나다. 그 함수는 *관*에 붙일
    코드를 고르므로 Atmos관의 `(DOLBYCINEMA)`를 DOLBYVISION으로 내지만, 작품
    배지 쪽에서 DOLBYVISION은 금지된 관 속성 코드다. 작품이 돌비 시네마용으로
    배급된다는 표시는 접미사 그 자체이므로 배지 근거로는 언제나 DOLBY다.

    작품 배지는 이 함수가 낸 코드로만 뒷받침된다(2026-09-24 사고 — 관측 없는
    배지 다섯 개가 붙은 작품이 앱에 들어갔다).
    """
    if suffix == SUFFIX_IMAX:
        return hall_imax_code(hall_fmts)
    if suffix == SUFFIX_4D:
        return "4DX"
    if suffix == SUFFIX_SCREENX:
        return "SCREENX"
    if suffix == SUFFIX_DOLBYCINEMA:
        return "DOLBY"
    return None


HALL_ATTRIBUTE_SET = frozenset(HALL_ATTRIBUTE_FORMATS)


def premium_formats_of(cand: dict) -> set:
    """후보 하나의 "배지 근거가 되는" 관측 포맷.

    `premiumFormats`(프리미엄 접미사 수준 관측, 2026-09-24~)가 있으면 그것을,
    없으면(그 전 코드가 쓴 후보 파일) `formats`에서 관 속성 코드를 뺀 것을 쓴다.
    옛 파일의 DOLBYVISION은 `(DOLBYCINEMA)`에서 왔는지 `(디지털)`에서 왔는지
    알 수 없으므로 근거로 치지 않는다 — 모르면 없는 것이다.
    """
    if isinstance(cand.get("premiumFormats"), list):
        return {str(f) for f in cand["premiumFormats"]}
    return {str(f) for f in (cand.get("formats") or [])} - HALL_ATTRIBUTE_SET


# ---------------------------------------------------------------- 수집

def fetch_schedule(thea_cd: str, show_dt: str) -> list:
    body = urllib.parse.urlencode({"theaCd": thea_cd, "showDt": show_dt}).encode()
    req = urllib.request.Request(KOBIS_URL, data=body, headers=dict(REQUEST_HEADERS))
    with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as r:
        payload = json.loads(r.read().decode("utf-8"))
    schedule = payload.get("schedule")
    return schedule if isinstance(schedule, list) else []


def collect_live(thea_cds: list, dates: list, warn, budget_seconds: float) -> dict:
    """{theaCd: {yyyyMMdd: [row, ...]}}. 실패한 (극장, 날짜)는 키가 없다.

    실패 집합을 **비관적으로** 들고 간다 — 성공한 것만 지운다. 그래서 시간
    예산이 끊겨 아예 시도조차 못한 (극장, 날짜)도 자동으로 실패로 남고, 그
    뒤의 "절반 이상 실패 → 발행 중단" 판정을 예산 초과에도 그대로 쓸 수 있다.
    끝까지 다 돌고 나서 판정하므로, 예산이 마지막 한두 극장에서 끊긴 경우에는
    (실패율이 낮으니) 그대로 발행된다 — 그게 맞다.

    진행 줄을 극장마다 하나씩, flush해서 찍는다. 2026-09-20 CI dry run에서
    이 단계가 14분 걸렸는데 로그에 "어디서 시간을 쓰는지"가 전혀 없어 느린
    것인지 멈춘 것인지 구분할 수 없었다. 회당 지연을 같이 찍으면 그 판단이
    로그만 보고 된다.
    """
    started = time.monotonic()
    raw: dict = {cd: {} for cd in thea_cds}
    failed = {dt: set(thea_cds) for dt in dates}
    budget_hit = None
    outage_hit = None
    streak = 0
    total = len(thea_cds) * len(dates)
    done = 0

    for show_dt in dates:
        if budget_hit or outage_hit:
            break
        for cd in thea_cds:
            elapsed = time.monotonic() - started
            if elapsed >= budget_seconds:
                budget_hit = (show_dt, cd, elapsed)
                break
            if streak >= OUTAGE_FAILURE_STREAK:
                outage_hit = (show_dt, streak, elapsed)
                break

            t0 = time.monotonic()
            rows = None
            for attempt in (1, 2):
                try:
                    rows = fetch_schedule(cd, show_dt)
                    break
                except (urllib.error.URLError, urllib.error.HTTPError,
                        json.JSONDecodeError, OSError, ValueError) as e:
                    if attempt == 2:
                        warn(f"{cd} {show_dt} 수집 실패: {e}")
                    else:
                        time.sleep(REQUEST_SLEEP * 2)
            latency = time.monotonic() - t0
            done += 1

            if rows is None:
                streak += 1
                mark = f"실패(연속 {streak})"
            else:
                streak = 0
                raw[cd][show_dt] = rows
                failed[show_dt].discard(cd)
                mark = f"{len(rows):4d}행"
            print(f"  [{done:3d}/{total}] {elapsed:6.1f}s {cd} {show_dt} "
                  f"{latency:5.2f}s {mark}", flush=True)
            time.sleep(REQUEST_SLEEP)

        n_failed = len(failed[show_dt])
        print(f"  {show_dt}: 수집 {len(thea_cds) - n_failed}곳 / 실패 {n_failed}곳 "
              f"(경과 {time.monotonic() - started:.0f}초)", flush=True)

    if budget_hit:
        dt, cd, elapsed = budget_hit
        warn(f"시간 예산 {budget_seconds:.0f}초 초과 ({elapsed:.0f}초 경과) — "
             f"{dt} {cd}에서 수집을 멈춘다. 남은 요청은 실패로 처리")
    if outage_hit:
        dt, n, elapsed = outage_hit
        warn(f"연속 {n}회 실패 ({elapsed:.0f}초 경과) — KOBIS 응답 없음으로 보고 "
             f"{dt}에서 수집을 접는다. 남은 요청은 실패로 처리")

    # 날짜 하나라도 절반 이상 실패하면 발행하지 않는다. 3일 창을 약속하고
    # 하루치만 싣는 것은 조용한 데이터 손실이다(빠진 날의 상영이 "없음"이 된다).
    for show_dt in dates:
        n_failed = len(failed[show_dt])
        if not thea_cds or n_failed / len(thea_cds) < THEATER_FAILURE_ABORT_RATIO:
            continue
        collected = len(thea_cds) - n_failed
        detail = (f"{show_dt} 수집 실패 극장 {n_failed}/{len(thea_cds)}곳 "
                  f"— 절반 이상 실패해 발행 중단")
        if outage_hit:
            detail = (f"KOBIS 응답 없음(연속 {outage_hit[1]}회 실패로 조기 중단): "
                      f"{collected}/{len(thea_cds)} 극장 수집 ({show_dt} 기준) — {detail}")
        elif budget_hit:
            detail = (f"시간 예산 초과: {collected}/{len(thea_cds)} 극장 수집 "
                      f"({show_dt} 기준) — {detail}")
        raise Abort(2, detail)
    return raw


def load_offline(path: Path) -> tuple[dict, list]:
    """고정 픽스처 {theaCd: {yyyyMMdd: [row,...]}} 를 읽고 날짜 창을 되돌린다.

    픽스처의 창은 픽스처를 뜬 날의 3일이라 실제 오늘과 어긋난다. 오프라인
    실행은 재현 가능해야 하므로 실제 오늘이 아니라 **픽스처가 담고 있는
    날짜**를 창으로 쓰고, 그 중 가장 이른 날을 '오늘'로 삼는다.
    """
    raw = json.loads(path.read_text(encoding="utf-8"))
    dates = sorted({dt for per_thea in raw.values() for dt in per_thea})[:HORIZON_DAYS]
    if not dates:
        raise Abort(2, f"오프라인 픽스처에 날짜가 없음: {path}")
    return raw, dates


# --------------------------------------- 상태·후보 파일 (precheck·큐레이션 공용)
#
# `screening_state.json` / `screening_candidates.json`의 임자는 이 모듈이다.
# precheck.py와 daily_curation.py는 아래 함수로만 읽고 쓴다 — 같은 파일을 두
# 군데서 각자 해석하면 "처리했는데 또 제안"이 조용히 생긴다.

def load_state_file() -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {}


def save_state_file(state: dict) -> None:
    write_json(STATE, state)


def load_candidates_file() -> list:
    if not CANDIDATES.exists():
        return []
    data = json.loads(CANDIDATES.read_text(encoding="utf-8"))
    return data if isinstance(data, list) else []


def parse_iso(s):
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def offerable_candidates(candidates: list, state: dict, today) -> list:
    """아직 처리하지 않았거나, 처리한 지 CANDIDATE_REOFFER_DAYS일이 지난 후보."""
    handled = state.get("handledCandidates") or {}
    out = []
    for c in candidates:
        rec = handled.get(str(c.get("movieCd")))
        if rec:
            when = parse_iso((rec or {}).get("date"))
            if when is None or (today - when).days < CANDIDATE_REOFFER_DAYS:
                continue
        out.append(c)
    return out


def mark_candidate_handled(state: dict, movie_cd: str, action: str,
                           reason: str, today) -> None:
    handled = state.setdefault("handledCandidates", {})
    handled[str(movie_cd)] = {
        "date": today.isoformat(),
        # "added" | "rejected" | "needsHuman" | "mapped"(이미 있는 작품에 자동 매핑)
        "action": action,
        "reason": reason,
    }


# --------------------------------------- kobis_movies.json 쓰기 · 이슈 파일 (공용)
#
# 둘 다 원래 daily_curation.py에 있었다. 2026-12-07에 이리로 옮겼다 — 자동 매핑이
# Claude 단계가 돌지 않는 날에도(precheck.py) 일어나야 하는데, daily_curation.py는
# anthropic SDK를 import하므로 SDK가 깔리지 않는 날의 무료 단계가 가져다 쓸 수 없다.

def add_movie_mapping(work_id: str, movie_cd: str, kobis_nm: str,
                      note: str = None) -> None:
    """`kobis_movies.json`에 workId → movieCd를 넣는다 (계약 "파일 2").

    curated.json에 작품만 넣고 여기를 빼먹으면 이 모듈이 그 movieCd를 계속
    "작품이 아닌 후보"로 보고 매일 다시 제안한다. 추가와 매핑은 한 트랜잭션.
    """
    doc = json.loads(MOVIES_MAP.read_text(encoding="utf-8"))
    entry = {"movieCd": str(movie_cd), "kobisNm": kobis_nm}
    if note:
        entry["note"] = note
    doc.setdefault("works", {})[work_id] = entry
    write_json(MOVIES_MAP, doc)


def record_changes(entries: list, checked_at: str) -> None:
    """이슈로 만들 변경을 `screening_changes.json`에 **덧붙인다**.

    이 모듈이 먼저 돌아 은퇴를 여기에 적으므로 덮어쓰면 안 된다. 워크플로우는
    이 파일 하나만 보고 이슈를 연다 (계약 "봇 동작" 4).
    """
    if not entries:
        return
    payload = {"generatedAt": checked_at, "changes": []}
    if CHANGES.exists():
        try:
            existing = json.loads(CHANGES.read_text(encoding="utf-8"))
            payload["changes"] = existing.get("changes") or []
        except (json.JSONDecodeError, AttributeError):
            pass
    payload["changes"].extend(entries)
    write_json(CHANGES, payload)


# --------------------------------------- 이미 있는 작품에 자동 매핑 (2026-12-07~)
#
# 개봉 예정작은 KOBIS에 뜨기 전에 피드에 들어온다(손으로, 또는 upcoming.py 경로로).
# 그때는 movieCd가 없어 kobis_movies.json에 매핑을 넣을 수 없다. 개봉 이틀 전 그
# 작품이 KOBIS 특수관 편성에 뜨면 이 모듈은 그것을 "새 작품 후보"로 올리고, 그대로
# 두면 모델이 같은 작품을 또 추가하려다 거절당하기를 반복하는 동안 screening.json에는
# 그 작품의 상영관이 비고, 비어 있는 실행이 은퇴 카운터를 올린다.
#
# 후보를 TMDB로 확정한 tmdbId가 이미 curated.json에 있으면 그건 새 작품이 아니라
# 매핑이 빠진 작품이다 — 모델에게 넘기지 않고 여기서 매핑한다. 다만 매핑은 한 번
# 들어가면 영구적이라(그 movieCd의 상영이 계속 그 작품으로 잡힌다) tmdbId 일치 하나로는
# 부족하다. tmdb_resolve는 정확히 일치하는 제목이 한 건이면 연도를 보지 않고 고르므로
# 동명이작을 잘못 고를 수 있다 — screening_state.json에는 2026년 《폭설》 후보에 2024년
# 다른 작품의 id가 붙었던 기록이 있다(codex 검토). 그래서 아래를 **모두** 만족할 때만
# 자동으로 하고, 하나라도 어긋나면 사람에게 넘긴다(needsHuman):
#
#   - tmdbId 일치
#   - 제목: KOBIS 제목(접미사·특가 접두를 뗀 것)과 작품 title을 문장부호·공백을 지우고
#     비교해 같거나 한쪽이 다른 쪽을 포함
#   - 작품 date가 오늘 -AUTOMAP_PAST_DAYS ~ +개봉 예정 창 안 (지금 개봉하는 작품만)
#   - movieCd 앞 네 자리(KOBIS 등록연도)가 작품 개봉연도 -3 ~ +1
#     (tmdb_resolve 머리말의 실측: 등록이 개봉보다 0~3년 앞선다)
#   - 그 movieCd가 kobis_movies.json의 **다른** 작품에도, ignore에도 없음. 수집이 실패한
#     날에는 어제 후보 파일을 읽으므로, 그 사이 사람이 손으로 넣은 매핑·영구 제외를
#     오래된 후보가 덮어쓸 수 있다.
#
# 그 작품이 이미 **다른** movieCd로 매핑돼 있어도 사람에게 넘긴다(특별판·재개봉 행사가
# 따로 등록된 경우 — kobis_movies.json은 작품당 movieCd 하나다).

AUTOMAP_PAST_DAYS = 60
AUTOMAP_REG_YEAR_WINDOW = (-3, 1)      # 등록연도 - 개봉연도
AUTOMAP_DEFAULT_HORIZON_DAYS = 60      # upcoming.DEFAULT_HORIZON_DAYS와 같은 값(순환 import 회피)
_TITLE_NONWORD_RE = re.compile(r"[\W_]+")


def title_key(s: str) -> str:
    """제목 비교용 — NFKC, 대소문자 무시, 공백·따옴표·콜론·가운뎃점 등 문장부호를 모두 지운다."""
    return _TITLE_NONWORD_RE.sub("", unicodedata.normalize("NFKC", s or "").casefold())


def _titles_agree(kobis_nm: str, work_title: str) -> bool:
    a = title_key(clean_title(kobis_nm or "")[0])
    b = title_key(work_title or "")
    if not a or not b:
        return False
    if a == b:
        return True
    short, long_ = sorted((a, b), key=len)
    return len(short) >= 2 and short in long_


def automap_problem(cand: dict, work: dict, today, horizon_days: int,
                    owner_of_cd: dict, ignore: set) -> str | None:
    """tmdbId가 같은 후보·작품 한 쌍을 자동 매핑해도 되나. 되면 None, 아니면 사유 (순수 함수)."""
    movie_cd = str(cand.get("movieCd") or "")
    wid = work.get("id")
    if not _titles_agree(cand.get("kobisNm") or "", work.get("title") or ""):
        return (f"KOBIS 제목 {cand.get('kobisNm')!r}과 작품 제목 {work.get('title')!r}이 다름 "
                f"— tmdbId만 같음(동명이작 오인식일 수 있음)")
    release = parse_curated_date(work.get("date"))
    if release is None:
        return f"{wid}의 개봉일(date)이 없음 — 지금 개봉하는 작품인지 모름"
    lo = today - timedelta(days=AUTOMAP_PAST_DAYS)
    hi = today + timedelta(days=horizon_days)
    if not (lo <= release <= hi):
        return (f"{wid}의 개봉일 {work.get('date')}이 자동 매핑 창({lo.isoformat()}~{hi.isoformat()}) "
                f"밖 — 오래된 작품의 특별 상영이거나 오인식")
    head = movie_cd[:4]
    if not head.isdigit():
        return f"movieCd {movie_cd!r}에서 등록연도를 읽을 수 없음"
    gap = int(head) - release.year
    if not (AUTOMAP_REG_YEAR_WINDOW[0] <= gap <= AUTOMAP_REG_YEAR_WINDOW[1]):
        return (f"movieCd 등록연도 {head}와 작품 개봉연도 {release.year}의 차이 {gap:+d}가 "
                f"{AUTOMAP_REG_YEAR_WINDOW[0]}~+{AUTOMAP_REG_YEAR_WINDOW[1]} 밖")
    if movie_cd in ignore:
        return f"movieCd {movie_cd}가 kobis_movies.json ignore(영구 제외)에 있음"
    owner = owner_of_cd.get(movie_cd)
    if owner and owner != wid:
        return f"movieCd {movie_cd}가 이미 다른 작품 {owner}에 매핑됨"
    return None


def known_work_mappings(resolved: list, works: list, movies_map: dict, today=None,
                        horizon_days: int = AUTOMAP_DEFAULT_HORIZON_DAYS) -> tuple:
    """TMDB로 확정한 후보를 가른다 (순수 함수).

    반환 (to_map, conflicts, rest, already):
      to_map    [(후보, workId)] — 위 조건을 모두 만족. 자동 매핑 대상.
      conflicts [(후보, workId, 이유)] — 사람이 골라야 하는 것.
      rest      [후보] — 피드에 없는 작품. 기존대로 모델에게 간다.
      already   [(후보, workId)] — 이미 그 작품에 그 movieCd로 매핑돼 있음(오래된 후보
                파일). 할 일이 없다 — 모델에게도 사람에게도 넘기지 않는다.
    `today`가 None이면 날짜·연도 조건을 건너뛴다(단위 시험 전용).
    """
    by_tmdb: dict = {}
    works_by_id = {}
    for w in works:
        tid = w.get("tmdbId")
        works_by_id[w.get("id")] = w
        if isinstance(tid, int) and not isinstance(tid, bool):
            by_tmdb.setdefault(tid, []).append(w["id"])
    mapped = movies_map.get("works") or {}
    owner_of_cd = {str((spec or {}).get("movieCd")): wid for wid, spec in mapped.items()
                   if isinstance(spec, dict)}
    ignore = {str(cd) for cd in (movies_map.get("ignore") or {})}

    hits, rest = [], []
    for r in resolved:
        ids = by_tmdb.get(r.get("tmdbId"))
        (hits if ids else rest).append((r, ids))
    rest = [r for r, _ in rest]

    # 같은 실행에서 두 후보가 같은 작품으로 확정되면 둘 다 사람에게 넘긴다.
    # 어느 쪽이 본편인지 순서로 정하지 않는다.
    claims: dict = {}
    for r, ids in hits:
        if len(ids) == 1:
            claims.setdefault(ids[0], []).append(str(r["movieCd"]))

    to_map, conflicts, already = [], [], []
    for r, ids in hits:
        movie_cd = str(r["movieCd"])
        if len(ids) > 1:
            conflicts.append((r, ids[0], f"tmdbId {r['tmdbId']} 작품이 피드에 {len(ids)}개 "
                                         f"({', '.join(ids)}) — 어느 쪽에 매핑할지 모름"))
            continue
        wid = ids[0]
        existing = mapped.get(wid)
        if existing and str(existing.get("movieCd")) == movie_cd:
            already.append((r, wid))
            continue
        if existing:
            conflicts.append((r, wid, f"{wid}(tmdbId {r['tmdbId']})는 이미 movieCd "
                                      f"{existing.get('movieCd')}({existing.get('kobisNm')})로 "
                                      f"매핑됨 — 두 번째 movieCd {movie_cd}로 덮어쓰지 않는다"))
            continue
        if len(claims.get(wid, [])) > 1:
            conflicts.append((r, wid, f"같은 작품({wid})으로 확정된 후보가 여럿 "
                                      f"({', '.join(claims[wid])}) — 어느 쪽이 본편인지 모름"))
            continue
        if today is not None:
            why = automap_problem(r, works_by_id[wid], today, horizon_days, owner_of_cd, ignore)
            if why:
                conflicts.append((r, wid, f"자동 매핑 조건 불충족: {why}"))
                continue
        to_map.append((r, wid))
    return to_map, conflicts, rest, already


def undo_todays_retirement(work: dict, state: dict, today, log=print) -> bool:
    """오늘 실행이 막 은퇴시킨 작품이면 되돌린다. 되돌렸으면 True.

    자동 매핑이 생기기 전에는 KOBIS 편성이 그 작품으로 잡히지 않으니, 개봉 후 빈 실행이
    쌓이다가 **편성이 처음 KOBIS에 뜬 바로 그날** 세 번째 빈 실행으로 은퇴할 수 있다.
    그 편성은 후보로만 들어가고, 뒤이은 자동 매핑이 성공해도 다음 날 관측은 카운터만
    0으로 돌릴 뿐 premiumEnd는 남는다(codex 검토에서 재현). 그래서 매핑할 때, 그 작품의
    premiumEnd가 **오늘** screening.py가 쓴 은퇴(screening_changes.json의 retirement,
    같은 값)이면 지우고 스트릭을 0으로 돌린다. 은퇴 이슈 항목도 뺀다.

    오늘 은퇴가 아니면 손대지 않는다 — 은퇴 규칙(3일 연속 빈 실행)은 2026-11-18 오너
    결정으로 그대로 둔다. curated.json 저장은 호출한 쪽 몫이다.
    """
    wid = work.get("id")
    end = work.get("premiumEnd")
    if not end or not CHANGES.exists():
        return False
    try:
        doc = json.loads(CHANGES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(doc, dict) or not str(doc.get("generatedAt") or "").startswith(today.isoformat()):
        return False
    changes = doc.get("changes") if isinstance(doc.get("changes"), list) else []
    hit = [c for c in changes
           if isinstance(c, dict) and c.get("kind") == "retirement"
           and c.get("workId") == wid and c.get("value") == end]
    if not hit:
        return False
    work["premiumEnd"] = None
    state.setdefault("noPremiumStreak", {})[wid] = 0
    state.setdefault("noPremiumSince", {}).pop(wid, None)
    doc["changes"] = [c for c in changes if c not in hit]
    if doc["changes"]:
        write_json(CHANGES, doc)
    else:
        CHANGES.unlink()
    log(f"오늘 은퇴 되돌림: {wid}.premiumEnd {end} → null (자동 매핑으로 KOBIS 편성이 이 작품으로 잡힘)")
    return True


def automap_known_works(resolved: list, works: list, state: dict, today,
                        offerable_cds: set = None, log=print,
                        horizon_days: int = AUTOMAP_DEFAULT_HORIZON_DAYS) -> tuple:
    """`known_work_mappings`의 판정을 적용한다. precheck.py·daily_curation.py 공용.

    - to_map → kobis_movies.json에 매핑 + 처리 기록 "mapped". 다음 실행부터
      이 모듈이 그 작품의 상영관을 잡고, 처리 기록은 main()이 지운다. 그 작품이
      오늘 막 은퇴했으면 되돌린다(undo_todays_retirement — `works`의 작품 dict를 고친다).
    - already → 처리 기록 "mapped"만(오래된 후보 파일). 매핑 파일은 그대로 둔다.
    - conflicts → 처리 기록 "needsHuman" + "후보 확인 필요" 이슈 항목.
      `offerable_cds`가 주어지면 그 안의 후보만 — 이미 처리 기록 창 안에 있는
      후보로 같은 이슈를 매일 다시 만들지 않는다.

    반환 (매핑한 movieCd 집합, 사람에게 넘긴 movieCd 집합, 나머지 후보, 이슈 항목,
    은퇴를 되돌린 workId 집합). 은퇴를 되돌렸으면 호출한 쪽이 curated.json을 저장해야
    한다. 상태 파일 저장도 호출한 쪽 몫이다.
    """
    movies_map = json.loads(MOVIES_MAP.read_text(encoding="utf-8"))
    to_map, conflicts, rest, already = known_work_mappings(
        resolved, works, movies_map, today, horizon_days)
    works_by_id = {w.get("id"): w for w in works}
    mapped_cds, human_cds, issues, reverted = set(), set(), [], set()
    for r, wid in to_map:
        movie_cd = str(r["movieCd"])
        note = f"{today.isoformat()} 자동 매핑 — 후보의 TMDB 확정값 tmdbId {r['tmdbId']}가 이 작품과 같음"
        add_movie_mapping(wid, movie_cd, r.get("kobisNm") or "", note)
        mark_candidate_handled(state, movie_cd, "mapped",
                               f"{wid}에 자동 매핑 (tmdbId {r['tmdbId']})", today)
        mapped_cds.add(movie_cd)
        log(f"자동 매핑: {movie_cd} {r.get('kobisNm')} → {wid} (tmdbId {r['tmdbId']})")
        if undo_todays_retirement(works_by_id[wid], state, today, log):
            reverted.add(wid)
    for r, wid in already:
        movie_cd = str(r["movieCd"])
        mark_candidate_handled(state, movie_cd, "mapped", f"이미 {wid}에 매핑돼 있음", today)
        mapped_cds.add(movie_cd)
    for r, wid, why in conflicts:
        movie_cd = str(r["movieCd"])
        human_cds.add(movie_cd)
        if offerable_cds is not None and movie_cd not in offerable_cds:
            continue
        mark_candidate_handled(state, movie_cd, "needsHuman", why, today)
        issues.append({
            "kind": "needsHuman", "movieCd": movie_cd, "kobisNm": r.get("kobisNm"),
            "reason": why,
            "candidates": [{"tmdbId": r.get("tmdbId"), "title": r.get("koTitle"),
                            "workId": wid}],
        })
        log(f"::warning::자동 매핑 보류 {movie_cd} {r.get('kobisNm')} — {why}")
    return mapped_cds, human_cds, rest, issues, reverted


# ---------------------------------------------------------------- 입력 로딩

def load_inputs():
    halls_map = json.loads(HALLS_MAP.read_text(encoding="utf-8"))
    movies_map = json.loads(MOVIES_MAP.read_text(encoding="utf-8"))
    curated = json.loads(CURATED.read_text(encoding="utf-8"))
    return halls_map, movies_map, curated, load_state_file()


def build_hall_index(halls_map: dict, curated: dict, warn) -> dict:
    """{hallId: {theaCd, pattern, fmts}} — curated.json에 없는 id면 발행 중단."""
    curated_halls = {h["id"]: h for h in curated["halls"]}
    index = {}
    for hall_id, spec in halls_map["halls"].items():
        if hall_id not in curated_halls:
            raise Abort(2, f"kobis_halls.json의 hall id {hall_id!r}가 curated.json에 없음 "
                           f"— 발행 중단 (계약 '파일 3')")
        index[hall_id] = {
            "theaCd": spec["theaCd"],
            "pattern": re.compile(spec["scrn"]),
            "fmts": set(curated_halls[hall_id].get("fmt") or []),
        }
    for entry in halls_map.get("review", []):
        hall_id = entry.get("hallId")
        if hall_id and hall_id not in curated_halls:
            # review에 남은 항목은 발행되지 않으므로 중단 사유는 아니다.
            warn(f"review 항목 {hall_id!r}가 curated.json에 없는 id — 매핑표 확인 필요")
    return index


def resurvey_thea_cds(halls_map: dict) -> set:
    return {e["theaCd"] for e in halls_map.get("review", [])
            if e.get("theaCd") and RESURVEY_RE.match(e.get("reason", ""))}


def build_movie_index(movies_map: dict, curated: dict) -> dict:
    """{movieCd: workId}. curated.json에 없는 work id면 발행 중단."""
    curated_ids = {w["id"] for w in curated["works"]}
    index = {}
    for work_id, spec in movies_map["works"].items():
        if work_id not in curated_ids:
            raise Abort(2, f"kobis_movies.json의 work id {work_id!r}가 curated.json에 없음 "
                           f"— 발행 중단 (계약 '파일 3')")
        index[str(spec["movieCd"])] = work_id
    return index


def build_ignore_set(movies_map: dict) -> set:
    """영구 제외 movieCd. 후보로도, needsHuman으로도 다시 올라오지 않는다.

    이슈를 받은 사람이 "이건 이 앱 대상이 아니다"라고 판단한 것을 적어 두는
    자리다. 키워드로 거를 수 없는 개별 편성이 여기 온다 — 옥토넛 같은 아동
    TV 스페셜은 제목에 규칙성이 없어 정규식으로 잡을 수 없고, 그렇다고 매주
    같은 이슈가 다시 열리게 둘 수도 없다.
    """
    return {str(cd) for cd in (movies_map.get("ignore") or {})}


# ---------------------------------------------------------------- 집계

def count_shows(show_tm: str) -> int:
    return len([s for s in (show_tm or "").split(",") if s.strip()])


def aggregate(raw: dict, dates: list, hall_index: dict, movie_index: dict, warn,
              ignore: set = frozenset()):
    """3일치 응답 → (works, premium_rows_today, candidates, works_with_premium).

    works: {workId: {hallId: {formats:set, lastSeen:str, showsToday:int}}}
    candidates: {movieCd: {kobisNm, formats:set, theaCds:set, dates:set}}
    """
    today = dates[0]
    works: dict = {}
    candidates: dict = {}
    premium_rows_today = 0
    unmapped_drift: set = set()
    raw_only_match: set = set()

    # 관 속성 포맷 관의 theaCd → 후보 발견에 쓴다(관 속성 관의 `(디지털)`도 후보).
    for hall_id, hall in hall_index.items():
        per_thea = raw.get(hall["theaCd"])
        if not per_thea:
            continue
        for show_dt in dates:
            for row in per_thea.get(show_dt, []):
                scrn = row.get("scrnNm") or ""
                if hall["pattern"].fullmatch(scrn.strip()):
                    pass
                elif hall["pattern"].fullmatch(scrn):
                    raw_only_match.add(hall_id)
                else:
                    continue

                title, suffix = clean_title(row.get("movieNm"))
                code = format_for_row(suffix, hall["fmts"])
                if code is None:
                    continue

                movie_cd = str(row.get("movieCd") or "").strip()
                if show_dt == today:
                    premium_rows_today += 1
                if code not in hall["fmts"]:
                    # 매핑 표류 신호 — 세기는 하지만 로그에 남긴다.
                    unmapped_drift.add(f"{hall_id}({code}, fmt={sorted(hall['fmts'])})")

                work_id = movie_index.get(movie_cd)
                if work_id is None:
                    if movie_cd in ignore:
                        continue
                    cand = candidates.setdefault(movie_cd, {
                        "kobisNm": title, "formats": set(), "theaCds": set(),
                        "dates": set(), "premium": False,
                        "premiumFormats": set(),
                    })
                    cand["formats"].add(code)
                    cand["theaCds"].add(hall["theaCd"])
                    cand["dates"].add(show_dt)
                    # 관 속성 관(SUPERPLEX·Dolby Atmos)의 `(디지털)` 상영만으로는
                    # 후보가 되지 않는다. 그 관들은 아무 영화나 튼다 — 수퍼플렉스
                    # 한 관에 걸렸다고 특수관 포맷 영화인 것이 아니다. 그걸 후보로
                    # 올리면 배지에 넣을 포맷이 하나도 없는 작품이 앱에 들어온다.
                    if suffix in PREMIUM_SUFFIXES:
                        cand["premium"] = True
                        cand["premiumFormats"].add(premium_code(suffix, hall["fmts"]))
                    continue

                slot = works.setdefault(work_id, {}).setdefault(hall_id, {
                    "formats": set(), "lastSeen": "", "showsToday": 0,
                    "premiumFormats": set(),
                })
                slot["formats"].add(code)
                if suffix in PREMIUM_SUFFIXES:
                    # screening.json에는 싣지 않는다(build_screening이 안 읽는다).
                    # 기존 작품의 배지 증가를 검증하는 근거로 상태 파일에만 남긴다.
                    slot["premiumFormats"].add(premium_code(suffix, hall["fmts"]))
                slot["lastSeen"] = max(slot["lastSeen"], show_dt)
                if show_dt == today:
                    slot["showsToday"] += count_shows(row.get("showTm"))

    for msg in sorted(unmapped_drift):
        warn(f"매핑 표류 의심 — {msg}에 없는 포맷 상영이 걸렸다 (세기는 했음)")
    for hall_id in sorted(raw_only_match):
        warn(f"{hall_id}: scrnNm 원문으로만 패턴이 맞았다 — kobis_halls.json의 "
             f"scrn에 들어간 공백을 정리할 것")

    # 관 속성 관에서만 보인 것은 후보에서 뺀다. screening.json 쪽(이미 큐레이션된
    # 작품의 halls)은 그대로 둔다 — 거기서는 "이 관에서 볼 수 있다"가 맞는 말이다.
    dropped = {cd: c for cd, c in candidates.items() if not c["premium"]}
    for movie_cd, c in sorted(dropped.items(), key=lambda x: -len(x[1]["theaCds"])):
        print(f"  후보 제외 {movie_cd} {c['kobisNm']} — 관 속성 관"
              f"({','.join(sorted(c['formats']))})에서만 보임, 극장 {len(c['theaCds'])}곳")
    candidates = {cd: c for cd, c in candidates.items() if c["premium"]}
    return works, premium_rows_today, candidates


# ---------------------------------------------------------------- 출력 만들기

def iso(show_dt: str) -> str:
    return f"{show_dt[0:4]}-{show_dt[4:6]}-{show_dt[6:8]}"


def dotted(show_dt_iso: str) -> str:
    """'2026-09-21' → '2026.09.21' (curated.json의 날짜 형식)."""
    return show_dt_iso.replace("-", ".")


def unreleased_work_ids(works: dict, curated: dict, today) -> dict:
    """{workId: 'yyyy.mm.dd'} — KOBIS에 편성이 잡혔지만 개봉일이 오늘보다 뒤인 작품.

    개봉일이 없거나 해석 못 하면 뺀다(= 현행대로 싣는다). 개봉 당일은 싣는다.
    """
    dates = {w.get("id"): w.get("date") for w in curated.get("works") or []}
    out = {}
    for work_id in works:
        release = parse_curated_date(dates.get(work_id))
        if release and release > today:
            out[work_id] = dates[work_id]
    return out


def build_screening(works: dict, now: datetime, unreleased=()) -> dict:
    out_works = {}
    for work_id in sorted(works):
        # 개봉 전 사전 상영 한 곳 때문에 앱 순위가 그 관으로만 좁혀졌다(듄: 파트 3,
        # 2026-12-11 CGV 용산 IMAX). 계약: 미개봉작은 포맷 기준 순위. 발행 파일에서만 뺀다.
        if work_id in unreleased:
            continue
        halls = {}
        for hall_id in sorted(works[work_id]):
            slot = works[work_id][hall_id]
            halls[hall_id] = {
                "formats": sorted(slot["formats"]),
                "lastSeen": iso(slot["lastSeen"]),
                "showsToday": slot["showsToday"],
            }
        if halls:            # 상영 없는 작품은 키 자체가 없다
            out_works[work_id] = {"halls": halls}
    return {
        "schemaVersion": 1,
        "checkedAt": now.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
        "horizonDays": HORIZON_DAYS,
        "works": out_works,
    }


def build_candidates(candidates: dict, state: dict, today_iso: str) -> list:
    """후보 목록. firstSeenDate는 상태 파일에 남겨 실행마다 흔들리지 않게 한다."""
    first_seen = state.setdefault("candidateFirstSeen", {})
    out = []
    for movie_cd, c in candidates.items():
        earliest = iso(min(c["dates"]))
        if movie_cd not in first_seen:
            first_seen[movie_cd] = min(earliest, today_iso)
        out.append({
            "movieCd": movie_cd,
            "kobisNm": c["kobisNm"],
            "formats": sorted(c["formats"]),
            # 배지 근거. 작품 추가 시 badges는 이것과 **정확히** 같아야 한다.
            "premiumFormats": sorted(c.get("premiumFormats") or ()),
            "theaterCount": len(c["theaCds"]),
            "firstSeenDate": first_seen[movie_cd],
        })
    # 잡힌 적 없는 movieCd 기억은 정리한다 — 후보에서 빠졌으면 잊는다.
    for movie_cd in list(first_seen):
        if movie_cd not in candidates:
            del first_seen[movie_cd]
    out.sort(key=lambda c: (-c["theaterCount"], c["movieCd"]))
    return out


def observed_premium_by_work(works: dict) -> dict:
    """{workId: [프리미엄 접미사로 본 배지 코드]} — 3일 창 기준, 관 속성 제외.

    daily_curation.py가 기존 작품의 배지 증가를 이것으로 검증한다. 여기 없는
    코드는 추가할 수 없다 — 뉴스나 추측이 아니라 KOBIS 편성만이 배지 근거다.
    """
    out = {}
    for work_id, halls in works.items():
        seen = set()
        for slot in halls.values():
            seen |= set(slot.get("premiumFormats") or ())
        if seen:
            out[work_id] = sorted(seen)
    return out


def has_premium_badges(work: dict) -> bool:
    badges = work.get("badges") or []
    return any(b != "STD" for b in badges)


def parse_curated_date(s):
    try:
        return datetime.strptime(s, "%Y.%m.%d").date()
    except (TypeError, ValueError):
        return None


def update_state_and_retire(works: dict, curated: dict, state: dict,
                            premium_rows_today: int, today, warn):
    """lastPremiumSeen · noPremiumStreak · noPremiumSince 갱신 + 은퇴 판정.

    changes 목록을 반환한다. 같은 날(Asia/Seoul) 두 번째 실행부터는 카운터를
    건드리지 않는다. 은퇴 규칙은 "연속된 **날**"을 세는데, 수동 재실행이 하루에
    한 번 더 세면 임계값이 하루 일찍 찬다 — 2026-09-22에 실제로 noPremiumStreak이
    2→3으로 올라 손으로 되돌렸다.

    `noPremiumSince[workId]`는 현재 스트릭이 시작된(0→1로 오른) 날이다. 프리미엄
    상영이 다시 보이면(스트릭이 0으로 리셋되면) 지운다. `lastPremiumSeen`이 있는
    작품은 그대로 그 날짜를 은퇴일로 쓰고, 없는 작품(2026-09-19 파이프라인 시작
    이후 한 번도 프리미엄 상영이 관측되지 않은 moana·minions 같은 경우)은
    `noPremiumSince`의 **전날**을 은퇴일로 쓴다 — `noPremiumSince` 자체는 "비어
    있는 것을 처음 본 날"이라 실제로 비기 시작한 날보다 하루 늦다. 그마저도 없는
    레거시 상태(스트릭은 있는데 noPremiumSince가 없던 시절 데이터)는
    `PIPELINE_START_DATE`로 떨어진다.

    **개봉일이 오늘보다 뒤인 작품은 카운터를 쌓지 않는다**(배지 없는 작품처럼 지운다).
    2026-12-07까지는 은퇴만 건너뛰고 스트릭과 noPremiumSince는 개봉 전에도 쌓았다.
    KOBIS 창은 개봉 이틀 전부터만 보이므로 개봉 전 작품은 거의 매일 "빈 실행"이고,
    그러면 개봉일에 스트릭이 이미 임계값을 넘어 있어 개봉 직후 하루만 관측이
    비어도(매핑 지연 등) 곧장 은퇴했다. 그때 premiumEnd는 개봉 전 noPremiumSince의
    전날 — **개봉일보다 이른 날짜**가 됐다(fall2deadpoint: 개봉 11.11, premiumEnd
    11.08). 개봉 예정작을 미리 피드에 넣기 시작하면서(upcoming.py) 이 경로가 흔해져
    고쳤다. 개봉일이 없는 작품은 예전 그대로 센다. 같은 이유로 은퇴일은 개봉일보다
    이르지 않게 올린다(아래 주석). fall2deadpoint의 11.08은 손으로 11.22(봇 규칙상
    은퇴일 = lastPremiumSeen)로 고쳤다. 같은 날 재실행 분기도 미개봉작 카운터는 지운다.
    자동 매핑이 오늘 막 은퇴시킨 작품을 되돌리는 것은 undo_todays_retirement.
    """
    last_seen = state.setdefault("lastPremiumSeen", {})
    streak = state.setdefault("noPremiumStreak", {})
    since = state.setdefault("noPremiumSince", {})
    changes = []
    today_iso = today.isoformat()
    if state.get("lastRunDate") == today_iso:
        print(f"같은 날 재실행 — 은퇴 카운터 유지 (lastRunDate {today_iso})")
        # 미개봉작 카운터는 여기서도 지운다. 이 수정 전 코드가 오늘 먼저 돌아 미개봉작에
        # 스트릭을 남긴 뒤 같은 날 새 코드로 재실행하면, 아래 초기화 분기에 닿기 전에
        # 돌아가 그 스트릭이 남고 다음 날 첫 빈 실행에서 바로 은퇴한다(codex 검토).
        # "미개봉작은 세지 않는다"를 다시 적용할 뿐이라 하루 두 번 세는 문제와는 무관하다.
        for work in curated["works"]:
            release = parse_curated_date(work.get("date"))
            if release and release > today:
                streak.pop(work["id"], None)
                since.pop(work["id"], None)
        state["prevPremiumRowCount"] = premium_rows_today
        return changes

    premium_now = {}
    for work_id, halls in works.items():
        best = max((s["lastSeen"] for s in halls.values()), default="")
        if best:
            premium_now[work_id] = iso(best)

    for work_id, seen in premium_now.items():
        # 창 안에서 본 것이 상태에 남은 값보다 이를 수는 없다.
        last_seen[work_id] = max(last_seen.get(work_id, ""), seen)

    for work in curated["works"]:
        work_id = work["id"]
        release = parse_curated_date(work.get("date"))
        # 배지 없는 작품과 미개봉작은 셀 것이 없다. 미개봉작의 빈 실행은 "프리미엄
        # 상영이 끝났다"가 아니라 "아직 KOBIS 창에 안 들어왔다"는 뜻이다(docstring).
        if not has_premium_badges(work) or (release and release > today):
            streak.pop(work_id, None)
            since.pop(work_id, None)
            continue
        if work_id in premium_now:
            streak[work_id] = 0
            since.pop(work_id, None)
            continue
        prev_streak = int(streak.get(work_id, 0))
        streak[work_id] = prev_streak + 1
        if prev_streak == 0:
            since[work_id] = today_iso

        if streak[work_id] < RETIRE_AFTER_EMPTY_RUNS or work.get("premiumEnd"):
            continue

        end = last_seen.get(work_id)
        if end:
            end_date = parse_iso(end)
        else:
            since_iso = since.get(work_id)
            since_date = parse_iso(since_iso) if since_iso else None
            end_date = (since_date - timedelta(days=1)) if since_date else \
                parse_iso(PIPELINE_START_DATE)
        # 개봉일 전으로는 끝나지 않는다. 위 수정 뒤에도 개봉 후 한 번도 관측되지 않은
        # 채(매핑이 끝내 안 생긴 경우) 은퇴하면 since 전날 = 개봉 전날이 되고, 개봉 전
        # 시사 상영만 잡힌 작품은 lastPremiumSeen이 개봉 전이다. 둘 다 "개봉 전에
        # 끝났다"는 말이 되므로 개봉일로 올린다. 개봉일이 없는 작품은 그대로.
        if release and end_date < release:
            end_date = release
        work["premiumEnd"] = dotted(end_date.isoformat())
        changes.append({
            "kind": "retirement",
            "workId": work_id,
            "field": "premiumEnd",
            "value": work["premiumEnd"],
            "reason": f"3일 창에 프리미엄 상영이 없는 실행이 {streak[work_id]}회 연속"
                      f"(계약 '봇 동작' 3, RETIRE_AFTER_EMPTY_RUNS). 배지는 그대로 둔다.",
        })

    state["prevPremiumRowCount"] = premium_rows_today
    state["lastRunDate"] = today_iso
    return changes


# ---------------------------------------------------------------- 쓰기

def write_json(path: Path, payload, sort_keys: bool = False) -> None:
    """JSON 파일을 안전하게 바꿔 쓴다. 이 저장소의 모든 상태·발행 JSON이 이걸 쓴다.

    직렬화와 UTF-8 인코딩을 **먼저 바이트로 끝낸 뒤** 같은 폴더의 임시 파일에 쓰고
    os.replace로 바꿔 넣는다. 첫 판의 `write_text`는 파일을 먼저 비운 뒤 인코딩했기
    때문에, TMDB 제목에 섞인 고립 서로게이트(JSON 파서는 받아 준다) 하나로 인코딩이
    실패하면 빈 상태 파일이 남아 그대로 커밋될 수 있었다(codex 2차 검토). 인코딩할 수
    없는 글자는 "?"로 바꿔 쓴다(errors="replace") — 항목을 통째로 잃는 것보다 낫다.
    """
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=sort_keys) + "\n"
    data = text.encode("utf-8", errors="replace")
    tmp = path.with_name(f".{path.name}.tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="KOBIS 상영스케줄 → screening.json")
    ap.add_argument("--offline", metavar="PATH",
                    help="findSchedule 응답 픽스처로 네트워크 대신 동작 (테스트용)")
    ap.add_argument("--dry-run", action="store_true",
                    help="계산해서 출력만 하고 아무 파일도 쓰지 않음")
    ap.add_argument("--budget-seconds", type=float, default=DEFAULT_BUDGET_SECONDS,
                    metavar="N",
                    help=f"수집 전체 벽시계 예산 (기본 {DEFAULT_BUDGET_SECONDS:.0f}초). "
                         "넘으면 남은 요청을 실패로 처리하고 절반 규칙에 맡긴다")
    args = ap.parse_args(argv)

    warnings: list = []

    def warn(msg: str) -> None:
        warnings.append(msg)
        print(f"::warning::{msg}")

    now = datetime.now(KST)
    if ABORT.exists() and not args.dry_run:
        ABORT.unlink()

    try:
        halls_map, movies_map, curated, state = load_inputs()
        hall_index = build_hall_index(halls_map, curated, warn)
        movie_index = build_movie_index(movies_map, curated)
        ignore = build_ignore_set(movies_map)

        thea_cds = sorted({h["theaCd"] for h in hall_index.values()}
                          | resurvey_thea_cds(halls_map))

        if args.offline:
            raw, dates = load_offline(Path(args.offline))
            print(f"오프라인 픽스처: {args.offline} — 창 {iso(dates[0])}~{iso(dates[-1])} "
                  f"(오늘 = {iso(dates[0])}), 극장 {len(raw)}곳")
            missing = [cd for cd in thea_cds if cd not in raw]
            if missing:
                warn(f"픽스처에 없는 극장 {len(missing)}곳: {', '.join(missing[:8])}"
                     + (" 외" if len(missing) > 8 else ""))
            fetched, failed = len(thea_cds) - len(missing), len(missing)
        else:
            base = now.date()
            dates = [(base + timedelta(days=i)).strftime("%Y%m%d")
                     for i in range(HORIZON_DAYS)]
            print(f"KOBIS 수집: 극장 {len(thea_cds)}곳 × 날짜 {len(dates)}일 "
                  f"({iso(dates[0])}~{iso(dates[-1])}) · 시간 예산 "
                  f"{args.budget_seconds:.0f}초", flush=True)
            raw = collect_live(thea_cds, dates, warn, args.budget_seconds)
            fetched = sum(1 for cd in thea_cds if raw.get(cd))
            failed = len(thea_cds) - fetched

        today_iso = iso(dates[0])
        works, premium_rows_today, candidates = aggregate(
            raw, dates, hall_index, movie_index, warn, ignore)

        # 프리미엄 행 급감 = 전송사업자 장애 의심. 발행하지 않는다.
        prev = state.get("prevPremiumRowCount")
        if isinstance(prev, int) and prev > 0 and \
                premium_rows_today < prev * PREMIUM_DROP_ABORT_RATIO:
            raise Abort(3, f"오늘 프리미엄 행 {premium_rows_today}건이 지난 실행"
                           f"({prev}건)의 50% 미만 — 전송 장애 의심, 발행 중단")

        unreleased = unreleased_work_ids(works, curated, now.date())
        if unreleased:
            print("개봉 전이라 screening.json에서 뺌: "
                  + ", ".join(f"{k}({v})" for k, v in sorted(unreleased.items())))
        screening = build_screening(works, now, unreleased)
        cand_list = build_candidates(candidates, state, today_iso)
        changes = update_state_and_retire(
            works, curated, state, premium_rows_today, now.date(), warn)
        state["observedPremiumFormats"] = observed_premium_by_work(works)

        # kobis_movies.json에 들어간(= 작품이 된) movieCd의 처리 기록은 지운다.
        handled = state.get("handledCandidates") or {}
        for movie_cd in list(handled):
            if movie_cd in movie_index or movie_cd in ignore:
                del handled[movie_cd]

    except Abort as e:
        print(f"::error::{e.reason}")
        if not args.dry_run:
            ABORT.write_text(e.reason + "\n", encoding="utf-8")
        return e.code

    # ------------------------------------------------------------ 요약
    hall_count = sum(len(w["halls"]) for w in screening["works"].values())
    print()
    print(f"극장 {fetched}곳 수집 / {failed}곳 실패 · 프리미엄 행(오늘) "
          f"{premium_rows_today}건 · 상영 중 작품 {len(screening['works'])}편"
          f"(관 {hall_count}개) · 후보 {len(cand_list)}편 · 은퇴 {len(changes)}건")
    for work_id, w in screening["works"].items():
        fmts = sorted({f for h in w["halls"].values() for f in h["formats"]})
        shows = sum(h["showsToday"] for h in w["halls"].values())
        backed = ",".join(state.get("observedPremiumFormats", {}).get(work_id, [])) or "-"
        print(f"  {work_id:14s} 관 {len(w['halls']):3d}개  {','.join(fmts):32s} "
              f"오늘 {shows}회차  배지 근거 {backed}")
    for c in cand_list[:12]:
        print(f"  후보 {c['movieCd']} {c['kobisNm']} "
              f"{','.join(c['formats'])} (배지 근거 {','.join(c['premiumFormats']) or '없음'}) "
              f"극장 {c['theaterCount']}곳")
    for ch in changes:
        print(f"  은퇴 {ch['workId']}.premiumEnd = {ch['value']}")
    if warnings:
        print(f"경고 {len(warnings)}건")

    if args.dry_run:
        print("\n--dry-run — 아무 파일도 쓰지 않음")
        return 0

    write_json(SCREENING, screening)
    save_state_file(state)
    write_json(CANDIDATES, cand_list)
    if changes:
        write_json(CHANGES, {"generatedAt": screening["checkedAt"], "changes": changes})
        write_json(CURATED, curated)
    elif CHANGES.exists():
        CHANGES.unlink()
    return 0


if __name__ == "__main__":
    sys.exit(main())
