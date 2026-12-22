"""Daily KRX low-PBR publications and completed quotes for the capital market dashboard."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import re
import time
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
import requests

from fetch_cpu_companies import load, save

ROOT = Path(__file__).resolve().parents[1]
WATCHLIST = ROOT / "manual/capital_market_holdings.json"
OUT = ROOT / "data/capital_market/watchlist.json"
SUCCESSION = OUT.with_name("succession.json")
KIND = "https://kind.krx.co.kr/valueup/lowpbr.do"
KIND_PAGE = KIND + "?method=valueupLowpbrMain"
STOCK = "https://m.stock.naver.com/api/stock"
CHART = "https://fchart.stock.naver.com/sise.nhn"
POLLING = "https://polling.finance.naver.com/api/realtime"
KST = ZoneInfo("Asia/Seoul")
EVENT_BASE = date(2026, 12, 2)  # Closing price before the committee kickoff.
MARKETS = {"유가": "KOSPI", "유가증권": "KOSPI", "코스닥": "KOSDAQ"}
NAVER_MARKETS = {"KS": "KOSPI", "KQ": "KOSDAQ"}
CODE = re.compile(r"[0-9][0-9A-Z]{5}")
EXPECTED_ERRORS = (requests.RequestException, ValueError, KeyError, TypeError, ET.ParseError)


def fetch(url, **params):
    for attempt in range(2):
        try:
            response = requests.get(url, params=params, headers={"User-Agent": "Mozilla/5.0"}, timeout=(8, 16))
            response.raise_for_status()
            return response
        except requests.RequestException:
            if attempt:
                raise
            time.sleep(0.6)


def parse_kind(html):
    table = BeautifulSoup(html, "html.parser").select_one("table.bbs_tb")
    header = [cell.get_text(strip=True) for cell in table.select("th")] if table else []
    if header != ["번호", "시장구분", "종목코드", "회사명", "공표일자", "PBR", "GICS업종", "PBR기준일", "결산월"]:
        raise ValueError("Unrecognized KIND low-PBR export")
    items = []
    for tr in table.select("tr"):
        cells = [cell.get_text(strip=True) for cell in tr.find_all("td", recursive=False)]
        if not cells:
            continue
        _, market, code, name, published, pbr, sector, basis, _ = cells
        if not CODE.fullmatch(code) or not name or not sector or date.fromisoformat(basis) > date.fromisoformat(published):
            raise ValueError("Invalid company in KIND low-PBR export")
        pbr = float(pbr)
        if not 0 < pbr < float("inf"):
            raise ValueError("Invalid official PBR")
        items.append({"code": code, "name": name, "market": MARKETS[market], "sector": sector,
                      "published": published, "pbr": pbr, "basis": basis})
    if not items or len(items) >= 3000:
        raise ValueError("KIND export is empty or truncated")
    latest = max(row["published"] for row in items)
    rows = [row for row in items if row["published"] == latest]
    if len(rows) != len({row["code"] for row in rows}):
        raise ValueError("Duplicate companies in a KIND publication")
    return latest, rows


def official_list(previous):
    try:
        response = fetch(KIND, method="valueupLowpbrSub", forward="valueupLowpbr_down", pageIndex=1, currentPageSize=3000)
        response.encoding = "cp949"  # KIND e-Excel response
        published, rows = parse_kind(response.text)
        if published < previous.get("published", ""):
            raise ValueError("KIND reverted to an older publication")
        return {"published": published, "rows": rows, "retained": False}
    except EXPECTED_ERRORS as error:
        if not previous.get("rows"):
            raise
        print("KIND retained the last verified list:", error, flush=True)
        return {**previous, "retained": True}


def allowed_date(now):
    local = now.astimezone(KST)
    return local.date() if local.hour >= 18 else local.date() - timedelta(days=1)


def closing_prices(xml, code, limit, *, index=False):
    root = ET.fromstring(xml)
    chart = root.find("chartdata")
    if chart is None or chart.get("symbol") != code or chart.get("timeframe") != "day":
        raise ValueError("Invalid Naver daily chart identity")
    prices = {}
    for entry in chart.findall("item"):
        day, _, _, _, close, volume = entry.attrib["data"].split("|")
        day = date.fromisoformat(day)
        close = float(close)
        if day <= limit and 0 < close < float("inf") and (index or int(volume) > 0):
            prices[day] = close
    if not prices:
        raise ValueError("No completed trading closes")
    return prices


def fetch_prices(code, limit, *, index=False):
    # Keep loading the pre-kickoff close so corporate actions are applied on the same price basis.
    count = max(65, (limit - EVENT_BASE).days + 14)
    response = fetch(CHART, symbol=code, timeframe="day", count=count, requestType=0)
    return closing_prices(response.text, code, limit, index=index)


def quote_stats(prices, sessions):
    latest = max(prices)
    last = prices[latest]
    position = sessions.index(latest) if latest in sessions else None

    def return_from(day):
        return round(100 * (last / prices[day] - 1), 2) if day in prices else None

    return {
        "date": latest.isoformat(), "close": last,
        "day_pct": return_from(sessions[position - 1]) if position is not None and position >= 1 else None,
        "month_pct": return_from(sessions[position - 20]) if position is not None and position >= 20 else None,
        "event_pct": return_from(EVENT_BASE) if latest > EVENT_BASE else None,
    }


def naver_facts(data, code):
    if data["itemCode"] != code or data["stockEndType"] != "stock":
        raise ValueError("Naver did not return the expected listed stock")
    facts = {item["code"]: item for item in data["totalInfos"]}
    values = {}
    for key in ("bps", "eps"):
        item = facts.get(key, {})
        amount = str(item.get("value", "")).replace(",", "").removesuffix("원").strip()
        month = re.fullmatch(r"(\d{4})\.(0[1-9]|1[0-2])\.?", item.get("valueDesc") or "")
        values[key] = int(amount) if re.fullmatch(r"-?\d+", amount) and month else None
        values[f"{key}_month"] = f"{month[1]}-{month[2]}" if month else None
    return values


def session_day(moment):
    """Trading day a time belongs to: a run delayed past midnight still sees the previous day's closing snapshot."""
    return (moment.astimezone(KST) - timedelta(hours=8)).date().isoformat()


def listed_shares(codes, asof):
    counts = {}
    for start in range(0, len(codes), 80):
        batch = codes[start:start + 80]
        try:
            data = fetch(POLLING, query="SERVICE_ITEM:" + ",".join(batch)).json()
            result = data["result"]
            if data["resultCode"] != "success" or session_day(datetime.fromtimestamp(result["time"] / 1000, KST)) != asof:
                raise ValueError("Naver listed-share snapshot has the wrong date")
            for area in result["areas"]:
                if area["name"] != "SERVICE_ITEM":
                    continue
                for stock in area["datas"]:
                    count = stock.get("countOfListedStock")
                    if stock["cd"] in batch and type(count) is int and count > 0:
                        counts[stock["cd"]] = count
        except EXPECTED_ERRORS as error:
            print(f"Listed shares unavailable for batch starting with {batch[0]}: {error}", flush=True)
    return counts


def stock_quote(code, meta, limit, sessions, old, shares_by_code, shares_asof):
    try:
        facts = naver_facts(fetch(f"{STOCK}/{code}/integration").json(), code)
        market = meta.get("market")
        if not market:
            basic = fetch(f"{STOCK}/{code}/basic").json()
            if basic["itemCode"] != code:
                raise ValueError("Naver quote identity mismatch")
            market = NAVER_MARKETS[basic["stockExchangeType"]["code"]]
        stats = quote_stats(fetch_prices(code, limit), sessions[market])
        previous_quote = old.get("quote") or {}
        if stats["date"] < previous_quote.get("date", ""):
            raise ValueError("Regressed trading date")
        bps, bps_month = facts["bps"], facts["bps_month"]
        if bps_month and bps_month > limit.strftime("%Y-%m"):
            raise ValueError("Invalid future BPS report period")
        if facts["eps_month"] and facts["eps_month"] > stats["date"][:7]:
            facts.update(eps=None, eps_month=None)
        eps = facts["eps"]
        pbr = round(stats["close"] / bps, 6) if bps is not None and bps > 0 else None
        per = round(stats["close"] / eps, 6) if eps is not None and eps > 0 else None
        shares = shares_by_code.get(code) if stats["date"] == shares_asof else None
        if shares is None and stats["date"] == previous_quote.get("date"):
            shares = previous_quote.get("listed_shares")
        market_cap = round(stats["close"] * shares) if shares else None
        return {"market": market, "quote": {**stats, **facts, "pbr": pbr, "per": per, "listed_shares": shares,
                                            "market_cap_krw": market_cap},
                "retained": False}
    except EXPECTED_ERRORS as error:
        print(f"{code} retained the last available quote: {error}", flush=True)
        return {"market": meta.get("market") or old.get("market"),
                "quote": old.get("quote"), "retained": bool(old.get("quote"))}


def collect(now, previous):
    limit = allowed_date(now)
    official = official_list(previous.get("official", {}))
    stocks = {row["code"]: {"name": row["name"], "market": row["market"], "krx": row}
              for row in official["rows"]}
    for category, items in load(WATCHLIST, {}).items():
        for code, name in items.items():
            if not CODE.fullmatch(code) or "holding" in stocks.get(code, {}):
                raise ValueError(f"Invalid holding-company registry entry: {code}")
            stocks.setdefault(code, {"name": name})["holding"] = category
    succession = load(SUCCESSION, {})
    for row in succession["rows"] + succession["governance_watch"]["rows"]:
        code, market = row["code"], row["market"]
        if not CODE.fullmatch(code) or market not in NAVER_MARKETS.values():
            raise ValueError(f"Invalid succession watchlist entry: {code}")
        stocks.setdefault(code, {"name": row["name"]}).setdefault("market", market)

    index_prices = {index: fetch_prices(index, limit, index=True) for index in ("KOSPI", "KOSDAQ")}
    sessions = {index: sorted(prices) for index, prices in index_prices.items()}
    benchmarks = {index: quote_stats(prices, sessions[index]) for index, prices in index_prices.items()}
    last_close = max(row["date"] for row in benchmarks.values())
    if last_close < previous.get("updated", "") or (limit - date.fromisoformat(last_close)).days > 7:
        raise ValueError("Reference index feed is stale or regressed")
    old_rows = {row["code"]: row for row in previous.get("rows", [])}
    asof = now.astimezone(KST).date().isoformat()
    shares_asof = session_day(now)
    shares = listed_shares(sorted(stocks), shares_asof) if last_close == shares_asof else {}

    def build(item):
        code, meta = item
        old = old_rows.get(code, {})
        result = stock_quote(code, meta, limit, sessions, old, shares, shares_asof)
        return {"code": code, **meta, **result}

    with ThreadPoolExecutor(max_workers=8) as pool:
        rows = list(pool.map(build, sorted(stocks.items())))
    if sum(bool(row["quote"] and not row["retained"]) for row in rows) < 0.8 * len(rows):
        raise ValueError("Fewer than 80% of quotes were verified. The last snapshot is preserved.")
    return {
        "id": OUT.stem, "name": "자본시장활성화 TF 시세", "updated": last_close,
        "fetched": asof, "fetched_at": now.isoformat(), "stale_days": 5,
        "source": "네이버페이 증권 · 한국거래소 KIND", "source_url": KIND_PAGE,
        "event_base": EVENT_BASE.isoformat(), "benchmarks": benchmarks, "official": official, "rows": rows,
    }


if __name__ == "__main__":
    snapshot = collect(datetime.now(timezone.utc), load(OUT, {}))
    save(OUT, snapshot)
    print(f"{snapshot['updated']}: {len(snapshot['rows'])} companies / {len(snapshot['official']['rows'])} KIND companies")
