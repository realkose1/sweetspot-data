#!/usr/bin/env python3
"""개봉 예정작 발견(TMDB) + 한국 특수관 공지 근거의 기계적 검증 (2026-12-07~).

## 왜

앱의 "개봉 카운트다운" 구역은 `date`가 미래인 작품을 D-day 카드로 그릴 줄 안다.
그런데 봇은 작품을 KOBIS 상영표에서 특수관 상영이 관측됐을 때만 추가했고, KOBIS
상영표는 오늘~+2일만 보인다. 그래서 개봉 예정작은 개봉 이틀 전에야 들어왔고
카운트다운은 늘 비어 있었다. 이 앱의 핵심 쓰임은 예매가 열리기 전에 어디서 볼지
고르는 것이다 — 오너 말로 "개봉 예정 영화가 오히려 더 중요하다".

## 2026-09-24 사고와의 관계

"배지는 KOBIS 관측으로만 는다"는 규칙은 그날 봇이 근거 없는 배지 다섯 개와 "IMAX·
4DX 동시 개봉" 훅을 지어내 1.0 앱 레이아웃을 깨뜨린 데서 나왔다. 이 모듈은 그 규칙을
**개봉 전 작품에 한해서만** 푼다. 대신 모델의 말을 믿지 않는다:

- 모델은 포맷마다 {format, source(URL), quote(페이지 원문 그대로)}를 낸다.
- 파이썬이 그 URL을 직접 받아 quote가 본문에 그대로 있는지 본다.
- 작품 제목, 그 포맷 이름, 상영·개봉을 말하는 말이 **quote 안에** 함께 있어야 한다.
- 부정 표현·해외 지역·IMAX43 화면비는 quote를 담은 **페이지의 문장 전체**에서 본다.
  포맷 이름 바로 앞뒤에 부정 표현("IMAX 상영 없이")이 있으면 안 되고, 해외 지역
  ("북미에서는 IMAX로", "프랑스에서 IMAX 상영")을 말해도 안 된다. quote가 문장 경계를
  넘어 두 문장 이상에 걸쳐도 안 된다. quote가 한국·국내를 말하지 않으면 페이지가 한국어
  위주일 때만 친다.
- 하나라도 어긋나면 그 포맷은 버린다. 페이지를 못 받아도 버린다 — 모르면 없는 것이다.
- 남는 프리미엄 포맷이 없으면 추가하지 않는다.

처음(2026-12-07 첫 판)에는 제목은 "페이지 어딘가에", 포맷은 quote에서 따로 봤다. codex
검토가 세 가지 반례로 뚫었다. 셋 다 페이지에 제목과 포맷 이름이 있어서 통과했다:
"북미에서는 IMAX로 개봉하지만 한국에서는 일반관만 상영한다", 관련 기사 칸에 있던 다른
영화의 ScreenX 공지, "옛 용산 예매 소식과 달리 이번에는 IMAX 1.90:1로 상영한다"(IMAX43
근거로 통과). 제목·포맷·국내 상영을 한 문장으로 묶어 보는 지금 규칙은 그 결과다. 실제
공지 문장("'듄: 파트 3'는 IMAX, 돌비 시네마, 4DX … 특별관 상영을 확정했다", "'어벤져스:
둠스데이'는 국내 IMAX 상영 없이 … 4DX, SCREENX, 돌비 시네마 등 … 관객을 만난다")이
그대로 통과하고 둠스데이의 IMAX만 떨어지는 것을 단위 시험으로 확인했다.

2차 검토(codex)는 quote만 보는 검사를 다시 뚫었다: 둠스데이 문장을 "'어벤져스:
둠스데이'는 국내 IMAX 상영"까지만 잘라 내면 "없이"가 quote 밖으로 나가 IMAX가 통과했고,
두 작품의 문장을 이어 붙이거나 "프랑스에서 IMAX 상영"을 인용해도 통과했다. 그래서
부정·해외·IMAX43 검사를 quote가 든 문장 전체로 넓히고(`quote_sentences`), 문장 경계를
넘는 quote는 버리고, 해외 지역 목록을 넓혔다. IMAX43은 "1.43:1"·"1.43 대 1" 같은 화면비
표기만 친다("1.43만 회"는 아님).

개봉한 작품은 예전 그대로 KOBIS 관측만 근거다(daily_curation.validate_changes).

## 발견 (무료, 결정론적)

TMDB `/discover/movie` region=KR, with_release_type=3|2, release_date 내일~+N일,
인기순. TMDB 문서상 /movie/upcoming이 내부적으로 쓰는 것과 같은 호출(타입 2|3)이고,
`3|2`로 순서를 바꾸면 결과의 release_date가 극장(3) 날짜를 먼저 보인다. 하지만 그
값은 쓰지 않는다 — 후보마다 상세(release_dates)를 다시 받아 tmdb_resolve.kr_release()로
확정한다(precheck.kr_theatrical_date와 같은 "KR type 3 최초일"). 그래서 discover가
무엇을 돌려주든 아래 필터가 최종이다(2026-12-07 작성 시점에 실호출로 확인하지 못했다):

- KR type 3 날짜가 있어야 한다. type 2·1뿐이면 극장 개봉일이 아직 아니다.
- 그 날짜가 내일 ~ +N일 (`UPCOMING_HORIZON_DAYS`, 기본 60).
- KR 극장 기록(type 2·3) 중 오늘 이전이 없어야 한다 — 재개봉 제외.
  type 1(시사회·영화제)은 세지 않는다. 영화제 상영 뒤 극장 개봉은 재개봉이 아니다.
- 비영화 키워드(screening.nonfilm_reason) 제외.

en·date·run·genre는 여기서 확정해 프롬프트에 "이미 확인된 사실"로 넣는다
(tmdb_resolve.py 머리말의 이유와 같다 — API가 답하는 질문에 웹 검색을 쓰지 않는다).
run은 개봉 두 달 전이면 TMDB에 없는 경우가 많다. 그때는 null로 둔다 — 앱(iOS·토스)의
run은 optional이고, 손으로 넣은 duneparthree·avengersdoomsday도 run이 null이다.

## 트리거와 비용

precheck가 **처음 보는** 후보가 있을 때만 유료 단계를 켠다(`seen` 기억. tmdb_snapshot과
같은 방식 — 인기순 경계에서 드나드는 것은 다시 트리거하지 않는다). 한 번 제안해서
거절된 후보(대개 "아직 한국 포맷 공지 없음")는 REOFFER_DAYS일 뒤 다시 제안되지만
그 자체로는 유료 단계를 켜지 않는다 — 다른 이유로 Claude가 도는 날(화·목 기본 점검 등)에
같이 실린다. 매일 비용이 나가는 구조가 되지 않게 하려는 것이다.

`seen`은 precheck가 아니라 daily_curation이 쓴다 — **프롬프트에 실제로 실은 후보**와
KOBIS 후보와 겹쳐 명시적으로 뺀 후보만. 첫 판은 precheck가 발견한 후보를 모두 seen에
넣었는데, 프롬프트는 개봉순 MAX_OFFER편을 먼저 자른 뒤 KOBIS 중복을 뺐다. 그래서 앞
세 편이 중복이고 네 번째만 새 후보이면 그 후보 때문에 돈을 내고도 한 편도 검색하지
않았고, 다음 날 그 후보는 "처음 보는" 것이 아니어서 다시 켜지지도 않았다(codex 검토).
지금은 겹치는 것과 피드에 있는 것을 먼저 빼고, 아직 seen이 아닌 후보를 앞에 세운 뒤
자른다. 실리지 못한 새 후보는 seen이 아니므로 다음 날 다시 켠다.

"처음 보는" 후보는 **오늘 프롬프트에 실릴 수 있는 것**(offerable과 같은 조건 — 피드에
없고, 개봉 전이고, 재제안 쿨다운 중이 아님) 중에서만 센다. 2차 검토에서, 오래된 seen이
지워진 뒤 다시 나타난 후보가 쿨다운 중이라 프롬프트에는 실리지 않는데 precheck는 신규로
세어 4일 연속 유료 단계를 켜고 프롬프트 후보는 0편인 경로가 재현됐다.

## 파일

`upcoming_candidates.json` — 이 모듈이 임자. precheck가 발견 결과를 쓰고
daily_curation이 처리 기록을 쓴다. 둘 다 이 모듈 함수로만 읽고 쓴다.
  candidates  최근 발견 결과(date 순). 인기도 숫자는 넣지 않는다 — 매일 흔들려 커밋만 는다.
  seen        tmdbId → 프롬프트에 처음 실린 날(ISO). 트리거 기억.
  handled     tmdbId → {date, action, reason}. 재제안 쿨다운.

`announced_formats.json` — 검증을 통과해 **최종 피드 배지에 남은** 포맷의 공지 근거 장부.
  workId → {tmdbId, formats: {code: {source, quote, verifiedAt}}}
  배지를 붙인 근거를 나중에 사람이 되짚을 수 있게 남긴다. 발행 감사(audit_feed)는 이
  파일을 읽지 않는다 — 손으로 넣은 작품은 여기 없고, 없다고 감사가 커밋을 막으면 안 된다.

두 파일 다 깨졌거나(잘린 JSON) 모양이 틀리면 경고를 남기고 빈 값으로 시작한다.
항목 단위로도 본다: 후보는 tmdbId가 양의 정수, date가 yyyy.MM.dd, run·genre가 문자열이나
null일 때만 받는다(손상된 `run: []`이 그대로 피드로 복사되던 경로, codex 2차 검토).
seen·handled는 날짜가 yyyy-MM-dd 문자열인 항목만 남긴다. 쓰기는 screening.write_json
(바이트로 먼저 인코딩 → 임시 파일 → os.replace)으로만 한다. 상태
파일 하나 때문에 그날 발행 전체가 멈추면 안 된다 — 특히 announced_formats.json은 Claude
호출 **뒤에** 읽으므로, 거기서 죽으면 돈만 내고 아무것도 커밋하지 못한다.
"""

from __future__ import annotations

import bisect
import html
import http.client
import ipaddress
import json
import os
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

import screening
import tmdb_resolve

REPO_ROOT = Path(__file__).resolve().parent.parent
UPCOMING = REPO_ROOT / "upcoming_candidates.json"
ANNOUNCED = REPO_ROOT / "announced_formats.json"

DEFAULT_HORIZON_DAYS = 60
# discover 결과(인기순) 중 피드에 없는 것 상위 몇 편을 상세 조회해 후보로 삼나.
# 특수관 포맷은 큰 작품에 몰리고, 프롬프트에는 어차피 MAX_OFFER편만 실린다. 10편이면
# 60일 창의 화제작은 덮고, 상세 조회는 하루 ~20회(무료)로 묶인다.
TOP_N = 10
DISCOVER_PAGES = 1
DISCOVER_RELEASE_TYPE = "3|2"
# 거절(대개 "아직 공지 없음") 뒤 다시 제안하기까지. 한국 특수관 공지는 보통 개봉
# 2~4주 전에 나오므로, 60일 창에서 주 1회꼴로 다시 보면 공지를 놓치지 않는다.
REOFFER_DAYS = 7
# 한 실행에서 프롬프트에 싣는 개봉 예정 후보 수. 후보 하나에 한국 공지 검색이
# 1~2회 들어서, 이보다 많이 실으면 기존 점검(웹 검색 6회)의 예산을 잠식한다.
MAX_OFFER = 3
SEEN_RETENTION_DAYS = 120
HANDLED_RETENTION_DAYS = 90


def horizon_days() -> int:
    """`UPCOMING_HORIZON_DAYS` 환경변수(워크플로 vars). 비었거나 이상하면 기본값."""
    raw = (os.environ.get("UPCOMING_HORIZON_DAYS") or "").strip()
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_HORIZON_DAYS
    return value if 1 <= value <= 180 else DEFAULT_HORIZON_DAYS


def parse_dotted(s):
    """'yyyy.MM.dd' → date, 아니면 None."""
    try:
        return datetime.strptime(s, "%Y.%m.%d").date()
    except (TypeError, ValueError):
        return None


def curated_tmdb_ids(works: list) -> set:
    return {w["tmdbId"] for w in works
            if isinstance(w.get("tmdbId"), int) and not isinstance(w.get("tmdbId"), bool)}


# ---------------------------------------------------------------- 발견

def discover_query(today, horizon: int, page: int = 1) -> str:
    q = {
        "region": "KR",
        "language": "ko-KR",
        "with_release_type": DISCOVER_RELEASE_TYPE,
        "release_date.gte": (today + timedelta(days=1)).isoformat(),
        "release_date.lte": (today + timedelta(days=horizon)).isoformat(),
        "sort_by": "popularity.desc",
        "include_adult": "false",
        "include_video": "false",
        "page": str(page),
    }
    return "/discover/movie?" + urllib.parse.urlencode(q)


def pick_for_detail(results: list, known_ids: set, top_n: int = TOP_N) -> list:
    """discover 결과(인기순)에서 피드에 없는 것 상위 top_n편 (순수 함수)."""
    out, taken = [], set()
    for m in results:
        mid = m.get("id")
        if (not isinstance(mid, int) or isinstance(mid, bool) or mid in taken
                or mid in known_ids or m.get("adult")):
            continue
        taken.add(mid)
        out.append(m)
        if len(out) >= top_n:
            break
    return out


def classify(detail: dict, today, horizon: int) -> tuple:
    """TMDB 상세(+release_dates) → (제외 사유, None) 또는 (None, 후보 레코드).

    순수 함수. 레코드에는 `en`이 없다 — 원어가 영어가 아니면 API를 한 번 더
    불러야 해서 discover_candidates()가 채운다.
    """
    date_iso, dtype, _ = tmdb_resolve.kr_release(detail)
    if not date_iso:
        return "TMDB에 KR 개봉 정보 없음", None
    if dtype != 3:
        return f"한국 극장 개봉일(type 3) 없음 — type {dtype}만 있음", None
    today_iso = today.isoformat()
    if date_iso <= today_iso:
        return f"개봉일 {date_iso}이 오늘이거나 지남", None
    if date_iso > (today + timedelta(days=horizon)).isoformat():
        return f"개봉일 {date_iso}이 +{horizon}일 창 밖", None

    kr_dates = []
    for block in (detail.get("release_dates") or {}).get("results") or []:
        if block.get("iso_3166_1") == "KR":
            kr_dates.extend((e.get("release_date") or "")[:10]
                            for e in block.get("release_dates") or []
                            if e.get("type") in (2, 3) and e.get("release_date"))
    past = sorted(d for d in kr_dates if d <= today_iso)
    if past:
        return f"재개봉 — 한국 극장 개봉 기록 {past[0]}이 이미 있음", None

    title = detail.get("title") or ""
    original = detail.get("original_title") or ""
    keyword = screening.nonfilm_reason(title) or screening.nonfilm_reason(original)
    if keyword:
        return f"비영화 키워드 {keyword!r}", None
    if not title.strip():
        return "한국어 제목 없음", None

    runtime = detail.get("runtime") or 0
    genres = [g.get("name") for g in (detail.get("genres") or []) if g.get("name")]
    return None, {
        "tmdbId": detail["id"],
        "koTitle": title.strip(),
        "originalTitle": original.strip(),
        "date": tmdb_resolve.dotted(date_iso),
        "dateType": dtype,
        "run": f"{runtime}분" if runtime else None,
        "genre": " · ".join(genres) if genres else None,
    }


def discover_candidates(token: str, today, known_ids: set, horizon: int = None,
                        log=print, exclude=frozenset()) -> tuple:
    """(후보 목록, [(tmdbId, 제목, 제외 사유)]). discover 자체가 실패하면 TmdbError.

    `known_ids`(피드에 있는 tmdbId)와 `exclude`(오늘 KOBIS 후보로 확정된 tmdbId — 그쪽은
    관측이 근거인 경로로 간다)를 **먼저 빼고** 상위 TOP_N편을 상세 조회한다.

    후보 하나의 상세 조회가 실패하면 그 후보만 건너뛴다. 다음 날 제대로 받아지면
    그때 후보가 된다.
    """
    horizon = horizon or horizon_days()
    results = []
    for page in range(1, DISCOVER_PAGES + 1):
        data = tmdb_resolve._get(token, discover_query(today, horizon, page))
        page_results = data.get("results") if isinstance(data, dict) else None
        results.extend(m for m in (page_results or []) if isinstance(m, dict))
    cands, excluded = [], []
    for m in pick_for_detail(results, set(known_ids) | set(exclude)):
        mid = m["id"]
        try:
            detail = tmdb_resolve._get(
                token, f"/movie/{mid}?language=ko-KR&append_to_response=release_dates")
            why, rec = classify(detail, today, horizon)
            if rec:
                rec["en"] = (tmdb_resolve.english_title(token, mid, detail) or "").strip().upper()
        except (tmdb_resolve.TmdbError, KeyError, TypeError, AttributeError, ValueError) as e:
            # 응답 모양이 이상한 후보 하나 때문에 발견 전체를 버리지 않는다.
            log(f"::warning::개봉 예정 후보 {mid} 상세 조회 실패 — 이번엔 건너뜀 ({e})")
            continue
        if why:
            excluded.append((mid, m.get("title"), why))
            continue
        if not rec["en"]:
            excluded.append((mid, m.get("title"), "영어 제목 없음 — work id를 만들 수 없음"))
            continue
        cands.append(rec)
    cands.sort(key=lambda c: (c["date"], c["tmdbId"]))
    return cands, excluded


# ------------------------------------------------- upcoming_candidates.json

def _read_json_dict(p: Path, log) -> dict:
    """JSON 객체 하나를 읽는다. 없거나 깨졌거나 객체가 아니면 경고 후 {}."""
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:      # JSONDecodeError·UnicodeDecodeError 포함
        log(f"::warning::{p.name} 읽기 실패 — 빈 값으로 시작한다 ({e})")
        return {}
    if not isinstance(data, dict):
        log(f"::warning::{p.name}: JSON 객체가 아님({type(data).__name__}) — 빈 값으로 시작한다")
        return {}
    return data


DOTTED_RE = re.compile(r"^\d{4}\.\d{2}\.\d{2}$")


def _valid_candidate(c) -> bool:
    """후보 한 편의 모양. run·genre는 그대로 피드에 복사되므로 문자열이나 null만."""
    if not isinstance(c, dict):
        return False
    tid = c.get("tmdbId")
    if not isinstance(tid, int) or isinstance(tid, bool) or tid <= 0:
        return False
    for key in ("koTitle", "en"):
        if not isinstance(c.get(key), str) or not c[key].strip():
            return False
    d = c.get("date")
    if not isinstance(d, str) or not DOTTED_RE.match(d) or parse_dotted(d) is None:
        return False
    return all(c.get(key) is None or isinstance(c.get(key), str) for key in ("run", "genre"))


def _valid_iso(v) -> bool:
    return isinstance(v, str) and screening.parse_iso(v) is not None


def load_doc(path: Path = None, log=print) -> dict:
    """upcoming_candidates.json. 모양이 틀린 칸은 경고하고 비운다(머리말 "파일")."""
    p = path or UPCOMING
    data = _read_json_dict(p, log)
    for key in ("seen", "handled"):
        if key in data and not isinstance(data[key], dict):
            log(f"::warning::{p.name}: {key} 칸이 객체가 아님 — 비우고 시작한다")
            data[key] = {}
    # 날짜가 문자열이 아니면(숫자 등) 그 항목만 버린다 — 정리 단계의 문자열 비교에서
    # TypeError가 나 발견(7)이 매일 건너뛰어지던 경로(codex 2차 검토).
    if "seen" in data:
        good = {k: v for k, v in data["seen"].items() if _valid_iso(v)}
        if len(good) != len(data["seen"]):
            log(f"::warning::{p.name}: seen 중 날짜가 틀린 {len(data['seen']) - len(good)}개를 뺐다")
        data["seen"] = good
    if "handled" in data:
        good = {k: v for k, v in data["handled"].items()
                if isinstance(v, dict) and _valid_iso(v.get("date"))}
        if len(good) != len(data["handled"]):
            log(f"::warning::{p.name}: handled 중 모양이 틀린 {len(data['handled']) - len(good)}개를 뺐다")
        data["handled"] = good
    if "candidates" in data:
        raw = data["candidates"]
        if not isinstance(raw, list):
            log(f"::warning::{p.name}: candidates 칸이 목록이 아님 — 비우고 시작한다")
            raw = []
        good = [c for c in raw if _valid_candidate(c)]
        if len(good) != len(raw):
            log(f"::warning::{p.name}: candidates 중 모양이 틀린 {len(raw) - len(good)}개를 뺐다")
        data["candidates"] = good
    return data


def save_doc(doc: dict, path: Path = None) -> None:
    screening.write_json(path or UPCOMING, doc)


def mark_seen(doc: dict, tmdb_ids, today) -> None:
    """프롬프트에 실었거나 명시적으로 걸러 낸 후보를 '봤다'고 적는다(머리말 "트리거와 비용").
    이미 있는 날짜는 덮지 않는다."""
    seen = doc.setdefault("seen", {})
    for tid in tmdb_ids:
        seen.setdefault(str(tid), today.isoformat())


def merge_discovery(doc: dict, candidates: list, known_ids: set, today) -> list:
    """발견 결과를 doc에 반영하고, 오늘 프롬프트에 **실릴 수 있는**(offerable과 같은
    조건) 후보 중 **아직 실린 적 없는** 것을 돌려준다 (doc을 고친다, 네트워크 없음).
    쿨다운 중인 후보는 실리지 않으므로 세지 않는다(머리말 "트리거와 비용").

    seen은 여기서 쓰지 않는다 — daily_curation이 실제로 실은 후보만 적는다(머리말
    "트리거와 비용"). 그래서 Claude 단계가 실패하거나 자리가 모자라 못 실린 새 후보는
    다음 날에도 "처음 보는" 후보다. 오래된 seen 정리는 여기서 한다 — 현재 목록에 없는
    것만(precheck 스냅샷과 같은 이유 — 현재 목록에 있는 것을 지우면 다음 날 "처음 보는
    후보"로 다시 잡혀 매일 유료 단계가 켜진다).
    """
    seen = doc.setdefault("seen", {})
    handled = doc.setdefault("handled", {})
    known = {str(i) for i in known_ids}
    doc["candidates"] = sorted(candidates, key=lambda c: (c["date"], c["tmdbId"]))

    current = {str(c["tmdbId"]) for c in candidates}
    seen_cutoff = (today - timedelta(days=SEEN_RETENTION_DAYS)).isoformat()
    for k in [k for k, v in seen.items() if (v or "") < seen_cutoff and k not in current]:
        del seen[k]
    handled_cutoff = (today - timedelta(days=HANDLED_RETENTION_DAYS)).isoformat()
    for k in [k for k, v in handled.items()
              if k in known or ((v or {}).get("date") or "") < handled_cutoff]:
        del handled[k]
    return [c for c in offerable(doc, known_ids, today, limit=0)
            if str(c["tmdbId"]) not in seen]


def offerable(doc: dict, known_ids: set, today, limit: int = MAX_OFFER,
              exclude=frozenset()) -> list:
    """프롬프트에 실을 후보. 피드에 없고(`known_ids`), 오늘 KOBIS 후보와 겹치지 않고
    (`exclude`), 아직 개봉 전이고, 쿨다운이 지난 것.

    **거른 다음에** 자른다. 순서는 아직 실린 적 없는(seen에 없는) 후보가 먼저, 그 안에서
    개봉 순 — 처음 보는 후보 때문에 유료 단계가 켜졌으면 그 후보를 먼저 봐야 한다
    (머리말 "트리거와 비용").
    """
    handled = doc.get("handled") or {}
    seen = doc.get("seen") or {}
    out = []
    for c in doc.get("candidates") or []:
        if c.get("tmdbId") in known_ids or c.get("tmdbId") in exclude:
            continue
        d = parse_dotted(c.get("date"))
        if d is None or d <= today:
            continue
        rec = handled.get(str(c.get("tmdbId")))
        if rec:
            when = screening.parse_iso((rec or {}).get("date"))
            if when is None or (today - when).days < REOFFER_DAYS:
                continue
        out.append(c)
    out.sort(key=lambda c: (str(c["tmdbId"]) in seen, c["date"], c["tmdbId"]))
    return out[:limit] if limit else out


def mark_handled(doc: dict, tmdb_id, action: str, reason: str, today) -> None:
    doc.setdefault("handled", {})[str(tmdb_id)] = {
        "date": today.isoformat(),
        "action": action,          # "added" | "rejected"
        "reason": reason,
    }


# ---------------------------------------------------------------- 근거 검증
#
# 근거 하나 = 한 문장(quote). 그 문장 **안에서** 작품 제목·포맷 이름·상영을 말하는 말을
# 함께 찾는다. 따로따로 찾으면 서로 다른 문장의 조각으로 통과한다(머리말의 codex 반례).
# 페이지에서는 quote가 거기 그대로 있는지 보고, quote를 담은 **문장 전체**로 넓혀 부정·
# 해외·IMAX43 검사를 다시 한다(잘라 낸 quote로 "없이"를 피하는 길, 2차 검토). quote가
# 한국을 말하지 않을 때 페이지가 한국어 위주인지도 본다.

FORMAT_NAME_RE = {
    "IMAX190": re.compile(r"imax|아이맥스", re.I),
    "IMAX43": re.compile(r"imax|아이맥스", re.I),
    # DOLBY는 돌비 *시네마*만. "돌비 애트모스"는 관 속성(DOLBYVISION)이라 작품 배지
    # 근거가 아니다 — screening.premium_code가 (DOLBYCINEMA)만 DOLBY로 내는 것과 같다.
    "DOLBY": re.compile(r"dolby\s*cinema|돌비\s*시네마", re.I),
    # (4D) 접미사가 4DX·MX4D를 모두 4DX로 내는 것과 같게(screening.py "계약과 다르게").
    "4DX": re.compile(r"4dx|mx4d|(?<![0-9a-z])4d(?![0-9a-z])", re.I),
    "SCREENX": re.compile(r"screen\s*x|스크린\s*x|스크린엑스", re.I),
}
# 포맷 이름 앞 NEG_BEFORE자·뒤 NEG_AFTER자 안의 부정 표현. "국내 IMAX 상영 없이 …
# 4DX, SCREENX, 돌비 시네마 등"(어벤져스: 둠스데이 실제 기사)에서 IMAX만 떨어뜨린다.
# 한국어 부정은 대개 포맷 이름 **뒤에** 오므로 뒤를 더 넓게 본다. 넓게 잡은 말(없·않)이
# 엉뚱한 문장에 걸리면 그 포맷이 버려질 뿐이다 — 7일 뒤 다시 제안된다(안전한 쪽).
NEGATION_RE = re.compile(
    r"없|않|아닌|제외|미상영|취소|불발|무산|빠지|빠진|빠져|"
    r"\bno\b|\bnot\b|n't\b|\bwithout\b|\bexcept\b|\bexclud", re.I)
NEG_BEFORE = 6
NEG_AFTER = 12
# 해외 지역을 말하는 문장은 근거가 아니다("북미에서는 IMAX로 개봉하지만 한국에서는
# 일반관만", "프랑스에서 IMAX 상영"). "US"·"UK"는 대문자 단어로만 — 소문자 us는 영어
# 문장 어디에나 있다. 나라 이름을 넓게 잡은 대가로 "영국 배우 …가 국내 IMAX로" 같은 문장도
# 버려진다(안전한 쪽). "전 세계 최초 개봉"·"아시아 최초"는 국내 기사에 흔한 홍보 문구라
# 넣지 않았다 — 넣으면 실제 국내 공지가 떨어진다. "인도"는 뒤에 조사·띄어쓰기 같은 것이 올 때만
# 친다 — "인도한다·인도적·인도되다"(이끌다·사람 다니는 길)를 해외어로 잡지 않게.
OVERSEAS_RE = re.compile(
    r"북미|미국|해외|중국|일본|글로벌|"
    r"프랑스|영국|독일|이탈리아|스페인|러시아|유럽|대만|홍콩|마카오|태국|싱가포르|베트남|"
    r"필리핀|말레이시아|인도네시아|인도(?=$|[^가-힣]|에|의|와|과|는|은|도|산|판|시장|극장|관객|개봉|박스)|"
    r"호주|오스트레일리아|뉴질랜드|캐나다|멕시코|브라질|"
    r"north\s*america|overseas|china|japan|worldwide|"
    r"\b(?:france|britain|england|germany|italy|spain|russia|europe(?:an)?|taiwan|hong\s*kong|"
    r"macau|thailand|singapore|vietnam|philippines|malaysia|india|australia|new\s*zealand|"
    r"canada|mexico|brazil)\b", re.I)
OVERSEAS_CASED_RE = re.compile(r"U\.[SK]\.|(?<![A-Za-z])U[SK](?![A-Za-z])")
KOREA_WORD_RE = re.compile(r"한국|국내|대한민국|korea", re.I)
# IMAX43은 quote가 1.43:1 **화면비 표기**를 직접 말할 때만("1.43:1", "1.43 : 1",
# "1.43대1", "1.43 대 1"). "용산"만으로는 안 된다 — "옛 용산 예매 소식과 달리 이번에는
# IMAX 1.90:1로"가 첫 판에서 IMAX43 근거로 통과했다. 숫자 "1.43"만 보면 "예고편은 1.43만 회
# 재생됐다"도 통과한다(2차 검토). 개봉한 뒤에는 KOBIS 관측(용산 IMAX관 편성)으로 붙으므로,
# 여기서 놓쳐도 잃는 것은 개봉 전 며칠이다.
IMAX43_RATIO_RE = re.compile(r"1\.43\s*(?::|∶|대)\s*1(?![0-9.])")
IMAX190_RATIO_RE = re.compile(r"1\.90|1\.9\s*(?::|∶|대)\s*1(?![0-9])")
# quote는 상영·개봉을 말하는 **문장**이어야 한다. 두 가지를 거르려는 것이다:
#   - "IMAX 카메라로 촬영" 같은 제작 사실 — 한국 상영 근거가 아니다.
#   - 극장 사이트 메뉴("IMAX · 4DX · 스크린X 특별관")를 그대로 옮긴 것.
# 국내 기사는 개봉을 "관객을 만난다"·"선보인다"·"볼 수 있다"처럼 돌려 말하는 일이 많아
# 말 목록을 넓게 잡았다. 그래도 못 잡는 표현이면 그 포맷이 버려질 뿐이다(안전한 쪽).
SCREENING_WORD_RE = re.compile(
    r"개봉|상영|예매|관람|선보|만나|만난|공개|편성|볼\s*수|오픈|"
    r"release|screening|screens\b|showing|theat(?:er|re)s?\b|in cinemas|tickets?", re.I)
HANGUL_RE = re.compile(r"[가-힣]")
LATIN_RE = re.compile(r"[A-Za-z]")
# quote가 한국·국내를 말하지 않을 때, 페이지 글자(한글+로마자) 중 한글이 이 비율 이상이면
# 국내 매체로 본다. "'듄: 파트 3'는 IMAX, 돌비 시네마 … 상영을 확정했다"처럼 국내 기사는
# 굳이 "국내"라고 쓰지 않는 일이 많다.
PAGE_HANGUL_MIN = 0.5
QUOTE_MIN_CHARS = 10
QUOTE_MAX_CHARS = 300

QUOTE_MARKS_RE = re.compile(r"[\"'`‘’“”«»「」『』]")
SPACE_RE = re.compile(r"\s+")
NONWORD_RE = re.compile(r"[\W_]+")
MIDDOT_RE = re.compile(r"[·ㆍ・･•‧]")


def _nfkc(s: str) -> str:
    return unicodedata.normalize("NFKC", MIDDOT_RE.sub("·", s or ""))


def squash(s: str) -> str:
    """공백만 접는다. 저장·표시·부정 표현 거리 재기용."""
    return SPACE_RE.sub(" ", _nfkc(s)).strip()


def compact(s: str) -> str:
    """quote 대조용. 공백과 따옴표를 모두 지운다 — 페이지에서 태그를 걷어 내면
    `<b>IMAX</b>로` 가 'IMAX 로'가 되는 식으로 공백이 생기거나 사라진다."""
    return SPACE_RE.sub("", QUOTE_MARKS_RE.sub("", _nfkc(s).casefold()))


def loose(s: str) -> str:
    """제목 대조용. 공백·따옴표·콜론·가운뎃점을 포함해 문장부호를 모두 지운다
    (`'어벤져스: 둠스데이'는` → `어벤져스둠스데이는`)."""
    return NONWORD_RE.sub("", _nfkc(s).casefold())


def _words(s: str) -> str:
    """로마자 제목 대조용. 영문자·숫자 말고는 모두 공백 하나로."""
    return " " + " ".join(re.findall(r"[0-9a-z]+", _nfkc(s).casefold())) + " "


def title_in(text: str, titles: list) -> bool:
    """text에 작품 제목이 있나. 한글 제목은 문장부호를 지우고 포함 여부로, 로마자
    제목은 단어 경계로 본다("HER"가 "together"에 걸리지 않게). 2글자 미만은 세지 않는다."""
    flat = loose(text)
    words = _words(text)
    for t in titles:
        if not isinstance(t, str):
            continue
        key = loose(t)
        if len(key) < 2:
            continue
        if key.isascii():
            if _words(t) in words:
                return True
        elif key in flat:
            return True
    return False


def negation_near(quote: str, code: str):
    """quote에서 그 포맷 이름 가까이에 있는 부정 표현(처음 것) 또는 None."""
    for m in FORMAT_NAME_RE[code].finditer(quote):
        window = quote[max(0, m.start() - NEG_BEFORE):m.end() + NEG_AFTER]
        neg = NEGATION_RE.search(window)
        if neg:
            return neg.group(0)
    return None


def overseas_word(quote: str):
    m = OVERSEAS_RE.search(quote) or OVERSEAS_CASED_RE.search(quote)
    return m.group(0) if m else None


def imax43_problem(text: str, where: str) -> str | None:
    """IMAX43 근거 조건. `where`는 메시지용("quote", "quote가 든 문장")."""
    if not IMAX43_RATIO_RE.search(text):
        return (f"IMAX43인데 {where}이(가) 1.43:1 화면비를 말하지 않음 — 기본은 IMAX190"
                f"(용산 언급·숫자 1.43만으로는 안 됨)")
    if IMAX190_RATIO_RE.search(text):
        return f"IMAX43인데 {where}이(가) 1.90:1도 말함 — 어느 화면비 상영인지 모호"
    neg = NEGATION_RE.search(text)
    if neg:
        return f"IMAX43인데 {where}에 부정 표현 {neg.group(0)!r}이 있음"
    return None


# 문장이 끝나는 자리. "."는 뒤가 공백·줄끝이거나 앞이 "다"·"요"일 때만 — 소수점(1.43:1)·
# 도메인(cgv.co.kr) 가운데의 점은 문장 끝이 아니다. "U.S." 같은 한 글자 대문자 약어도 아니다.
SENTENCE_END_RE = re.compile(r"[.!?。]|\n")


def sentence_cuts(text: str) -> list:
    """다음 문장이 시작하는 인덱스(종결 부호 바로 뒤) 목록, 오름차순."""
    cuts = []
    for m in SENTENCE_END_RE.finditer(text):
        i = m.start()
        if text[i] == ".":
            prev = text[i - 1] if i > 0 else ""
            nxt = text[i + 1] if i + 1 < len(text) else " "
            if not (nxt.isspace() or prev in ("다", "요")):
                continue
            if prev.isascii() and prev.isupper() and (i < 2 or not text[i - 2].isalpha()):
                continue
        cuts.append(i + 1)
    return cuts


def _flat_with_index(text: str) -> tuple:
    """compact()와 같은 글자열과, 그 글자 하나하나의 원문 인덱스."""
    chars, idx = [], []
    for i, ch in enumerate(text):
        if ch.isspace() or QUOTE_MARKS_RE.match(ch):
            continue
        for c in ch.casefold():
            chars.append(c)
            idx.append(i)
    return "".join(chars), idx


def quote_sentences(page_text: str, quote: str) -> list:
    """quote가 페이지에 나오는 자리마다 (그 자리를 담은 문장 전체, 문장 경계를 넘는지).
    없으면 빈 목록. 대조는 page_problem의 예전 방식(compact — 공백·따옴표 무시)과 같다."""
    text = _nfkc(page_text)
    flat, idx = _flat_with_index(text)
    key = compact(quote)
    if not key:
        return []
    cuts = sentence_cuts(text)
    out = []
    pos = flat.find(key)
    while pos >= 0:
        start, end = idx[pos], idx[pos + len(key) - 1] + 1
        lo = bisect.bisect_right(cuts, start)          # start 이후 첫 경계
        crosses = lo < len(cuts) and cuts[lo] < end
        s = cuts[lo - 1] if lo > 0 else 0
        hi = bisect.bisect_left(cuts, end)
        e = cuts[hi] if hi < len(cuts) else len(text)
        out.append((squash(text[s:e]), crosses))
        pos = flat.find(key, pos + 1)
    return out


def sentence_problem(sentence: str, code: str) -> str | None:
    """quote가 든 문장 전체로 다시 보는 것 — 부정·해외·IMAX43."""
    neg = negation_near(sentence, code)
    if neg:
        return (f"quote가 든 문장에서 {code} 포맷 이름 가까이에 부정 표현 {neg!r} — "
                f"상영하지 않는다는 문장일 수 있음")
    abroad = overseas_word(sentence)
    if abroad:
        return f"quote가 든 문장이 해외 지역({abroad!r})을 말함 — 한국 상영 공지만 근거"
    if code == "IMAX43":
        return imax43_problem(sentence, "quote가 든 문장")
    return None


def hangul_ratio(text: str) -> float:
    h = len(HANGUL_RE.findall(text or ""))
    latin = len(LATIN_RE.findall(text or ""))
    return h / (h + latin) if (h + latin) else 0.0


def quote_problem(item: dict, titles: list) -> str | None:
    """페이지 없이 볼 수 있는 것 — 전부 quote 한 문장 안에서. 통과하면 None (순수 함수)."""
    code = item.get("format")
    if not isinstance(code, str) or code not in FORMAT_NAME_RE:
        return f"알 수 없는 포맷 {code!r}"
    source = item.get("source")
    if not isinstance(source, str) or not source.startswith(("http://", "https://")):
        return "source URL 없음"
    raw = item.get("quote")
    if not isinstance(raw, str):
        return "quote가 문자열이 아님"
    quote = squash(raw)
    if len(quote) < QUOTE_MIN_CHARS:
        return f"quote가 너무 짧음 ({len(quote)}자 < {QUOTE_MIN_CHARS})"
    if len(quote) > QUOTE_MAX_CHARS:
        return f"quote가 너무 김 ({len(quote)}자 > {QUOTE_MAX_CHARS}) — 짧은 원문 문장이어야 한다"
    if not FORMAT_NAME_RE[code].search(quote):
        return f"quote가 {code} 포맷 이름을 부르지 않음"
    neg = negation_near(quote, code)
    if neg:
        return f"quote에서 {code} 포맷 이름 가까이에 부정 표현 {neg!r} — 상영하지 않는다는 문장일 수 있음"
    abroad = overseas_word(quote)
    if abroad:
        return f"quote가 해외 지역({abroad!r})을 말함 — 한국 상영 공지만 근거"
    if code == "IMAX43":
        why = imax43_problem(quote, "quote")
        if why:
            return why
    if not SCREENING_WORD_RE.search(quote):
        return "quote가 상영·개봉을 말하는 문장이 아님 (촬영 사실·메뉴 문구는 근거가 아님)"
    if not title_in(quote, titles):
        return ("quote에 작품 제목(한국어·영어)이 없음 — 제목·포맷·상영이 한 문장에 있어야 근거"
                " (페이지 다른 곳의 제목은 세지 않는다)")
    return None


def page_problem(page_text: str, item: dict) -> str | None:
    """받은 본문으로 (a) quote가 그대로 있는지 (b) quote가 한 문장 안에 있고 그 문장 전체가
    부정·해외·IMAX43 검사를 지나는지 (c) 국내 매체인지 본다 (순수 함수).

    quote가 페이지에 여러 번 나오면 모든 자리가 통과해야 한다(안전한 쪽).
    """
    quote = str(item.get("quote") or "")
    code = item.get("format")
    hits = quote_sentences(page_text, quote)
    if not hits:
        return "quote가 페이지 본문에 없음"
    for sentence, crosses in hits:
        if crosses:
            return "quote가 문장 경계를 넘음 — 두 문장 이상을 이어 붙인 quote는 근거가 아님"
        if isinstance(code, str) and code in FORMAT_NAME_RE:
            why = sentence_problem(sentence, code)
            if why:
                return why
    if not KOREA_WORD_RE.search(_nfkc(quote)) and hangul_ratio(page_text) < PAGE_HANGUL_MIN:
        return (f"quote가 한국·국내를 말하지 않고 페이지도 한국어 위주가 아님 "
                f"(한글 비율 {hangul_ratio(page_text):.2f} < {PAGE_HANGUL_MIN})")
    return None


def check_evidence(page_text: str, item: dict, titles: list) -> str | None:
    return quote_problem(item, titles) or page_problem(page_text, item)


def url_problem(url: str) -> str | None:
    """받으러 가도 되는 URL인가. 러너에서 내부 주소를 두드리지 않게 하는 최소한."""
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return "URL 형식 오류"
    if parts.scheme not in ("http", "https"):
        return f"http(s)가 아님 ({parts.scheme!r})"
    host = parts.hostname or ""
    if not host or "." not in host:
        return "호스트 없음"
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return None
    return None if ip.is_global else "사설·루프백 주소"


FETCH_HEADERS = {
    # 국내 언론·극장 사이트는 UA 없는 요청을 말없이 버리는 경우가 있다(screening.py와 같은 이유).
    "User-Agent": screening.REQUEST_HEADERS["User-Agent"],
    "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8",
}
FETCH_TIMEOUT = 15
FETCH_MAX_BYTES = 3 * 1024 * 1024
# 한 실행에서 받는 페이지 수 상한. 후보 MAX_OFFER편 × 포맷 넷 = 12. 시간은 최악
# 12 × 15초 = 3분으로 잡 타임아웃(50분) 안이다.
MAX_FETCHES = 12
META_CHARSET_RE = re.compile(rb"""<meta[^>]+charset\s*=\s*["']?\s*([A-Za-z0-9_\-]+)""", re.I)
KOREAN_CHARSETS = {"euc-kr", "euckr", "ks_c_5601-1987", "ksc5601", "windows-949",
                   "x-windows-949", "cp949"}
STRIP_BLOCK_RE = re.compile(r"<(script|style|noscript|template|svg)\b[^>]*>.*?</\1\s*>",
                            re.I | re.S)
COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
TAG_RE = re.compile(r"<[^>]+>")
BLOCK_TAG_RE = re.compile(
    r"<\s*/?\s*(?:br|p|div|li|ul|ol|dd|dt|h[1-6]|tr|td|th|table|blockquote|section|article|"
    r"header|footer|figcaption|caption|title)\b[^>]*>", re.I)
HSPACE_RE = re.compile(r"[^\S\n]+")
NEWLINES_RE = re.compile(r"\s*\n\s*")


class EvidenceFetchError(RuntimeError):
    pass


class _GuardedRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        why = url_problem(newurl)
        if why:
            raise EvidenceFetchError(f"리다이렉트 거부({why}): {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_GuardedRedirect)


def decode_body(raw: bytes, charset: str = None) -> str:
    """선언된 charset(헤더 → meta)을 믿고, 없으면 utf-8 → cp949 순으로 시도."""
    declared = charset
    if not declared:
        m = META_CHARSET_RE.search(raw[:8192])
        if m:
            declared = m.group(1).decode("ascii", "ignore")
    if declared:
        cs = declared.strip().lower()
        cs = "cp949" if cs in KOREAN_CHARSETS else cs
        try:
            # 상한에서 잘린 꼬리의 깨진 바이트 하나로 전체를 버리지 않는다.
            return raw.decode(cs, errors="replace")
        except (LookupError, UnicodeError):
            # 모르는 이름(LookupError)뿐 아니라, `charset=idna`처럼 errors="replace"를
            # 지원하지 않는 코덱은 UnicodeError를 낸다(codex 검토에서 재현). 선언을
            # 버리고 아래로 내려간다 — 페이지 하나 때문에 실행이 죽으면 안 된다.
            pass
    for cs in ("utf-8", "cp949"):
        try:
            return raw.decode(cs)
        except UnicodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def html_to_text(doc: str) -> str:
    """본문 텍스트. 블록 태그(p·div·li·h1~6·br 등)는 줄바꿈으로 남긴다 — 마침표 없는 제목
    줄이 다음 문단 첫 문장에 붙으면 문장 단위 검사(quote_sentences)가 엉뚱한 문장을 본다."""
    doc = COMMENT_RE.sub(" ", doc)
    doc = STRIP_BLOCK_RE.sub(" ", doc)
    doc = BLOCK_TAG_RE.sub("\n", doc)
    doc = TAG_RE.sub(" ", doc)
    doc = HSPACE_RE.sub(" ", html.unescape(doc))
    return NEWLINES_RE.sub("\n", doc).strip()


def fetch_page_text(url: str) -> str:
    """URL 본문 텍스트. 못 받으면 EvidenceFetchError — 호출한 쪽은 실패로 본다.

    자바스크립트로 그리는 페이지(극장 예매·이벤트 페이지 다수)는 본문이 HTML에
    없어 quote를 찾지 못한다. 그래서 프롬프트가 기사·보도자료를 먼저 쓰라고 한다.
    """
    why = url_problem(url)
    if why:
        raise EvidenceFetchError(why)
    req = urllib.request.Request(url, headers=dict(FETCH_HEADERS))
    try:
        with _OPENER.open(req, timeout=FETCH_TIMEOUT) as r:
            ctype = (r.headers.get("Content-Type") or "").lower()
            if ctype and not any(t in ctype for t in ("html", "text/plain", "xml")):
                raise EvidenceFetchError(f"본문이 HTML이 아님 ({ctype})")
            raw = r.read(FETCH_MAX_BYTES)
            charset = r.headers.get_content_charset()
    except EvidenceFetchError:
        raise
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as e:
        raise EvidenceFetchError(str(e)) from e
    return html_to_text(decode_body(raw, charset))


class EvidenceChecker:
    """한 실행 동안 페이지를 한 번씩만 받고(MAX_FETCHES까지), 근거를 검증한다.

    `fetch`를 바꿔 끼우면 네트워크 없이 시험할 수 있다.

    어떤 입력에도 예외를 밖으로 내지 않는다. 근거 하나의 모양이 이상하거나(format이
    목록) 페이지 하나가 이상해도(모르는 charset) 그 근거만 실패로 적는다 — 첫 판에서는
    둘 다 실행 전체를 죽여 감사·커밋까지 건너뛰었다(codex 검토).
    """

    def __init__(self, fetch=None, max_fetches: int = MAX_FETCHES):
        self._fetch = fetch or fetch_page_text
        self._pages: dict = {}
        self._errors: dict = {}
        self.max_fetches = max_fetches
        self.fetches = 0

    def page(self, url: str) -> str:
        if url in self._pages:
            return self._pages[url]
        if url in self._errors:
            raise EvidenceFetchError(self._errors[url])
        if self.fetches >= self.max_fetches:
            raise EvidenceFetchError(f"이번 실행의 페이지 확인 상한({self.max_fetches}회)을 넘음")
        self.fetches += 1
        try:
            text = self._fetch(url)
            if not isinstance(text, str):
                raise EvidenceFetchError(f"본문이 문자열이 아님({type(text).__name__})")
        except EvidenceFetchError as e:
            self._errors[url] = str(e)
            raise
        except Exception as e:  # noqa: BLE001 — 페이지 하나 때문에 실행을 죽이지 않는다
            self._errors[url] = f"{type(e).__name__}: {e}"
            raise EvidenceFetchError(self._errors[url]) from e
        self._pages[url] = text
        return text

    def verify(self, items, titles: list, wanted: set = None) -> tuple:
        """(통과 {code: {format, source, quote}}, 실패 [{format, source, why}]).

        `wanted`가 주어지면 그 포맷의 근거만 본다(필요 없는 페이지는 받지 않는다).
        한 포맷에 근거 하나가 통과하면 그 포맷의 나머지 근거는 보지 않는다.
        실패의 format·source는 문자열이거나 None이다(로그·이슈에 그대로 찍힌다).
        """
        verified, failures = {}, []
        titles = [t for t in (titles or []) if isinstance(t, str)]
        if not isinstance(items, list):
            return verified, ([{"format": None, "source": None,
                                "why": "evidence가 목록이 아님"}] if items else [])
        for item in items:
            code = url = None
            try:
                if not isinstance(item, dict):
                    failures.append({"format": None, "source": None,
                                     "why": "근거 항목이 객체가 아님"})
                    continue
                code = item.get("format")
                url = item.get("source") if isinstance(item.get("source"), str) else None
                if not isinstance(code, str):
                    failures.append({"format": None, "source": url,
                                     "why": f"format이 문자열이 아님({type(code).__name__})"})
                    code = None
                    continue
                if (wanted is not None and code not in wanted) or code in verified:
                    continue
                why = quote_problem(item, titles)
                if not why:
                    try:
                        why = page_problem(self.page(url), item)
                    except EvidenceFetchError as e:
                        why = f"페이지를 받지 못함: {e}"
                if why:
                    failures.append({"format": code, "source": url, "why": why})
                    continue
                verified[code] = {"format": code, "source": url,
                                  "quote": squash(item["quote"])}
            except Exception as e:  # noqa: BLE001 — 근거 하나만 실패로 적는다
                failures.append({"format": code, "source": url,
                                 "why": f"근거 처리 중 오류 {type(e).__name__}: {e}"})
        return verified, failures


# ---------------------------------------------------- announced_formats.json

def load_announced(path: Path = None, log=print) -> dict:
    """announced_formats.json. 깨졌으면 경고 후 {}, 모양이 틀린 작품 항목은 뺀다."""
    p = path or ANNOUNCED
    data = _read_json_dict(p, log)
    good = {wid: e for wid, e in data.items()
            if isinstance(e, dict) and isinstance(e.get("formats", {}), dict)}
    if len(good) != len(data):
        log(f"::warning::{p.name}: 모양이 틀린 작품 항목 {len(data) - len(good)}개를 뺐다")
    return good


def save_announced(doc: dict, path: Path = None) -> None:
    screening.write_json(path or ANNOUNCED, doc)


def record_announced(doc: dict, work_id: str, tmdb_id, verified: dict, today,
                     final_badges=None) -> None:
    """통과한 근거를 장부에 넣는다. 이미 있는 포맷은 덮지 않는다 — 처음 배지를
    붙인 근거가 그 배지의 근거다.

    `final_badges`가 주어지면 그 안에 있는 포맷만 적는다. 장부는 **최종 피드에 남은
    배지**의 근거다 — 첫 판은 같은 응답의 뒤 변경이 배지를 되돌려도(["IMAX190"] 다음
    ["STD"]) 앞 변경의 근거를 남겼다(codex 검토). 남길 것이 없으면 항목을 만들지 않는다.
    """
    codes = [c for c in verified
             if final_badges is None or c in set(final_badges)]
    if not codes:
        return
    entry = doc.setdefault(work_id, {})
    if tmdb_id is not None:
        entry["tmdbId"] = tmdb_id
    formats = entry.setdefault("formats", {})
    for code in codes:
        if code in formats:
            continue
        ev = verified[code]
        formats[code] = {"source": ev["source"], "quote": ev["quote"],
                         "verifiedAt": today.isoformat()}
