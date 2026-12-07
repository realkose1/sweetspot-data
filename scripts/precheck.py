#!/usr/bin/env python3
"""큐레이션 실행 여부 사전 점검 — Claude를 부를 이유가 있는 날인지 무료로 판정한다.

daily_curation.py 는 한 번 돌 때마다 $0.3 안팎이 든다(웹 검색 6회 + Sonnet 5.5).
그런데 이 앱의 데이터는 매일 바뀌지 않는다. 한국 개봉은 수요일에 몰려 있고,
특수관 포맷 확정·종료 공지는 개봉 전후 며칠에 집중된다. 그래서 매일 무조건
돌리면 한 달의 대부분을 "변경 없음"을 확인하는 데 쓴다.

이 스크립트는 매일 아침 먼저 돌면서, 아래 중 하나라도 해당할 때만 Claude 단계를
켠다. 전부 무료다 — TMDB는 무료 API이고 나머지는 날짜 계산이다.

  1. 수동 실행(workflow_dispatch)          → FORCE=1
  2. 화요일 또는 목요일(KST)                 → 개봉 전날·다음날. 주 2회 기본 점검.
  3. 어떤 작품의 개봉일이 오늘 ±3일 이내      → 포맷 확정/종료 공지가 나오는 창.
  4. TMDB 한국 상영작 목록에 처음 보는 작품   → 새 개봉이 있었다 = 판이 바뀌었다.
  5. TMDB의 한국 개봉일이 curated.json과 다름  → 개봉일이 옮겨졌다.
  6. KOBIS 상영 후보가 남아 있음              → 특수관에 걸렸는데 아직 작품이 아니다.
  7. 처음 보는 개봉 예정 화제작 (2026-12-07~) → 카운트다운에 넣을지 공지를 찾아볼 때.

4·5·7은 TMDB_READ_TOKEN 이 있을 때만 검사한다. 없으면 나머지만으로 동작하며, 그 경우
기존 "주 2회"와 비용이 같고 요일만 개봉 사이클에 맞춰진 것이다.

6은 `screening.py`가 만든 screening_candidates.json을 읽는다. 무료다(파일 하나).
같은 후보로 매일 유료 단계를 켜지 않기 위해, 이미 처리한(추가했거나 이유를 달아
거절한) movieCd는 screening_state.json의 handledCandidates에 날짜와 함께 남고
CANDIDATE_REOFFER_DAYS일 동안 제안하지 않는다. 판정 로직은 screening.py의
`offerable_candidates()` 하나뿐이다 — precheck와 daily_curation이 각자 해석하면
"처리했는데 또 제안"이 조용히 생긴다.

## 자동 매핑 (2026-12-07~, 토큰 있을 때)

6을 세기 전에 후보를 TMDB로 확정(tmdb_resolve)해 보고, 그 tmdbId가 이미
curated.json에 있으면 kobis_movies.json에 매핑을 넣고 처리 기록을 "mapped"로 남긴다
(screening.automap_known_works). 개봉 예정작은 movieCd 없이 피드에 먼저 들어오므로
개봉 이틀 전 KOBIS에 뜨는 순간 "새 작품 후보"로 보인다. 이걸 모델에게 넘기면 중복
추가를 시도하다 거절당하기를 반복하고, 그동안 screening.json에는 그 작품의 상영관이
빈다. 판단할 것이 없는 일이라 **Claude가 돌지 않는 날에도** 여기서 끝낸다. 매핑된
작품의 상영관은 다음 날 screening.py가 잡는다(오늘 screening.json은 이미 만들어졌다).
매핑된 후보는 6의 트리거에서 빠진다 — 그것 때문에 유료 단계를 켜지 않는다.

자동 매핑은 tmdbId 일치만으로 하지 않는다 — 제목·개봉일 창·등록연도·기존 매핑과
ignore까지 맞아야 하고, 하나라도 어긋나면 사람에게 넘긴다(screening.py "자동 매핑" 주석).
매핑한 작품이 **오늘** screening.py에서 막 은퇴했으면 되돌린다(undo_todays_retirement).
그때만 이 스크립트가 curated.json을 쓴다.

자동 매핑과 개봉 예정 발견(7)은 통째로 try 안에서 돈다. 둘 중 하나가 예외를 내도
::warning::만 남기고 나머지 트리거 판정은 그대로 한다 — 첫 판에서는 TMDB 응답이 잘린
것(IncompleteRead) 하나로 사전 점검 전체가 죽었다(codex 검토).

## 개봉 예정 화제작 (7, 2026-12-07~)

TMDB discover로 내일~+60일 한국 극장 개봉작을 찾아 upcoming_candidates.json에 남긴다
(upcoming.py 머리말). 피드에 있는 것과 오늘 KOBIS 후보로 확정된 것을 먼저 빼고 고른다.
**아직 프롬프트에 실린 적 없는** 후보가 있을 때만 켠다(seen은 daily_curation이 실은
뒤에 적는다). 거절된 후보의 재제안(7일 쿨다운 뒤)은 그 자체로 켜지 않고, 다른 이유로
도는 날에 같이 실린다.

## 스냅샷 (tmdb_snapshot.json)

4번의 "처음 보는 작품"을 판정하려면 지난번에 무엇을 봤는지 기억해야 한다. 그
기억이 저장소에 커밋되는 tmdb_snapshot.json 이다. 두 가지를 의도적으로 지켰다:

- **추가만 감지하고 이탈은 무시한다.** now_playing은 인기순이라 순위가 바뀌면
  1~2페이지 경계에서 작품이 드나든다. 이탈까지 트리거로 삼으면 순위 흔들림
  때문에 매일 Claude가 돈다. 새 id가 *처음* 나타나는 것만 세면 개봉 한 번에
  트리거 한 번이다. 90일 지난 작품은 스냅샷에서 지워 크기를 묶어둔다.
- **점검 시각을 스냅샷에 넣지 않는다.** 스냅샷은 내용이 바뀐 날만 바뀌고, 그 날은
  어차피 Claude가 도는 날이다. (매일 움직이는 값은 curated.json의 dataTimestamp
  하나뿐이며, 그건 워크플로우가 건너뛴 날에도 따로 갱신한다 — 앱의 "기준 날짜"
  라벨용. 이 스크립트는 curated.json을 쓰지 않는다 — 위 "자동 매핑"의 은퇴 되돌림만 예외.)

출력: $GITHUB_OUTPUT 에 run=true|false 와 reason=... 을 쓴다. 로컬에서는 stdout.
"""

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import screening
import tmdb_resolve
import upcoming

KST = timezone(timedelta(hours=9))
REPO_ROOT = Path(__file__).resolve().parent.parent
CURATED = REPO_ROOT / "curated.json"
SNAPSHOT = REPO_ROOT / "tmdb_snapshot.json"

# 화(1)·목(3). Monday=0.
BASELINE_WEEKDAYS = {1: "화요일", 3: "목요일"}
RELEASE_WINDOW_DAYS = 3
NOW_PLAYING_PAGES = 2          # 인기순 40편. 그 밖의 소규모 개봉은 특수관과 무관.
SNAPSHOT_RETENTION_DAYS = 90


def tmdb_get(token: str, path: str) -> dict:
    """TMDB GET. 실패는 tmdb_resolve.TmdbError 하나로 온다(잘린 응답·소켓 오류·깨진 JSON 포함)."""
    return tmdb_resolve._get(token, path)


def parse_curated_date(s):
    """'yyyy.MM.dd' → date, 없거나 형식이 다르면 None."""
    try:
        return datetime.strptime(s, "%Y.%m.%d").date()
    except (TypeError, ValueError):
        return None


def kr_theatrical_date(token: str, tmdb_id: int):
    """TMDB의 한국 극장 개봉일(type 3). 없으면 KR 항목 중 가장 이른 날짜, 그것도 없으면 None."""
    try:
        data = tmdb_get(token, f"/movie/{tmdb_id}/release_dates")
    except tmdb_resolve.TmdbError:
        return None
    for entry in data.get("results") or []:
        if entry.get("iso_3166_1") != "KR":
            continue
        dates = entry.get("release_dates", [])
        theatrical = [d for d in dates if d.get("type") == 3]
        pool = theatrical or dates
        stamps = sorted(d["release_date"][:10] for d in pool if d.get("release_date"))
        return datetime.strptime(stamps[0], "%Y-%m-%d").date() if stamps else None
    return None


def automap_candidates(token: str, pool: list, data: dict, state: dict, today,
                       now: datetime) -> tuple:
    """후보 중 이미 피드에 있는 작품을 kobis_movies.json에 매핑한다 (머리말 "자동 매핑").

    처리 기록 창 안의 후보도 본다 — 어제 모델이 "이미 있는 작품"으로 거절했거나
    사람이 그 사이 작품을 손으로 넣었을 수 있고, 매핑은 몇 번을 해도 같은 결과다.
    TMDB로 특정하지 못한 후보(needsHuman)는 여기서 손대지 않는다 — 이슈는
    daily_curation이 연다(기존 경로).

    반환: (매핑한 movieCd 집합, 후보들의 TMDB 확정 tmdbId 집합). 뒤의 것은 개봉 예정
    발견(7)에서 뺀다 — KOBIS에 이미 뜬 작품은 관측이 근거인 경로로 간다.
    """
    offerable_cds = {str(c["movieCd"])
                     for c in screening.offerable_candidates(pool, state, today)}
    resolved, _ = tmdb_resolve.resolve_all(token, pool)
    mapped, _human, _rest, issues, reverted = screening.automap_known_works(
        resolved, data["works"], state, today, offerable_cds=offerable_cds,
        horizon_days=upcoming.horizon_days())
    if mapped or issues or reverted:
        screening.save_state_file(state)
        screening.record_changes(issues, now.strftime("%Y-%m-%dT%H:%M:%S+09:00"))
    if reverted:
        # 은퇴 되돌림만 curated.json을 고친다. 형식은 daily_curation과 같게.
        screening.write_json(CURATED, data)
    return mapped, {r["tmdbId"] for r in resolved}


def discover_upcoming(token: str, works: list, today, kobis_tmdb=frozenset()) -> list:
    """7. 개봉 예정 화제작 — upcoming_candidates.json을 갱신하고 아직 프롬프트에 실린
    적 없는 후보를 돌려준다.

    파일은 내용이 바뀐 날만 쓴다(스냅샷과 같은 원칙). 인기도 숫자는 저장하지 않으므로
    순위만 흔들린 날은 바뀌지 않는다.
    """
    known = upcoming.curated_tmdb_ids(works)
    try:
        cands, excluded = upcoming.discover_candidates(token, today, known,
                                                        exclude=kobis_tmdb)
    except tmdb_resolve.TmdbError as e:
        print(f"::warning::TMDB discover 조회 실패 — 개봉 예정 발견(7)만 생략 ({e})")
        return []
    for mid, title, why in excluded:
        print(f"  개봉 예정 제외 {mid} {title} — {why}")
    doc = upcoming.load_doc()
    before = json.dumps(doc, ensure_ascii=False, sort_keys=True)
    new = upcoming.merge_discovery(doc, cands, known, today)
    if json.dumps(doc, ensure_ascii=False, sort_keys=True) != before:
        upcoming.save_doc(doc)
    print(f"개봉 예정 후보 {len(cands)}편 (아직 안 실린 것 {len(new)}편, "
          f"창 {upcoming.horizon_days()}일): "
          + (", ".join(f"{c['koTitle']}({c['date']})" for c in cands) or "없음"))
    return new


def main() -> int:
    now = datetime.now(KST)
    today = now.date()
    reasons: list[str] = []

    data = json.loads(CURATED.read_text(encoding="utf-8"))
    works = data["works"]
    token = os.environ.get("TMDB_READ_TOKEN", "").strip()
    if not token:
        print("::warning::TMDB_READ_TOKEN 없음 — 개봉 감지(4·5)·자동 매핑·개봉 예정 "
              "발견(7) 생략, 요일·개봉일 창·KOBIS 후보만 적용")

    # 1. 수동 실행
    if os.environ.get("FORCE") == "1":
        reasons.append("수동 실행")

    # 2. 기본 점검 요일
    if today.weekday() in BASELINE_WEEKDAYS:
        reasons.append(f"{BASELINE_WEEKDAYS[today.weekday()]} 기본 점검")

    # 3. 개봉일 창
    for w in works:
        d = parse_curated_date(w.get("date"))
        if d and abs((d - today).days) <= RELEASE_WINDOW_DAYS:
            reasons.append(f"{w['title']} 개봉일({w['date']})이 ±{RELEASE_WINDOW_DAYS}일 이내")

    # 6. KOBIS 상영 후보 — 무료(로컬 파일 두 개). 토큰과 무관하게 항상 검사한다.
    state = screening.load_state_file()
    # 비영화 키워드에 걸린 후보로는 유료 단계를 켜지 않는다. daily_curation도 같은
    # 규칙으로 프롬프트에서 빼지만, 거기서만 걸러내면 "콘서트 한 편 때문에 $0.4"가
    # 그대로 나간다 — 판정을 켤지 말지가 이 스크립트의 일이므로 여기서도 본다.
    # 배지 근거(프리미엄 접미사 관측)가 없는 후보도 마찬가지다 — daily_curation이
    # 어차피 추가를 거부한다(2026-09-24 residentevil 사고 이후 규칙).
    pool = [c for c in screening.load_candidates_file()
            if not screening.nonfilm_reason(c["kobisNm"])
            and screening.premium_formats_of(c)]
    # 이미 피드에 있는 작품이면 여기서 매핑하고 끝낸다(머리말 "자동 매핑"). 매핑된
    # 후보는 처리 기록이 남아 아래 offerable에서 빠진다. 실패해도 판정은 계속한다.
    kobis_tmdb: set = set()
    if token and pool:
        try:
            _mapped, kobis_tmdb = automap_candidates(token, pool, data, state, today, now)
        except Exception as e:  # noqa: BLE001 — 무료 단계의 부가 작업이 트리거 판정을 막지 않게
            print(f"::warning::자동 매핑 실패 — 이번엔 건너뛰고 트리거 판정은 계속한다 "
                  f"({type(e).__name__}: {e})")
            state = screening.load_state_file()   # 반쯤 고친 상태로 6을 세지 않는다
    offerable = screening.offerable_candidates(pool, state, today)
    if offerable:
        head = ", ".join(f"{c['kobisNm']}({c['theaterCount']}곳)" for c in offerable[:3])
        reasons.append(f"KOBIS 특수관 상영 후보 {len(offerable)}편: {head}"
                       + (" 외" if len(offerable) > 3 else ""))

    # 4·5·7. TMDB — 토큰이 있을 때만
    snapshot_changed = False
    if token:
        # 7. 처음 보는 개봉 예정 화제작. 재제안은 여기서 세지 않는다(머리말).
        try:
            new_upcoming = discover_upcoming(token, works, today, kobis_tmdb)
        except Exception as e:  # noqa: BLE001 — 머리말 "자동 매핑" 마지막 문단
            print(f"::warning::개봉 예정 발견(7) 실패 — 이 검사만 생략 ({type(e).__name__}: {e})")
            new_upcoming = []
        if new_upcoming:
            shown = ", ".join(f"{c['koTitle']}({c['date']})" for c in new_upcoming[:3])
            reasons.append(f"개봉 예정 화제작 처음 봄 {len(new_upcoming)}편: {shown}"
                           + (" 외" if len(new_upcoming) > 3 else ""))

        # 4·5는 스냅샷을 쓴다.
        snap = {"seen": {}, "releaseDates": {}}
        if SNAPSHOT.exists():
            snap = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
        seen: dict = snap.setdefault("seen", {})         # tmdbId(str) → release_date
        rel: dict = snap.setdefault("releaseDates", {})   # workId → "yyyy.MM.dd"

        # 4. 처음 보는 상영작
        #
        # 페이지를 **모두** 받은 뒤에만 반영한다. 첫 판은 1페이지에서 seen을 고친 뒤
        # 2페이지가 잘리면(IncompleteRead → TmdbError) 사유 줄만 건너뛰고 스냅샷은
        # 저장했다 — 1페이지의 새 작품이 다른 트리거가 없는 날 아무도 보지 않은 채
        # "본 것"이 됐다(codex 2차 검토). 한 페이지라도 실패하면 오늘은 스냅샷을 아예
        # 저장하지 않는다(아래 np_ok) — 다음 정상 실행이 같은 작품을 다시 신규로 잡는다.
        current_ids: set[str] = set()
        np_ok = True
        np_results = []
        try:
            for page in range(1, NOW_PLAYING_PAGES + 1):
                np = tmdb_get(token, f"/movie/now_playing?region=KR&language=ko-KR&page={page}")
                np_results.extend(np.get("results", []))
        except tmdb_resolve.TmdbError as e:
            np_ok = False
            print(f"::warning::TMDB now_playing 조회 실패 — 이 검사만 생략, 오늘은 스냅샷을 "
                  f"저장하지 않는다 ({e})")
        if np_ok:
            new_titles = []
            for m in np_results:
                mid = str(m["id"])
                current_ids.add(mid)
                if mid not in seen:
                    seen[mid] = m.get("release_date") or today.isoformat()
                    new_titles.append(m.get("title") or mid)
                    snapshot_changed = True
            if new_titles:
                shown = ", ".join(new_titles[:5]) + (" 외" if len(new_titles) > 5 else "")
                reasons.append(f"TMDB 한국 상영작에 새 작품 {len(new_titles)}편: {shown}")

        # 5. 기존 작품의 개봉일 변경
        for w in works:
            cur = parse_curated_date(w.get("date"))
            tid = w.get("tmdbId")
            if not tid:
                continue
            tm = kr_theatrical_date(token, int(tid))
            if tm is None:
                continue
            key = tm.strftime("%Y.%m.%d")
            if rel.get(w["id"]) != key:
                rel[w["id"]] = key
                snapshot_changed = True
            if cur and tm != cur:
                reasons.append(f"{w['title']} 개봉일이 TMDB({key})와 curated({w['date']}) 불일치")

        # 오래된 항목 정리 — 개봉이 오래됐고 **지금 상영 목록에도 없는** 것만.
        #
        # 개봉일만 보고 지우면 안 된다. 첫 테스트에서 90일 넘게 장기 상영 중인
        # 작품(백룸 등 4편)이 스냅샷에 들어가자마자 "오래됨"으로 지워지고, 다음
        # 날 now_playing에서 다시 "처음 보는 작품"으로 잡혀 매일 Claude를
        # 깨웠다 — 이 스크립트가 막으려던 바로 그 비용이다. 현재 목록에 있는
        # 한은 개봉일과 무관하게 기억하고, 목록에서 빠진 뒤에야 정리한다.
        # now_playing을 다 받지 못한 날은 current_ids가 모자라 지우면 안 되는 것을 지운다.
        cutoff = (today - timedelta(days=SNAPSHOT_RETENTION_DAYS)).isoformat()
        stale = [k for k, v in seen.items()
                 if np_ok and (v or "9999") < cutoff and k not in current_ids]
        for k in stale:
            del seen[k]
        if stale:
            snapshot_changed = True

        if snapshot_changed and np_ok:
            screening.write_json(SNAPSHOT, snap, sort_keys=True)

    run = bool(reasons)
    reason = " / ".join(reasons) if run else "트리거 없음 — Claude 점검 생략"
    # 사유에는 TMDB·KOBIS 제목이 들어간다. 줄바꿈이 섞이면 $GITHUB_OUTPUT에 다른 키를
    # 끼워 넣을 수 있으므로 한 줄로 편다(워크플로는 이 값을 env로만 받는다).
    reason = " ".join(reason.split())
    print(f"[{today.isoformat()}] run={'true' if run else 'false'}  {reason}")

    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"run={'true' if run else 'false'}\n")
            f.write(f"reason={reason}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
