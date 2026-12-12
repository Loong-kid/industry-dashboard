"""Collect state housing prices, listings, permits, and metro supply-demand data."""

import argparse
import calendar
import csv
import json
import math
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import requests
from bs4 import BeautifulSoup

from fetch_us_housing import ROOT, SEOUL, ZILLOW, download, month_end

OUT = ROOT / "data" / "housing"
STATE_CODES = """
AL:Alabama|AK:Alaska|AZ:Arizona|AR:Arkansas|CA:California|CO:Colorado|
CT:Connecticut|DE:Delaware|DC:District of Columbia|FL:Florida|GA:Georgia|
HI:Hawaii|ID:Idaho|IL:Illinois|IN:Indiana|IA:Iowa|KS:Kansas|KY:Kentucky|
LA:Louisiana|ME:Maine|MD:Maryland|MA:Massachusetts|MI:Michigan|MN:Minnesota|
MS:Mississippi|MO:Missouri|MT:Montana|NE:Nebraska|NV:Nevada|
NH:New Hampshire|NJ:New Jersey|NM:New Mexico|NY:New York|
NC:North Carolina|ND:North Dakota|OH:Ohio|OK:Oklahoma|OR:Oregon|
PA:Pennsylvania|RI:Rhode Island|SC:South Carolina|SD:South Dakota|
TN:Tennessee|TX:Texas|UT:Utah|VT:Vermont|VA:Virginia|WA:Washington|
WV:West Virginia|WI:Wisconsin|WY:Wyoming
"""
STATES = dict(item.split(":", 1) for item in STATE_CODES.replace("\n", "").strip().split("|"))
NAME_CODES = {name: code for code, name in STATES.items()}
ZILLOW_SOURCE = "https://www.zillow.com/research/data/"
REALTOR_SOURCE = "https://www.realtor.com/research/data/"
REALTOR_STATE = (
    "https://econdata.s3-us-west-2.amazonaws.com/Reports/Core/"
    "RDC_Inventory_Core_Metrics_State_History.csv"
)
PERMITS_SOURCE = "https://www.census.gov/construction/bps/statemonthly.html"
PERMITS_BASE = "https://www2.census.gov/econ/bps/State/"
REDFIN_SOURCE = "https://www.redfin.com/news/data-center/buyers-sellers/"


def today_kst():
    return datetime.now(SEOUL).date()


def number(raw, multiplier=1):
    if raw is None or raw.strip() in ("", ".", "NA", "N/A"):
        return None
    value = float(raw.replace(",", "")) * multiplier
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"Unexpected value {raw!r}")
    return round(value, 2)


def wide_points(row):
    return sorted(
        (month_end(key), value)
        for key, raw in row.items()
        if key and re.fullmatch(r"\d{4}-\d{2}-\d{2}", key) and (value := number(raw)) is not None
    )


def state_zillow(path):
    series = {}
    for row in csv.DictReader(download(ZILLOW + path).splitlines()):
        code = NAME_CODES.get(row["RegionName"])
        if code:
            if code in series:
                raise ValueError(f"Duplicate Zillow state {code}")
            series[code] = wide_points(row)
    if series.keys() != STATES.keys() or any(len(points) < 120 for points in series.values()):
        raise ValueError(f"Incomplete Zillow state CSV ({len(series)} states)")
    return series


def collect_prices():
    paths = {
        "zhvi": "zhvi/State_zhvi_uc_sfr_tier_0.33_0.67_sm_sa_month.csv",
        "sales": "median_sale_price/State_median_sale_price_uc_sfrcondo_month.csv",
    }
    with ThreadPoolExecutor(max_workers=2) as pool:
        feeds = dict(zip(paths, pool.map(state_zillow, paths.values())))
    return {
        "name": "주별 주택 가격", "source": ZILLOW_SOURCE, "states": STATES,
        "updated": max(points[-1][0] for states in feeds.values() for points in states.values()),
        "series": feeds,
    }


def collect_inventory():
    series = {code: {} for code in STATES}
    fields = {
        "active_listing_count": 1, "new_listing_count": 1, "pending_listing_count": 1,
        "price_reduced_share": 100, "median_days_on_market": 1,
    }
    for row in csv.DictReader(download(REALTOR_STATE).splitlines()):
        code = row["state_id"]
        month = row["month_date_yyyymm"]
        if code not in STATES or not re.fullmatch(r"\d{6}", month):
            continue
        day = month_end(f"{month[:4]}-{month[4:]}-01")
        if day in series[code]:
            raise ValueError(f"Duplicate listings for {code} {day}")
        series[code][day] = [number(row[key], factor) for key, factor in fields.items()]
    if any(len(points) < 60 for points in series.values()):
        raise ValueError("Incomplete Realtor.com state CSV")
    return {
        "name": "주별 매물", "source": REALTOR_SOURCE, "states": STATES,
        "updated": max(max(points) for points in series.values()),
        "series": {code: [[day, *metrics] for day, metrics in sorted(points.items())]
                   for code, points in series.items()},
    }


def parse_permits(text, month):
    day = month_end(f"{month[:4]}-{month[4:]}-01")
    records = {}
    for row in csv.reader(text.splitlines()):
        if len(row) < 17 or row[0].strip() != month:
            continue
        code = NAME_CODES.get(row[4].strip())
        if code:
            if code in records:
                raise ValueError(f"Duplicate permits for {code} {month}")
            single, duplex, three_four, large = (int(row[index]) for index in (6, 9, 12, 15))
            if min(single, duplex, three_four, large) < 0:
                raise ValueError(f"Negative permit count for {code} {month}")
            records[code] = [day, single, duplex + three_four + large]
    if records.keys() != STATES.keys():
        raise ValueError(f"Incomplete Census permit file for {month} ({len(records)} states)")
    return records


def collect_permits(previous, backfill):
    listing = download(PERMITS_BASE)
    months = sorted({
        "20" + suffix for suffix in re.findall(r'href="st(\d{4})c\.txt"', listing, flags=re.IGNORECASE)
        if "1601" <= suffix <= today_kst().strftime("%y%m")
    })
    if not months:
        raise ValueError("No state-level Census observations found")
    older = previous.get("series", {})
    series = {code: {row[0]: row for row in older.get(code, [])} for code in STATES}
    existing = {day[:7].replace("-", "") for day in series["TX"]}
    refresh = [month for month in months if month in months[-6:] or ((backfill or not older) and month not in existing)]

    def fetch(month):
        return parse_permits(download(f"{PERMITS_BASE}st{month[2:]}c.txt"), month)

    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = {month: pool.submit(fetch, month) for month in refresh}
        successful = 0
        for month, job in futures.items():
            try:
                records = job.result()
            except (requests.RequestException, ValueError) as exc:
                print(f"::warning::Census {month}: {exc}", flush=True)
                continue
            successful += 1
            for code, row in records.items():
                series[code][row[0]] = row
    if not successful or any(not points for points in series.values()):
        raise ValueError("No complete Census permit update")
    return {
        "name": "주별 주택 건축허가", "source": PERMITS_SOURCE, "states": STATES,
        "updated": max(series["TX"]),
        "series": {code: [points[day] for day in sorted(points)] for code, points in series.items()},
    }


def collect_heat():
    path = "market_temp_index/Metro_market_temp_index_uc_sfrcondo_month.csv"
    regions = {}
    for row in csv.DictReader(download(ZILLOW + path).splitlines()):
        if row["RegionType"] != "msa":
            continue
        points = wide_points(row)
        if points:
            regions[row["RegionName"]] = points
    if len(regions) < 100:
        raise ValueError("Incomplete Zillow metro heat index")
    return {
        "name": "도시별 시장 강도", "source": ZILLOW_SOURCE,
        "updated": max(points[-1][0] for points in regions.values()), "series": regions,
    }


def parse_redfin_report(content):
    soup = BeautifulSoup(content, "html.parser")
    for table in soup.find_all("table"):
        text = table.get_text(" ", strip=True).lower()
        if "sellers outnumber buyers" not in text or "balance of power" not in text:
            continue
        records = {}
        for row in table.find_all("tr"):
            cells = [cell.get_text(" ", strip=True) for cell in row.find_all("td")]
            if len(cells) < 3 or not re.fullmatch(r"[-−+]?\d+(?:\.\d+)?%", cells[2]):
                continue
            metro = cells[0]
            gap = float(cells[2].replace("−", "-").rstrip("%"))
            record = {"gap": gap}
            if len(cells) == 5 and all(re.fullmatch(r"[\d,]+", item) for item in cells[3:]):
                record.update(buyers=int(cells[3].replace(",", "")), sellers=int(cells[4].replace(",", "")))
            records[metro] = record
        if 40 <= len(records) <= 55:
            return records
    raise ValueError("Redfin report has no complete metro table")


def collect_redfin(previous):
    target = today_kst().replace(day=1) - timedelta(days=1)
    month = target.strftime("%Y-%m")
    reports = previous.get("reports", {})
    if month in reports or today_kst().day < 5:
        return None
    url = f"https://www.redfin.com/news/buyers-vs-sellers-{calendar.month_name[target.month].lower()}-{target.year}/"
    reports[month] = {"source": url, "metros": parse_redfin_report(download(url))}
    return {
        "name": "도시별 매도자 초과율", "source": REDFIN_SOURCE, "updated": target.isoformat(),
        "stale_days": 45, "reports": reports,
    }


def update(name, fetch):
    path = OUT / f"{name}.json"
    previous = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    doc = fetch(previous)
    if not doc:
        return False
    if doc["updated"] < previous.get("updated", "") or doc["updated"][:7] > today_kst().strftime("%Y-%m"):
        raise ValueError(f"Unexpected release month {doc['updated']}")
    doc["fetched"] = today_kst().isoformat()
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    temp.replace(path)
    print(f"{name}: {doc['updated']}", flush=True)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backfill", action="store_true", help="Check all available Census files since 2016")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    sources = {
        "prices": lambda _: collect_prices(),
        "inventory": lambda _: collect_inventory(),
        "permits": lambda prior: collect_permits(prior, args.backfill),
        "metro_heat": lambda _: collect_heat(),
        "metro_balance": collect_redfin,
    }
    healthy = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {name: pool.submit(update, name, fetch) for name, fetch in sources.items()}
        for name, job in futures.items():
            try:
                healthy += job.result()
            except (requests.RequestException, ValueError, KeyError, csv.Error) as exc:
                print(f"::warning::US housing {name}: {exc}; retained the previous file", flush=True)
    if not healthy:
        raise SystemExit("No regional housing sources updated")


if __name__ == "__main__":
    main()
