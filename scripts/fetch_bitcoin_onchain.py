"""Bitcoin daily supply and mining metrics, plus weekly public address snapshots."""
import datetime as dt
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re
from statistics import mean

from bs4 import BeautifulSoup
import requests

from fetch_cpu_companies import load, save

OUT = Path(__file__).resolve().parents[1] / "data/bitcoin"
COIN_METRICS = "https://community-api.coinmetrics.io/v4/timeseries/asset-metrics"
METRICS_DOC = "https://docs.coinmetrics.io/network-data/network-data-overview"
MEMPOOL = "https://mempool.space"
DISTRIBUTION_URL = "https://chainquery.com/reports/distribution"
RICH_LIST_URL = "https://chainquery.com/lists/rich-list"
SATOSHIS = 100_000_000
HALVING_INTERVAL = 210_000
TARGET_BLOCK_SECONDS = 600
MAX_DISPLAY_BTC = 21_000_000
START = "2024-04-19"
RICH_LIMIT = 100


def subsidy_sats(height):
    return (50 * SATOSHIS) >> (height // HALVING_INTERVAL)


def scheduled_sats(height):
    """Total allowed block subsidies through height, including the genesis block."""
    total = 0
    for start in range(0, height + 1, HALVING_INTERVAL):
        subsidy = subsidy_sats(start)
        if not subsidy:
            break
        total += min(HALVING_INTERVAL, height - start + 1) * subsidy
    return total


TOTAL_SUBSIDY_SATS = scheduled_sats(33 * HALVING_INTERVAL)


def fetch(url, **params):
    response = requests.get(url, params=params, timeout=25)
    response.raise_for_status()
    return response


def day_rows(payload, now):
    rows = []
    for raw in payload["data"]:
        timestamp = dt.datetime.fromisoformat(raw["time"].replace("Z", "+00:00"))
        day = timestamp.date()
        if day >= now.date():
            continue
        supply = Decimal(raw["SplyCur"])
        blocks = int(raw["BlkCnt"])
        hashrate = Decimal(raw["HashRate"]) / 10**9  # GH/s to EH/s
        if (raw["asset"] != "btc" or timestamp != dt.datetime.combine(day, dt.time(), dt.timezone.utc)
                or not 0 < supply <= MAX_DISPLAY_BTC or blocks <= 0 or hashrate <= 0):
            raise ValueError("Invalid BTC daily observation")
        rows.append((day, supply, blocks, hashrate))
    rows.sort()
    if len(rows) < 8 or any((b[0] - a[0]).days != 1 for a, b in zip(rows, rows[1:])):
        raise ValueError("Missing or duplicate BTC daily observations")
    if (now.date() - rows[-1][0]).days > 3:
        raise ValueError("BTC daily metrics older than three days")
    return rows


def document(identifier, name, updated, fetched, source, source_url, stale_days):
    return dict(id=identifier, name=name, updated=updated, fetched=fetched, source=source,
                source_url=source_url, stale_days=stale_days)


def network_docs(rows, tip, now):
    height = int(tip["height"])
    tip_time = dt.datetime.fromtimestamp(tip["timestamp"], dt.timezone.utc)
    block_id = tip["id"]
    if (height <= 0 or not re.fullmatch(r"[0-9a-f]{64}", block_id)
            or not -dt.timedelta(hours=2) <= now - tip_time <= dt.timedelta(days=2)):
        raise ValueError("Invalid or stale BTC block tip")
    fetched = now.astimezone(dt.timezone(dt.timedelta(hours=9))).date().isoformat()
    updated = rows[-1][0].isoformat()
    _, supply, _, _ = rows[-1]
    subsidy = subsidy_sats(height)
    halving_height = (height // HALVING_INTERVAL + 1) * HALVING_INTERVAL
    avg_blocks = mean(r[2] for r in rows[-7:])
    net_issued = (supply - rows[-8][1]) / 7
    # Project the date at the protocol's target block spacing.
    halving_date = (tip_time + dt.timedelta(seconds=(halving_height - height) * TARGET_BLOCK_SECONDS)).date()
    summary = document("onchain_summary", "발행·채굴 현황", updated, fetched, "Coin Metrics", METRICS_DOC, 3)
    summary.update(
        fetched_at=now.isoformat(timespec="seconds"),
        cap_btc=MAX_DISPLAY_BTC, supply_btc=float(supply), issued_pct=round(float(supply / MAX_DISPLAY_BTC * 100), 6),
        remaining_subsidy_btc=(TOTAL_SUBSIDY_SATS - scheduled_sats(height)) / SATOSHIS,
        recent_btc_per_day=round(float(net_issued), 3), target_btc_per_day=subsidy * 144 / SATOSHIS,
        recent_block_minutes=round(1440 / avg_blocks, 3), recent_hashrate_ehs=round(float(mean(r[3] for r in rows[-7:])), 3),
        subsidy_btc=subsidy / SATOSHIS, next_subsidy_btc=subsidy_sats(halving_height) / SATOSHIS,
        tip_height=height, tip_time=tip_time.isoformat(), tip_url=f"{MEMPOOL}/block/{block_id}",
        halving_height=halving_height, halving_date=halving_date.isoformat(),
    )
    issuance = [[b[0].isoformat(), round(float(b[1] - a[1]), 3)] for a, b in zip(rows, rows[1:])]
    issuance_mean = [[d.isoformat(), round(float((v - rows[i - 7][1]) / 7), 3)]
                     for i, (d, v, _, _) in enumerate(rows) if i >= 7]
    specs = [
        ("onchain_supply", "발행 한도 대비 누적 발행률", "%", "SplyCur ÷ 2,100만 BTC. UTC 일별 마감 기준입니다.",
         {"누적 발행률": [[d.isoformat(), round(float(v / MAX_DISPLAY_BTC * 100), 5)] for d, v, _, _ in rows]}),
        ("onchain_issuance", "신규 발행 속도", "BTC/일", "일별 공급량의 순증가분입니다. 거래 수수료는 기존 BTC의 이전으로 신규 발행량에 포함되지 않습니다.",
         {"일별 순발행": issuance, "7일 평균": issuance_mean}),
        ("onchain_hashrate", "네트워크 해시레이트", "EH/s", "블록 수와 난이도를 바탕으로 추정한 일평균 연산량입니다. 1 EH/s는 초당 10¹⁸회입니다.",
         {"일평균 해시레이트": [[d.isoformat(), round(float(h), 2)] for d, _, _, h in rows]}),
    ]
    docs = [summary]
    for identifier, name, unit, description, series in specs:
        doc = document(identifier, name, updated, fetched, "Coin Metrics Community Data", METRICS_DOC, 3)
        doc.update(unit=unit, description=description, frequency="daily", frequency_label="일별 · UTC",
                   series=series, default_series=list(series), compact_ticks=True, span_gaps=False)
        if identifier == "onchain_supply":
            doc["change_mode"] = "none"
        docs.append(doc)
    return docs


def network(now):
    payload = fetch(COIN_METRICS, assets="btc", metrics="SplyCur,BlkCnt,HashRate", frequency="1d",
                    start_time=START, page_size=10000).json()
    if payload.get("next_page_url"):
        raise ValueError("Coin Metrics response unexpectedly paginated")
    rows = day_rows(payload, now)
    tip = fetch(f"{MEMPOOL}/api/blocks").json()[0]
    return network_docs(rows, tip, now)


def snapshot_day(value, now):
    day = dt.date.fromisoformat(value)
    if not 0 <= (now.date() - day).days <= 10:
        raise ValueError(f"Invalid or stale weekly snapshot: {day}")
    return day.isoformat()


def distribution(html, now):
    soup = BeautifulSoup(html, "html.parser")
    stamp = next(p for p in soup.select("main p") if p.get_text(strip=True).startswith("Snapshot from"))
    date, height = [code.get_text(strip=True) for code in stamp.select("code")[:2]]
    rows = []
    for tr in soup.select("table tr.dist-row"):
        cells = [cell.get_text(" ", strip=True).replace(",", "") for cell in tr.find_all("td", recursive=False)]
        bounds = re.fullmatch(r"[\[(]([\d.e-]+)\s+\u2014\s+([\d.e-]+)\)", cells[0])
        lo, hi = (Decimal(v) for v in bounds.groups())
        addresses, btc = int(cells[1]), int(cells[3].removesuffix(" BTC"))
        if not 0 <= lo < hi or addresses < 0 or btc < 0:
            raise ValueError("Invalid BTC distribution bin")
        rows.append(dict(lower=float(lo), upper=float(hi), addresses=addresses, btc=btc))
    rows.sort(key=lambda r: r["lower"])
    total_addresses = sum(row["addresses"] for row in rows)
    total_btc = sum(row["btc"] for row in rows)
    if (not rows or rows[0]["lower"] != 0 or any(a["upper"] != b["lower"] for a, b in zip(rows, rows[1:]))
            or not 10**6 < total_addresses or not 18_000_000 < total_btc <= MAX_DISPLAY_BTC):
        raise ValueError("Incomplete or overlapping BTC distribution bins")
    doc = document("address_distribution", "주소 잔액 분포", snapshot_day(date, now), now.date().isoformat(),
                   "ChainQuery", DISTRIBUTION_URL, 10)
    doc.update(height=int(height.replace(",", "")), total_addresses=total_addresses, total_btc=total_btc, rows=rows)
    return [doc]


def rich_list(html, now):
    soup = BeautifulSoup(html, "html.parser")
    label = next(p for p in soup.select("main p") if p.get_text(strip=True).lower() == "snapshot taken")
    date = label.find_next_sibling("p").get_text(strip=True)
    rows = []
    seen = set()
    for tr in soup.select("tr[data-rich-search]")[:RICH_LIMIT]:
        rank, address, label, _, balance = [td.get_text(" ", strip=True) for td in tr.find_all("td", recursive=False)]
        rank, balance = int(rank), int(balance.replace(",", ""))
        if (rank != len(rows) + 1 or not re.fullmatch(r"(?:[13][a-km-zA-HJ-NP-Z1-9]{25,34}|bc1[0-9a-z]{11,71})", address)
                or address in seen or not 0 < balance <= (rows[-1]["btc"] if rows else MAX_DISPLAY_BTC)):
            raise ValueError("Invalid BTC rich list row")
        seen.add(address)
        rows.append(dict(rank=rank, address=address, btc=balance, label="" if label == "\u2014" else label))
    if len(rows) != RICH_LIMIT:
        raise ValueError("Incomplete BTC rich list")
    doc = document("whale_addresses", "대형 주소", snapshot_day(date, now), now.date().isoformat(),
                   "ChainQuery", RICH_LIST_URL, 10)
    doc["rows"] = rows
    return [doc]


def refresh(builder, expected):
    previous = {key: load(OUT / f"{key}.json", {}) for key in expected}
    try:
        docs = builder()
        for doc in docs:
            old = previous[doc["id"]]
            if doc["updated"] < old.get("updated", "") or doc.get("tip_height", 0) < old.get("tip_height", 0):
                raise ValueError("Source regressed to an older snapshot")
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError, AttributeError,
            StopIteration, InvalidOperation) as error:
        if not all(previous.values()):
            raise RuntimeError(f"{expected[0]}: no publishable BTC snapshot") from error
        print(expected[0], "retained previous snapshot:", error, flush=True)
        return
    for doc in docs:
        save(OUT / f"{doc['id']}.json", doc)
        print(doc["id"], doc["updated"], flush=True)


def collect():
    now = dt.datetime.now(dt.timezone.utc)
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = [
            pool.submit(refresh, lambda: network(now),
                        ("onchain_summary", "onchain_supply", "onchain_issuance", "onchain_hashrate")),
            pool.submit(refresh, lambda: distribution(fetch(DISTRIBUTION_URL).content, now), ("address_distribution",)),
            pool.submit(refresh, lambda: rich_list(fetch(RICH_LIST_URL).content, now), ("whale_addresses",)),
        ]
        for job in jobs:
            job.result()


if __name__ == "__main__":
    collect()
