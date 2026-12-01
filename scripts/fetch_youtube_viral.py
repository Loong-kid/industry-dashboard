"""유튜브 바이럴 관측: 화제가 된 Steam 게임이 출시 전후 유튜브에서 어떻게 퍼졌고, 판매(주별 리뷰)와 어떻게 이어졌나.

- YouTube Data API v3 (키: 환경변수 YOUTUBE_API_KEY, CI Secret 같은 이름). 키·키가 든 URL·오류 본문은 저장·출력하지 않는다.
  - search.list (100단위): 출시 30일 전 ~ 출시 120일 뒤 게임 분류 영상 중 조회수 상위 50개
  - videos.list / channels.list (50개당 1단위): 조회수·업로드 시각·채널 구독자 수
- Steam 상점 리뷰 이력 (store appreviewhistogram, 키 없음): 출시일(첫 리뷰 날)과 주별 신규 리뷰 = 판매 대리
  - 출시 2년 이내 게임만 주 단위로 오고, 그보다 오래된 게임은 월 단위다(rollup 표시).

대상: 바이럴 게임 등록부 전부(youtube_viral.json) + 남은 할당량으로 최근 1년 신작 리뷰 상위 120개(youtube_recent.json,
영상 목록은 번호만 저장하고 통계는 매번 다시 받는다 — 50개당 1단위라 싸다).
검색 창은 출시 기준으로 고정이라 한 번만 검색한다. 창이 아직 열려 있는(출시 150일 이내) 게임만 7일마다 다시 검색한다.
YouTube API 정책상 저장한 통계는 30일 안에 새로 받아야 하므로 25일마다 videos/channels만 다시 조회한다(검색 없음).
조회수는 '지금까지 누적' 값이다. 출시 직후 그 주의 조회수가 아니다.

사용: $env:YOUTUBE_API_KEY=... ; python scripts/fetch_youtube_viral.py
"""
import json
import os
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "games" / "youtube_viral.json"
YT = "https://www.googleapis.com/youtube/v3"
HISTOGRAM_URL = "https://store.steampowered.com/appreviewhistogram/{}?l=english&review_score_preference=0"
BEFORE_DAYS, AFTER_DAYS = 30, 120
OPEN_DAYS = 150            # 출시 후 이 기간 안이면 검색 창이 아직 열려 있다고 보고 다시 검색
RESEARCH_DAYS = 7
REFRESH_STATS_DAYS = 25    # YouTube API 정책: 저장한 통계는 30일 안에 갱신
BIG_CHANNEL = 1_000_000
SHORT_SECONDS = 180        # 3분 이하 = 쇼츠 추정(API에 쇼츠 구분 값이 없음)
QUOTA_LIMIT = 8_000        # 하루 무료 10,000단위 중 여유를 남긴다

REGISTRY = ROOT / "manual" / "games" / "viral_games.json"
RECENT_OUT = ROOT / "data" / "games" / "youtube_recent.json"
RECENT_TOP = 120          # 최근 1년 신작 중 리뷰 많은 순 상위 몇 개까지 유튜브를 붙일지


def load_games(path=None):
    """바이럴 게임 등록부(manual/games/viral_games.json)에서 (앱 번호, 검색어, 제목 일치어). 일치어는 소문자·기호 제거 후 비교."""
    games = json.loads((path or REGISTRY).read_text(encoding="utf-8"))["games"]
    return [(g["appid"], g["query"], [norm(t) for t in g["match"]]) for g in games]


class ApiError(Exception):
    """상태 코드만 담는다(키가 든 URL·응답 본문을 남기지 않기 위해)."""


class Quota:
    def __init__(self, limit=QUOTA_LIMIT):
        self.used, self.limit = 0, limit

    def spend(self, units):
        if self.used + units > self.limit:
            raise ApiError("local quota guard")
        self.used += units


def yt(path, params, key, quota, units):
    quota.spend(units)
    try:
        r = requests.get(f"{YT}/{path}", params={**params, "key": key}, timeout=35)
    except requests.RequestException as e:
        raise ApiError(type(e).__name__) from None
    if r.status_code != 200:
        reason = ""
        try:
            reason = r.json()["error"]["errors"][0]["reason"]
        except Exception:  # noqa: BLE001
            pass
        raise ApiError(f"HTTP {r.status_code} {reason}".strip())
    return r.json()


def parse_duration(text):
    """ISO 8601 영상 길이(PT1H2M3S) → 초"""
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", text or "")
    if not m:
        return None
    d, h, mi, se = (int(x or 0) for x in m.groups())
    return ((d * 24 + h) * 60 + mi) * 60 + se


def norm(text):
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def matches(title, terms):
    t = norm(title)
    return any(term in t for term in terms)


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d")


def parse_histogram(payload):
    """출시일(첫 리뷰 묶음 날짜)·묶음 단위·[[날짜, 신규 리뷰]]"""
    r = payload.get("results") or {}
    rows = [[iso(x["date"]), (x.get("recommendations_up") or 0) + (x.get("recommendations_down") or 0)] for x in r.get("rollups") or []]
    if not rows:
        raise ValueError("empty histogram")
    return {"launch": iso(r["start_date"]) if r.get("start_date") else rows[0][0], "rollup": r.get("rollup_type") or "", "rows": rows}


def day_offset(published, launch):
    return (date.fromisoformat(published[:10]) - date.fromisoformat(launch)).days


def is_short(v):
    return v.get("seconds") is not None and v["seconds"] <= SHORT_SECONDS


def summarize(game, videos, reviews):
    """화면·분석용 요약. videos는 제목 일치 영상만."""
    launch = reviews["launch"]
    for v in videos:
        v["day"] = day_offset(v["published"], launch)
    videos.sort(key=lambda v: -(v.get("views") or 0))
    big = sorted((v for v in videos if (v.get("subs") or 0) >= BIG_CHANNEL), key=lambda v: v["published"])
    weekly = reviews["rollup"] == "week"
    peak = max(reviews["rows"], key=lambda r: r[1])
    by_week = {}
    for v in videos:
        w = v["day"] // 7
        by_week.setdefault(w, [0, 0])
        by_week[w][0] += 1
        by_week[w][1] += v.get("views") or 0
    return {
        "launch": launch,
        "review_rollup": reviews["rollup"],
        "review_rows": reviews["rows"],
        "review_peak": {"date": peak[0], "day": day_offset(peak[0], launch), "reviews": peak[1], "weekly": weekly},
        "videos_matched": len(videos),
        "views_total": sum(v.get("views") or 0 for v in videos),
        "views_short": sum(v.get("views") or 0 for v in videos if is_short(v)),
        "videos_short": sum(1 for v in videos if is_short(v)),
        "views_pre_launch": sum(v.get("views") or 0 for v in videos if v["day"] < 0),
        "first_video_day": min((v["day"] for v in videos), default=None),
        "first_big": ({k: big[0][k] for k in ("id", "title", "channel", "subs", "views", "published", "day")} if big else None),
        "big_channels": len({v["channel_id"] for v in big}),
        "by_week": [[w, *by_week[w]] for w in sorted(by_week)],
        "top": [{k: v.get(k) for k in ("id", "title", "channel", "channel_id", "subs", "views", "published", "day", "seconds")} for v in videos[:15]],
    }


def search_videos(key, quota, query, launch):
    start = datetime.fromisoformat(launch).replace(tzinfo=timezone.utc) - timedelta(days=BEFORE_DAYS)
    end = datetime.fromisoformat(launch).replace(tzinfo=timezone.utc) + timedelta(days=AFTER_DAYS)
    data = yt("search", {"part": "id", "type": "video", "videoCategoryId": "20", "order": "viewCount", "maxResults": 50, "q": query,
                         "publishedAfter": start.strftime("%Y-%m-%dT%H:%M:%SZ"), "publishedBefore": end.strftime("%Y-%m-%dT%H:%M:%SZ")}, key, quota, 100)
    return [i["id"]["videoId"] for i in data.get("items") or [] if i.get("id", {}).get("videoId")]


def video_details(key, quota, ids):
    out = []
    for i in range(0, len(ids), 50):
        data = yt("videos", {"part": "snippet,statistics,contentDetails", "id": ",".join(ids[i:i + 50]), "maxResults": 50}, key, quota, 1)
        for v in data.get("items") or []:
            s, st = v.get("snippet") or {}, v.get("statistics") or {}
            out.append({"id": v["id"], "title": s.get("title", ""), "channel": s.get("channelTitle", ""), "channel_id": s.get("channelId", ""),
                        "published": s.get("publishedAt", ""), "views": int(st["viewCount"]) if st.get("viewCount") else None,
                        "seconds": parse_duration((v.get("contentDetails") or {}).get("duration"))})
    return out


def channel_subs(key, quota, ids):
    subs = {}
    ids = sorted({i for i in ids if i})
    for i in range(0, len(ids), 50):
        data = yt("channels", {"part": "statistics", "id": ",".join(ids[i:i + 50]), "maxResults": 50}, key, quota, 1)
        for c in data.get("items") or []:
            st = c.get("statistics") or {}
            subs[c["id"]] = None if st.get("hiddenSubscriberCount") else int(st.get("subscriberCount") or 0)
    return subs


def recent_targets(today, skip, path=None, top=None):
    """최근 1년 신작(steam_recent.json) 중 리뷰 많은 순 상위 RECENT_TOP개. 등록부 게임은 빼고,
    제목 일치어가 너무 짧은(영문 이름이 4글자 미만·비라틴 이름) 게임은 엉뚱한 영상이 잡혀 뺀다."""
    path = path or ROOT / "data" / "games" / "steam_recent.json"
    if not path.exists():
        return []
    games = json.loads(path.read_text(encoding="utf-8")).get("games") or {}
    out = []
    for k, g in sorted(games.items(), key=lambda kv: -(kv[1].get("reviews") or 0)):
        appid, name = int(k), g.get("name") or ""
        main = re.split(r"\s[-–:]\s|:\s", name)[0]
        terms = sorted({t for t in (norm(name), norm(main)) if len(t) >= 4})
        if appid in skip or not terms or not g.get("weeks") or not g.get("week0"):
            continue
        start = date.fromisoformat(g["week0"])
        rows = [[(start + timedelta(days=7 * i)).isoformat(), n] for i, n in enumerate(g["weeks"])]
        reviews = {"launch": g.get("first_review") or g["week0"], "rollup": "week", "rows": rows}
        out.append((appid, f"{main} game", terms, reviews, name))
        if len(out) >= (top or RECENT_TOP):
            break
    return out


def run_games(targets, games, today, key, quota, pause, errors, slim):
    """targets: [(앱 번호, 검색어, 일치어, 리뷰 이력 또는 None, 이름)]. slim이면 영상 목록을 저장하지 않고(번호만) 매번 통계를 다시 받는다."""
    for appid, query, terms, reviews, name in targets:
        g = games.get(appid) or {}
        if reviews is None:
            try:
                reviews = parse_histogram(requests.get(HISTOGRAM_URL.format(appid), timeout=35,
                                                       headers={"User-Agent": "IndustryDashboard/1.0 (public game statistics)"}).json())
            except Exception as e:  # noqa: BLE001
                errors.append(f"histogram {appid}: {type(e).__name__}")
                continue
        launch = reviews["launch"]
        age = (date.fromisoformat(today) - date.fromisoformat(launch)).days
        searched = g.get("searched")
        need_search = not searched or (age <= OPEN_DAYS and (date.fromisoformat(today) - date.fromisoformat(searched)).days >= RESEARCH_DAYS)
        need_stats = slim or need_search or not g.get("stats_checked") or (date.fromisoformat(today) - date.fromisoformat(g["stats_checked"])).days >= REFRESH_STATS_DAYS
        if slim and not need_search and searched and g.get("stats_checked") == today:
            need_stats = False
        vids = None if slim else g.get("videos")
        try:
            ids = g.get("video_ids") or []
            if need_search:
                ids = search_videos(key, quota, query, launch)
                g["searched"] = today
            if need_stats:
                vids = [v for v in video_details(key, quota, ids) if matches(v["title"], terms)]
                subs = channel_subs(key, quota, [v["channel_id"] for v in vids])
                for v in vids:
                    v["subs"] = subs.get(v["channel_id"])
                g["stats_checked"] = today
                if not slim:
                    g["videos"] = vids
            g["video_ids"] = ids
        except ApiError as e:
            errors.append(f"youtube {appid}: {e}")
            if "quota" in str(e):
                return False
            continue
        if vids is not None:
            summary = summarize(g, [dict(v) for v in vids], reviews)
            if slim:
                summary.pop("review_rows", None)
                summary["top"] = summary["top"][:5]
            g.update({"name": name or g.get("name") or query, "query": query, **summary})
            games[appid] = g
        time.sleep(pause)
    return True


def write(path, result):
    validate(result)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    tmp.replace(path)


def collect(today=None, key=None, quota=None, pause=0.3, recent=True):
    """등록부 게임(youtube_viral.json) 먼저, 남은 할당량으로 최근 신작 상위(youtube_recent.json)."""
    today = today or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    key = key or os.environ.get("YOUTUBE_API_KEY", "").strip()
    if not key:
        print("YOUTUBE_API_KEY missing - keeping previous data")
        return None
    quota = quota or Quota()
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    games = {int(k): v for k, v in (old.get("games") or {}).items()}
    errors = []
    names = {}
    trends = ROOT / "data" / "games" / "steam_trends.json"
    if trends.exists():
        names = {int(k): v.get("name") for k, v in json.loads(trends.read_text(encoding="utf-8")).get("apps", {}).items()}
    registry = load_games()
    ok = run_games([(a, q, t, None, names.get(a)) for a, q, t in registry], games, today, key, quota, pause, errors, slim=False)
    rules = {"window_days": [-BEFORE_DAYS, AFTER_DAYS], "big_channel": BIG_CHANNEL, "max_videos": 50}
    result = {"fetched": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "quota_used": quota.used, "errors": errors,
              "rules": rules, "games": {str(k): games[k] for k in sorted(games)}}
    write(OUT, result)
    if recent and ok:
        old_r = json.loads(RECENT_OUT.read_text(encoding="utf-8")) if RECENT_OUT.exists() else {}
        rgames = {int(k): v for k, v in (old_r.get("games") or {}).items()}
        targets = recent_targets(today, {a for a, _, _ in registry})
        keep = {t[0] for t in targets}
        rerrors = []
        run_games(targets, rgames, today, key, quota, pause, rerrors, slim=True)
        rgames = {a: g for a, g in rgames.items() if a in keep}
        write(RECENT_OUT, {"fetched": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "quota_used": quota.used,
                           "errors": rerrors, "rules": {**rules, "top": RECENT_TOP}, "games": {str(k): rgames[k] for k in sorted(rgames)}})
        result["recent"] = len(rgames)
        result["errors"] = errors + rerrors
    result["quota_used"] = quota.used
    return result


def validate(result):
    text = json.dumps(result)
    assert "AIza" not in text and "key=" not in text, "API key leaked into output"
    for g in result["games"].values():
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", g["launch"])
        for v in g.get("top") or []:
            assert v["views"] is None or v["views"] >= 0


if __name__ == "__main__":
    out = collect()
    if out:
        print(f"games {len(out['games'])}, recent {out.get('recent', 0)}, quota used {out['quota_used']}, errors {len(out['errors'])}")
        for e in out["errors"][:20]:
            print("  ", e)
    sys.exit(0)
