"""최근 1년 Steam 신작 전체에서 '얼마나 팔렸나'(리뷰 대리)를 모은다 — 대작부터 작은 인디 히트까지.

순위(동접 100위·판매 순위)에 들지 못한 중소 히트까지 보려고 출시된 게임 전체를 훑는다. 무료·무인증 자료만 쓴다.
- 상점 검색 최신 출시 순 (search/results sort_by=Released_DESC, 게임만): 새로 나온 게임 발견용. 하루 약 200개가 나온다.
  처음 한 번 1년치를 훑고(--backfill, 약 330쪽), 이후에는 매일 지난번 위치 3일 전까지만 다시 훑는다.
- IStoreBrowseService/GetItems (100개씩): 이름·리뷰 수·긍정 %·무료 여부·정가·상위 태그·앞서 해보기 여부
- store appreviewhistogram: 출시(첫 리뷰 날)부터 주별 신규 리뷰 = 판매 흐름 대리 (출시 2년 이내는 주 단위)

후보 풀(steam_recent_pool.json): 출시 45일 이내 게임 전부 + 그 뒤로는 리뷰 100개 이상만 남긴다
(45일 동안 리뷰 100개를 못 넘긴 게임은 나중에 터져도 여기서는 놓친다 — 그런 게임은 steam_trends 순위 쪽에서 잡힌다).
공개 파일(steam_recent.json): 리뷰 TRACK_MIN개 이상 게임의 상세·주별 리뷰 + 출시 달별 출시 수.
판매 추정은 리뷰 × 20~60(경험칙)으로 화면에서 범위로만 보여 준다. 실제 판매량·매출은 공개되지 않는다.

사용: python scripts/fetch_steam_recent.py            (매일)
      python scripts/fetch_steam_recent.py --backfill (처음 한 번: 1년치)
"""
import html
import json
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_games import get, load, save  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "games" / "steam_recent.json"
POOL = ROOT / "data" / "games" / "steam_recent_pool.json"
SEARCH_URL = ("https://store.steampowered.com/search/results/?query&start={}&count=100&sort_by=Released_DESC"
              "&category1=998&infinite=1&cc=us&l=english")
ITEMS_URL = "https://api.steampowered.com/IStoreBrowseService/GetItems/v1/?input_json={}"
TAGS_URL = "https://api.steampowered.com/IStoreService/GetTagList/v1/?language=english"
HISTOGRAM_URL = "https://store.steampowered.com/appreviewhistogram/{}?l=english&review_score_preference=0"

WINDOW_DAYS = 365      # 출시 후 이 기간 안의 게임만
YOUNG_DAYS = 45        # 이 기간 안의 게임은 리뷰가 적어도 풀에 남긴다(뒤늦게 뜨는 게임)
DAILY_YOUNG_DAYS = 14  # 이 기간 안의 게임은 리뷰를 매일 다시 본다(그 뒤 45일까지는 주 1회)
KEEP_MIN = 100         # 45일이 지난 게임은 리뷰 100개 이상만 풀에 남긴다
TRACK_MIN = 500        # 공개 목록·주별 리뷰 대상 (리뷰 500개 ≈ 1만~3만 장 추정)
OVERLAP_DAYS = 3       # 매일 다시 훑을 때 지난번 가장 최근 출시일보다 이만큼 앞까지
DAILY_PAGES, BACKFILL_PAGES = 15, 450
HIST_DAILY_DAYS = 90   # 출시 90일 이내 추적 게임은 주별 리뷰를 매일, 그 뒤는 7일마다

DATE_FORMATS = ("%b %d, %Y", "%d %b, %Y", "%B %d, %Y", "%d %B, %Y")


def parse_date(text):
    text = (text or "").strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return None  # "Coming soon", "Q1 2026" 같은 값은 버린다


def parse_tooltip(text):
    """'Very Positive<br>95% of the 1,234 user reviews ...' -> (1234, 95)"""
    text = html.unescape(text or "")
    n = re.search(r"of the ([\d,]+) user reviews", text)
    p = re.search(r"(\d+)% of the", text)
    return (int(n.group(1).replace(",", "")) if n else 0, int(p.group(1)) if p else None)


def parse_search(payload):
    """검색 결과 한 쪽 -> [(appid, 출시일, 리뷰 수, 긍정 %)]. 묶음 상품(앱 번호가 여러 개)은 뺀다."""
    out = []
    for row in re.split(r'<a href="https://store\.steampowered\.com/', payload.get("results_html") or "")[1:]:
        m = re.search(r'data-ds-appid="(\d+)"', row)
        if not m or not row.startswith("app/"):
            continue
        d = re.search(r'search_released[^>]*>\s*([^<]*?)\s*<', row)
        tip = re.search(r'data-tooltip-html="([^"]*)"', row)
        count, positive = parse_tooltip(tip.group(1)) if tip else (0, None)
        out.append((int(m.group(1)), parse_date(d.group(1)) if d else None, count, positive))
    return out


def parse_items(payload, tag_names):
    """GetItems -> {appid: {...}}"""
    out = {}
    for it in (payload.get("response") or {}).get("store_items") or []:
        if it.get("success") != 1:
            continue
        rev = (it.get("reviews") or {}).get("summary_filtered") or {}
        buy = it.get("best_purchase_option") or {}
        cents = buy.get("original_price_in_cents") or buy.get("final_price_in_cents")
        rel = it.get("release") or {}
        out[it["id"]] = {
            "name": it.get("name") or "",
            "reviews": rev.get("review_count") or 0,
            "positive": rev.get("percent_positive"),
            "free": bool(it.get("is_free")),
            "price": round(int(cents) / 100, 2) if cents and not it.get("is_free") else None,
            "tags": [tag_names[t["tagid"]] for t in (it.get("tags") or []) if t.get("tagid") in tag_names][:3],
            "ea": bool(rel.get("is_early_access")),
            "release": datetime.fromtimestamp(rel["steam_release_date"], timezone.utc).strftime("%Y-%m-%d") if rel.get("steam_release_date") else None,
        }
    return out


def parse_weeks(payload):
    """주별 신규 리뷰 -> (첫 리뷰 날, [첫 주부터 빠짐없이 주별 리뷰 수]).
    월 단위로 오면(첫 리뷰가 2년 넘은 게임 — 앞서 해보기를 오래 한 뒤 최근 정식 출시) 첫 리뷰 날만, weeks=None."""
    r = payload.get("results") or {}
    rows = r.get("rollups") or []
    if not rows:
        return None
    if (r.get("rollup_type") or "week") != "week":
        first = r.get("start_date") or rows[0]["date"]
        return {"first_review": datetime.fromtimestamp(first, timezone.utc).strftime("%Y-%m-%d"), "week0": None, "weeks": None}
    start = datetime.fromtimestamp(rows[0]["date"], timezone.utc).date()
    counts = []
    for x in rows:
        k = (datetime.fromtimestamp(x["date"], timezone.utc).date() - start).days // 7
        while len(counts) <= k:
            counts.append(0)
        counts[k] += (x.get("recommendations_up") or 0) + (x.get("recommendations_down") or 0)
    first = datetime.fromtimestamp(r["start_date"], timezone.utc).strftime("%Y-%m-%d") if r.get("start_date") else start.isoformat()
    return {"first_review": first, "week0": start.isoformat(), "weeks": counts}


def age(release, today):
    return (date.fromisoformat(today) - date.fromisoformat(release)).days


def add_found(state, rows, today, seen=None):
    """검색으로 찾은 게임을 풀에 넣는다. 처음 본 게임(seen에 없던)만 출시 달 출시 수에 더한다. 반환: 쪽 안 가장 이른 출시일
    seen 기본값은 풀 — 매일 다시 훑는 3일 겹침 구간의 게임은 모두 풀에 있으므로(45일 이내는 지우지 않음) 두 번 세지 않는다."""
    pool, months = state["pool"], state["months"]
    seen = set(pool) if seen is None else seen
    oldest = None
    for appid, release, count, positive in rows:
        if not release:
            continue
        oldest = release if oldest is None or release < oldest else oldest
        if release > today or age(release, today) > WINDOW_DAYS:
            continue
        key = str(appid)
        if key not in seen:
            seen.add(key)
            months[release[:7]] = months.get(release[:7], 0) + 1
        if key not in pool:
            pool[key] = [release, count, positive]
        state["cursor"] = max(state.get("cursor") or release, release)
    return oldest


def refresh_due(entry, appid, today):
    release, reviews = entry[0], entry[1] or 0
    a = age(release, today)
    return reviews >= KEEP_MIN or a <= DAILY_YOUNG_DAYS or (a <= YOUNG_DAYS and appid % 7 == date.fromisoformat(today).toordinal() % 7)


def prune(pool, today):
    return {k: v for k, v in pool.items() if age(v[0], today) <= WINDOW_DAYS and (age(v[0], today) <= YOUNG_DAYS or (v[1] or 0) >= KEEP_MIN)}


def histogram_due(game, appid, today):
    checked = game.get("weeks_checked")
    if not checked or not game.get("first_review"):
        return True
    launch = game.get("launch") or game.get("release")
    if launch and age(launch, today) <= HIST_DAILY_DAYS:
        return checked != today
    return age(checked, today) >= 7


def crawl(state, today, max_pages, pause, errors, until=None, seen=None):
    stop = until or ((date.fromisoformat(state["cursor"]) - timedelta(days=OVERLAP_DAYS)).isoformat() if state.get("cursor")
                     else (date.fromisoformat(today) - timedelta(days=WINDOW_DAYS)).isoformat())
    pages = 0
    seen = set(state["pool"]) if seen is None else seen
    for page in range(max_pages):
        rows = None
        for attempt in range(4):  # 상점 검색은 30쪽 남짓마다 잠깐 막는다(429) — 기다렸다 같은 쪽을 다시
            try:
                rows = parse_search(get(SEARCH_URL.format(page * 100)).json())
                break
            except Exception as e:  # noqa: BLE001
                if attempt == 3:
                    errors.append(f"search page {page}: {type(e).__name__}")
                time.sleep(20 * (attempt + 1))
        if rows is None:
            continue
        pages += 1
        if not rows:
            break
        oldest = add_found(state, rows, today, seen)
        if oldest and oldest < stop:
            break
        time.sleep(pause)
    return pages


def collect(today=None, backfill=False, pause=1.2):
    today = today or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    state = load(POOL, {}) or {}
    state.setdefault("pool", {})
    state.setdefault("months", {})
    old = load(OUT, {}) or {}
    games = {int(k): v for k, v in (old.get("games") or {}).items()}
    errors = []

    # 1) 새로 나온 게임 찾기
    if backfill:  # 1년치를 처음부터 다시 센다(출시 수는 이번에 본 게임으로만)
        state["cursor"], state["months"] = None, {}
    pages = crawl(state, today, BACKFILL_PAGES if backfill else DAILY_PAGES, pause, errors, seen=set() if backfill else None)
    if backfill:
        state["backfilled_from"] = (date.fromisoformat(today) - timedelta(days=WINDOW_DAYS)).isoformat()
    if pages == 0 and not state["pool"]:
        raise RuntimeError("search failed and no previous pool")

    # 2) 리뷰 수·상세 (100개씩)
    tag_names = {}
    try:
        tag_names = {t["tagid"]: t["name"] for t in get(TAGS_URL).json()["response"]["tags"]}
    except Exception as e:  # noqa: BLE001
        errors.append(f"tags: {type(e).__name__}")
    due = [int(k) for k, v in state["pool"].items() if refresh_due(v, int(k), today)]
    details = {}
    for i in range(0, len(due), 100):
        chunk = due[i:i + 100]
        query = json.dumps({"ids": [{"appid": a} for a in chunk], "context": {"language": "english", "country_code": "US"},
                            "data_request": {"include_reviews": True, "include_tag_count": 5, "include_release": True,
                                             "include_all_purchase_options": True}})
        try:
            found = parse_items(get(ITEMS_URL.format(quote(query))).json(), tag_names)
        except Exception as e:  # noqa: BLE001
            errors.append(f"items batch {i // 100}: {type(e).__name__}")
            time.sleep(pause * 3)
            continue
        for appid, d in found.items():
            entry = state["pool"].get(str(appid))
            if entry:
                entry[1], entry[2] = d["reviews"], d["positive"]
            details[appid] = d
        time.sleep(pause / 3)
    state["pool"] = prune(state["pool"], today)

    # 3) 추적 게임(리뷰 TRACK_MIN개 이상): 상세 갱신 + 주별 리뷰
    tracked = {int(k): v for k, v in state["pool"].items() if (v[1] or 0) >= TRACK_MIN}
    games = {a: g for a, g in games.items() if a in tracked}
    for appid, (release, reviews, positive) in tracked.items():
        g = games.setdefault(appid, {})
        d = details.get(appid)
        if d:
            g.update({k: d[k] for k in ("name", "free", "price", "tags", "ea")})
            g["steam_release"] = d["release"] or release
        g.update({"release": release, "reviews": reviews, "positive": positive})
        if histogram_due(g, appid, today):
            try:
                w = parse_weeks(get(HISTOGRAM_URL.format(appid)).json())
                if w:
                    g.update(w)
                    g["launch"] = min(release, w["first_review"])
                g["weeks_checked"] = today
            except Exception as e:  # noqa: BLE001
                errors.append(f"histogram {appid}: {type(e).__name__}")
            time.sleep(pause)
        g.setdefault("launch", release)

    months = {m: n for m, n in sorted(state["months"].items()) if m >= (date.fromisoformat(today) - timedelta(days=WINDOW_DAYS)).isoformat()[:7]}
    state["months"] = months
    result = {
        "fetched": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "date": today,
        "released_by_month": months,
        "complete_from": state.get("backfilled_from"),
        "pool_size": len(state["pool"]),
        "games": {str(k): games[k] for k in sorted(games)},
        "errors": errors,
        "rules": {"window_days": WINDOW_DAYS, "track_min": TRACK_MIN, "keep_min": KEEP_MIN, "young_days": YOUNG_DAYS,
                  "sales_per_review": [20, 60]},
    }
    validate(result)
    save(POOL, state)
    save(OUT, result)
    return result


def validate(result):
    assert result["games"], "no tracked games"
    for k, g in result["games"].items():
        assert g.get("name"), f"{k} name"
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", g["release"]), f"{k} release"
        assert g["reviews"] >= TRACK_MIN, f"{k} reviews"
        assert all(n >= 0 for n in g.get("weeks") or []), f"{k} weeks"


if __name__ == "__main__":
    out = collect(backfill="--backfill" in sys.argv)
    print(f"tracked {len(out['games'])}, pool {out['pool_size']}, months {len(out['released_by_month'])}, errors {len(out['errors'])}")
    for e in out["errors"][:20]:
        print("  ", e)
