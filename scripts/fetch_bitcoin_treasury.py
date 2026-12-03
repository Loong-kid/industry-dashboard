"""Strategy's reported BTC holdings and El Salvador's disclosed on-chain reserve."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
from pathlib import Path
import re

from bs4 import BeautifulSoup
import requests

from fetch_bitcoin import SEC_HEADERS, get_sec
from fetch_bitcoin_onchain import OUT, SATOSHIS, document, fetch, refresh
from fetch_cpu_companies import load

ROOT = Path(__file__).resolve().parents[1]
STRATEGY_SEED = ROOT / "manual/bitcoin_strategy_holdings.json"
STRATEGY_CIK = 1050446
STRATEGY_ID = "strategy_btc_holdings"
SALVADOR_ID = "el_salvador_btc_reserve"
ONBTC = "https://bitcoin.gob.sv"
SALVADOR_WALLET = f"{ONBTC}/wallet/ONBTC"
SALVADOR_API = f"{ONBTC}/api/v1/wallet/ONBTC"
IMF = "https://www.elibrary.imf.org/view/journals/002/2026/258/article-A003-en.xml"
NEXT_DAY = dt.timedelta(days=1)


def normalized(text):
    return " ".join(text.split())


def sec_holdings(html, filed, url):
    """Take the aggregate holding column and its as-of date from the same table."""
    matches = {}
    soup = BeautifulSoup(html, "html.parser")
    for table in soup.find_all("table"):
        if not re.search(r"Aggregate\s+(?:BTC|Bitcoin)\s+Holdings", normalized(table.get_text(" ", strip=True)), re.I):
            continue
        rows = []
        for tr in table.find_all("tr", recursive=False) + table.select(":scope > tbody > tr"):
            cells = [normalized(td.get_text(" ", strip=True)) for td in tr.find_all(["td", "th"], recursive=False)]
            rows.append([value.removeprefix("$").strip() for value in cells if value and value != "$"])
        for index, labels in enumerate(rows):
            columns = [i for i, label in enumerate(labels) if re.fullmatch(
                r"Aggregate (?:BTC|Bitcoin) Holdings(?: \(\d+\))?", label, re.I)]
            if not columns:
                continue
            dates = re.findall(r"\bAs of ([A-Za-z]+ \d{1,2}, \d{4})\b", " ".join(
                cell for row in rows[:index] for cell in row), re.I)
            values = next((row for row in rows[index + 1:] if row), [])
            if len(columns) != 1 or len(set(dates)) != 1 or len(values) != len(labels):
                raise ValueError(f"Unrecognized Strategy holdings table: {url}")
            as_of = dt.datetime.strptime(dates[0], "%B %d, %Y").date().isoformat()
            holdings = int(values[columns[0]].replace(",", ""))
            if not "2020-08-11" <= as_of <= filed or not 0 < holdings <= 21_000_000:
                raise ValueError(f"Invalid Strategy holding date or amount: {url}")
            matches[as_of] = holdings
    if len(matches) > 1:
        raise ValueError(f"Multiple Strategy holding dates in the same filing: {url}")
    if matches:
        as_of, holdings = next(iter(matches.items()))
        return dict(date=filed, as_of=as_of, btc=holdings, url=url)
    return None


def daily_balances(points):
    """Keep documented holdings through the next observation on a daily time axis."""
    rows = []
    for index, (date, value) in enumerate(points):
        day = dt.date.fromisoformat(date)
        end = dt.date.fromisoformat(points[index + 1][0]) if index + 1 < len(points) else day + NEXT_DAY
        if day >= end:
            raise ValueError("BTC holding observations must be strictly chronological")
        while day < end:
            rows.append([day.isoformat(), value])
            day += NEXT_DAY
    return rows


def holdings_chart(doc, series, points):
    doc.update(unit="BTC", frequency="daily", series={series: daily_balances(points)}, default_series=[series],
               wide_card=True, compact_ticks=True, change_mode="none")
    return doc


def strategy(now, checked):
    seed = load(STRATEGY_SEED, {})
    previous = load(OUT / f"{STRATEGY_ID}.json", {})
    observations = {day: dict(date=day, btc=btc) for day, btc in seed["observations"]}
    observations.update({row["date"]: row for row in previous.get("filing_observations", [])})
    lower = max(observations)
    with requests.Session() as session:
        session.headers.update(SEC_HEADERS)
        issuer = get_sec(session, f"https://data.sec.gov/submissions/CIK{STRATEGY_CIK:010d}.json").json()
        if int(issuer["cik"]) != STRATEGY_CIK or "MSTR" not in issuer["tickers"]:
            raise ValueError("Unexpected SEC filer")
        filings = issuer["filings"]["recent"]
        for form, filed, accession, filename, items in reversed(list(zip(
                filings["form"], filings["filingDate"], filings["accessionNumber"],
                filings["primaryDocument"], filings["items"], strict=True))):
            if form not in {"8-K", "8-K/A"} or not lower <= filed <= now.date().isoformat():
                continue
            if not {"7.01", "8.01"}.intersection(items.split(",")):
                continue
            url = f"https://www.sec.gov/Archives/edgar/data/{STRATEGY_CIK}/{accession.replace('-', '')}/{filename}"
            if observations.get(filed, {}).get("url") == url:
                continue
            report = sec_holdings(get_sec(session, url).content, filed, url)
            if report:
                observations[filed] = report
    rows = [observations[day] for day in sorted(observations)]
    latest = rows[-1]
    if not latest.get("url"):
        raise ValueError("Latest Strategy observation needs a matching SEC filing")
    doc = document(STRATEGY_ID, "스트래티지(MSTR) · 비트코인 보유량", latest["date"], checked,
                   "SEC · 최신 보유량 공시", latest["url"], 8)
    doc.update(
        fetched_at=now.isoformat(timespec="seconds"),
        frequency_label="공시 기준 · BTC",
        description=f"최신 공시 보유 기준일 {latest['as_of']} · 공시일 {latest['date']}.",
        basis_details=[
            dict(label="집계 범위", value="옛 마이크로스트래티지와 자회사의 연결 기준 BTC 수량입니다."),
            dict(label="그래프", value="2020년 8월 첫 매입 발표부터 회사 원장과 SEC 공시의 총 보유량을 표시합니다. 다음 공개일 전까지 직전 공개 수량을 이어 표시합니다."),
        ],
        methodology_url=seed["source_url"], holding_date=latest["as_of"], latest_btc=latest["btc"],
        filing_observations=[row for row in rows if row.get("url")],
    )
    return [holdings_chart(doc, "공시 보유량", [(row["date"], row["btc"]) for row in rows])]


def wallet_history(wallet, now):
    changes = defaultdict(int)
    sync_times = []
    expected_sats = 0
    for address, entry in wallet.items():
        if address != entry["address"]:
            raise ValueError("ONBTC wallet address mismatch")
        sync = dt.datetime.fromtimestamp(entry["lastSync"] / 1000, dt.timezone.utc)
        sync_times.append(sync)
        stats = entry["stats"]
        balance = stats["funded_txo_sum"] - stats["spent_txo_sum"]
        seen = set()
        net = 0
        for tx in entry["transactions"]:
            if tx["height"] <= 0 or tx["txid"] in seen or type(tx["value"]) is not int:
                raise ValueError("ONBTC wallet contains an unconfirmed or duplicate entry")
            day = dt.datetime.fromtimestamp(tx["time"], dt.timezone.utc).date()
            if day > sync.date():
                raise ValueError("ONBTC transaction after snapshot date")
            seen.add(tx["txid"])
            net += tx["value"]
            # Signed values are net changes per address. Transfers inside the group cancel.
            changes[day] += tx["value"]
        if net != balance or net < 0 or len(seen) != stats["tx_count"]:
            raise ValueError("ONBTC address history does not reconcile with its confirmed balance")
        expected_sats += balance
    if (not changes or not expected_sats or max(sync_times) - min(sync_times) > dt.timedelta(hours=1)
            or not -dt.timedelta(minutes=10) <= now - min(sync_times) <= dt.timedelta(days=3)):
        raise ValueError("Incomplete, inconsistent, or stale ONBTC snapshot")
    balance = 0
    points = []
    for day, delta in sorted(changes.items()):
        balance += delta
        if balance < 0:
            raise ValueError("ONBTC historical balance cannot be negative")
        points.append((day.isoformat(), balance / SATOSHIS))
    as_of = max(sync_times)
    if points[-1][0] < as_of.date().isoformat():
        points.append((as_of.date().isoformat(), expected_sats / SATOSHIS))
    return points, as_of, expected_sats


def el_salvador(now, checked):
    wallet = fetch(SALVADOR_API).json()
    points, as_of, sats = wallet_history(wallet, now)
    doc = document(SALVADOR_ID, "엘살바도르 · 공개 준비금 지갑 잔액", as_of.date().isoformat(),
                   checked, "엘살바도르 국가비트코인청(ONBTC)", SALVADOR_WALLET, 4)
    doc.update(
        fetched_at=now.isoformat(timespec="seconds"), snapshot_time=as_of.isoformat(timespec="seconds"),
        balance_sats=sats, address_count=len(wallet), addresses=sorted(wallet),
        frequency_label="공개 주소 · UTC",
        description=f"국가비트코인청이 공개한 주소 {len(wallet)}개의 확인된 잔액 합계입니다. 지갑 기준 {as_of:%Y-%m-%d %H:%M} UTC.",
        basis_details=[
            dict(label="확인 잔액", value=f"{sats / SATOSHIS:,.8f} BTC"),
            dict(label="집계 범위", value="ONBTC가 공개한 주소만 포함합니다. IMF가 집계하는 공공부문 전체 보유량은 별도 범위입니다."),
            dict(label="그래프", value="현재 공개 주소 목록의 과거 입출금 순액을 UTC 날짜별로 합산합니다. 공개 주소 간 내부 이동은 상쇄되며, 잔액 증감에는 기부와 외부 지갑에서의 이전도 포함될 수 있습니다."),
        ],
        methodology_url=IMF,
    )
    return [holdings_chart(doc, "공개 준비금 지갑 잔액", points)]


def collect():
    now = dt.datetime.now(dt.timezone.utc)
    checked = now.astimezone(dt.timezone(dt.timedelta(hours=9))).date().isoformat()
    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks = [
            pool.submit(refresh, lambda: strategy(now, checked), (STRATEGY_ID,)),
            pool.submit(refresh, lambda: el_salvador(now, checked), (SALVADOR_ID,)),
        ]
        for task in tasks:
            task.result()


if __name__ == "__main__":
    collect()
