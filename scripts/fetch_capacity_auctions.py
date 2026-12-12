"""Collect published capacity auctions, including original prices and date provenance."""

import argparse
import calendar
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from io import BytesIO
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup
from openpyxl import load_workbook
from pypdf import PdfReader

OUT = Path(__file__).resolve().parents[1] / "data/power/capacity_auctions.json"
PJM = "https://www.pjm.com/markets-and-operations/rpm"
PJM_FILES = "https://www.pjm.com/-/media/DotCom/markets-ops/rpm/rpm-auction-info/"
PJM_HISTORY = PJM_FILES + "rpm-auctions-resource-clearing-price-summary.xlsx"
PJM_SCHEDULE = PJM_FILES + "rpm-auction-schedule.xlsx"
PJM_OUTLOOK = PJM_FILES + "2029-2030/2029-2030-planning-period-parameters-for-base-residual-auction-report.pdf"
MISO = "https://www.misoenergy.org/planning/resource-adequacy2/resource-adequacy/"
MISO_INDEX = "https://www.misoenergy.org/api/find/Optics_Models_Find_RemoteHostedContentItem/_search"
NYISO = "https://icappublic.nyiso.com"
NY_SPOT = NYISO + "/ucap/public/auc_view_spot_selection.do"
ISO_NE = "https://www.iso-ne.com/about/key-stats/markets"
ISO_NE_REFORM = "https://www.iso-ne.com/committees/key-projects/capacity-auction-reforms-key-project/"
ET = ZoneInfo("America/New_York")

# Historical publication dates from first-posted results, not the archived file modification date.
PJM_DATES = {
    (2014, "BRA"): ("2011-05-02", "", "2011-05-13"),
    (2015, "BRA"): ("2012-05-07", "", "2012-05-18"),
    (2016, "BRA"): ("2013-05-13", "", "2013-05-24"),
    (2017, "BRA"): ("2014-05-12", "", "2014-05-23"),
    (2018, "BRA"): ("2015-08-10", "", "2015-08-21"),
    (2019, "BRA"): ("2016-05-11", "", "2016-05-24"),
    (2020, "BRA"): ("2017-05-10", "", "2017-05-23"),
    (2021, "BRA"): ("2018-05-10", "", "2018-05-23"),
    (2022, "BRA"): ("2021-05-19", "2021-05-25", "2021-06-02"),
    (2023, "BRA"): ("2022-06-08", "2022-06-14", "2022-06-21"),
    (2024, "BRA"): ("2022-12-07", "2022-12-13", "2023-02-27"),
    (2025, "BRA"): ("2024-07-17", "2024-07-23", "2024-07-30"),
    (2026, "BRA"): ("2025-07-09", "2025-07-15", "2025-07-22"),
    (2027, "BRA"): ("2025-12-04", "2025-12-10", "2025-12-17"),
    (2028, "BRA"): ("2026-06-30", "2026-07-07", "2026-07-14"),
    (2024, "3IA"): ("", "", "2024-06-06"),
    (2025, "3IA"): ("", "", "2025-03-11"),
    (2026, "3IA"): ("", "", "2026-03-09"),
}
PJM_PARAMETERS = {
    2026: (329.17, None),
    2027: (333.44, None),
    2028: (325.00, 175.00),
    2029: (337.83, 181.91),
}
MISO_SOURCES = {
    2023: ("2023-05-19", "https://www.misoenergy.org/meet-miso/media-center/2023/new-approach-to-planning-resource-auction-delivers-positive-results/"),
    2024: ("2024-04-25", "https://cdn.misoenergy.org/20240625%20Markets%20Committee%20of%20the%20BOD%20Item%2006%20IMM%20Quarterly%20Report634894.pdf#page=12"),
    2025: ("2025-04-28", "https://cdn.misoenergy.org/2025%20PRA%20Results%20Posting%2020250529_Corrections694160.pdf"),
    2026: ("2026-04-28", "https://cdn.misoenergy.org/2026%20PRA%20Results%20Posting%2020260522%20-%20Corrections754715.pdf"),
}
MISO_SEASONS = ("Summer", "Fall", "Winter", "Spring")
ISO_NE_ANNOUNCED = {
    9: "2015-02-04", 10: "2016-02-11", 11: "2017-02-28", 12: "2018-02-28",
    13: "2019-02-06", 14: "2020-02-05", 15: "2021-02-11", 16: "2022-03-09",
    17: "2023-03-10", 18: "2024-02-09",
}


def request(url, *, data=None, body=None, headers=None):
    for attempt in range(3):
        try:
            method = "POST" if data is not None or body is not None else "GET"
            response = requests.request(method, url, data=data, json=body, headers=headers, timeout=(7, 20))
            response.raise_for_status()
            return response
        except requests.RequestException:
            if attempt == 2:
                raise
            time.sleep(attempt + 1)


def page(url):
    return BeautifulSoup(request(url).content, "html.parser")


def workbook(url):
    return load_workbook(BytesIO(request(url).content), read_only=True, data_only=True)


def value(raw):
    if raw is None or isinstance(raw, bool):
        return None
    try:
        return round(float(str(raw).strip().replace("$", "").replace(",", "")), 3)
    except ValueError:
        return None


def annual(year, kind, **fields):
    return {"id": f"{year}-{kind}", "kind": kind, "delivery": f"{year}/{str(year + 1)[-2:]}",
            "start": f"{year}-06-01", "end": f"{year + 1}-05-31", **fields}


def sort_events(events):
    return sorted(events, key=lambda item: (item["start"], item["kind"]))


def parse_pjm_history(rows):
    labels = []
    events = {}
    priority = {"CP": 0, "ANNUAL": 1, "*": 2, "BASE GEN": 3}
    year = None
    for row in rows:
        kind = str(row[0] or "").strip()
        if row[2] == "RTO":
            labels = [str(x or "").strip() for x in row]
        elif (match := re.fullmatch(r"DY\s*(\d{2})/\d{2}", kind)):
            year = int(match[1]) + 2000
        elif year and labels and kind in {"BRA", "1IA", "2IA", "3IA"}:
            product = str(row[1] or "").strip().upper()
            key = (year, kind)
            if "CANCEL" in product.upper():
                events[key] = annual(year, kind, status="cancelled", prices={}, source=PJM_HISTORY)
            elif (rank := priority.get(product)) is not None and value(row[2]) is not None:
                if key in events and events[key]["status"] == "published" and priority[events[key]["product"]] <= rank:
                    continue
                prices = {label: n for label, raw in zip(labels[2:], row[2:]) if label and (n := value(raw)) is not None}
                events[key] = annual(year, kind, status="published", prices=prices, product=product, source=PJM_HISTORY)
    if len([1 for _, kind in events if kind == "BRA"]) < 22:
        raise ValueError("PJM historical workbook returned fewer than 22 BRAs")
    return events


def pjm_docs(soup):
    docs = {}
    for heading in soup.select(".accordion h4"):
        label = heading.get_text(strip=True)
        if not re.fullmatch(r"20\d{2}/20\d{2}", label):
            continue
        year = int(label[:4])
        for row in heading.parent.select("tr"):
            title = row.get_text(" ", strip=True)
            match = re.match(r"Base Residual Auction|([123])(?:st|nd|rd) Incremental Auction", title)
            if not match:
                continue
            kind = f"{match[1]}IA" if match[1] else "BRA"
            links = {a.get_text(" ", strip=True): urljoin(PJM, a["href"]) for a in reversed(row.select("a[href]"))}
            report = links.get("Report PDF")
            results = links.get("Results XLS")
            # The date column can be the time of a revision. Use it for the file, not the first release.
            dates = re.findall(r"(?<![\d.])(\d{1,2}\.\d{1,2}\.20\d{2})(?![\d.])", title)
            if results or report and re.search(r"-(?:bra|[123]ia)-(?:results-)?report\.", report):
                docs[(year, kind)] = (results, report, datetime.strptime(dates[0], "%m.%d.%Y").date().isoformat() if dates else None)
    return docs


def pjm_schedule(book):
    dates = {}
    stages = {"Auction window opens": "open", "Auction window closes": "close", "Auction results posted": "scheduled"}
    for sheet in book:
        for row in sheet.values:
            if len(row) < 6 or not isinstance(row[5], datetime):
                continue
            dy, code, group, action = row[:4]
            if group != "Auction" or action not in stages or not re.fullmatch(r"20\d{2}/20\d{2}", str(dy)):
                continue
            match = re.fullmatch(r"([123])(?:st|nd|rd) IA", str(code))
            kind = "BRA" if code == "BRA" else f"{match[1]}IA" if match else None
            if kind:
                dates.setdefault((int(dy[:4]), kind), {})[stages[action]] = row[5].date().isoformat()
    return dates


def pjm_results(url, kind):
    book = workbook(url)
    group = "" if kind == "BRA" else kind[0]
    sheet = next((s for s in book if "resource clearing results" in s.title.lower()
                  and (s.title.startswith("BRA") if not group else s.title.startswith(group))), None)
    if sheet is None:
        return {}
    prices = {}
    header = False
    for row in sheet.values:
        if "LDA" in row and any("Resource Clearing Price" in str(raw) for raw in row):
            header = True
            zone_index = row.index("LDA")
            price_index = next(i for i, raw in enumerate(row) if "Resource Clearing Price" in str(raw))
            continue
        if header:
            zone = row[zone_index]
            if not zone and prices:
                break
            if zone and (amount := value(row[price_index])) is not None:
                prices[str(zone).strip()] = amount
    return prices


def pjm_pdf_result(report):
    prices = {}
    metrics = {}
    pattern = re.compile(r"^(.+?)\s+([\d,.]+)\s+([\d,.]+)\s+\$[\d,.]+\s+\$[\d,.]+\s+\$([\d,.]+)\s*$", re.M)
    for pdf_page in PdfReader(BytesIO(request(report).content)).pages:
        text = pdf_page.extract_text()
        if "Associated Prices by LDA" in text:
            for match in pattern.finditer(text):
                zone = match[1].strip()
                prices[zone] = value(match[4])
                if zone == "RTO":
                    metrics["mw"] = value(match[3])
        if (match := re.search(r"([\d,.]+) MW UCAP below\s+the RTO Reliability Requirement", text)):
            metrics["shortfall"] = value(match[1])
    return prices, metrics


def collect_pjm(previous, today):
    events = parse_pjm_history(workbook(PJM_HISTORY).active.values)
    dates = pjm_schedule(workbook(PJM_SCHEDULE))
    docs = pjm_docs(page(PJM))
    for old in previous:
        key = (int(old["start"][:4]), old["kind"])
        if key in events:
            # Preserve previously verified timing and metrics when a workbook is subsequently amended.
            present = events[key]
            present.update({field: old[field] for field in ("open", "close", "scheduled", "published", "mw", "shortfall", "scenario") if field in old})
        elif old["status"] == "published":
            events[key] = old
    for key, metadata in dates.items():
        events.setdefault(key, annual(*key, status="scheduled", prices={}, source=PJM_SCHEDULE)).update(metadata)
    for key, (xls, report, revision) in docs.items():
        if key not in events or events[key]["status"] == "scheduled":
            # The combined workbook can lag a new auction.
            prices = pjm_results(xls, key[1]) if xls else {}
            metrics = {}
            if report and key[0] >= 2029 and key[1] == "BRA":
                pdf_prices, metrics = pjm_pdf_result(report)
                if "RTO" not in prices:
                    prices = pdf_prices
            if "RTO" in prices:
                event = events.setdefault(key, annual(*key, prices={}, status="scheduled", source=report or xls))
                event.update(prices=prices, status="published")
                event.update(metrics)
                if revision and revision <= today.isoformat():
                    event["published"] = event.get("scheduled") or revision
        if key in events and events[key]["status"] == "published":
            event = events[key]
            event["source"] = report or xls
            if xls:
                event["workbook"] = xls
            if not event.get("published") and event.get("scheduled", "9999") <= today.isoformat():
                event["published"] = event["scheduled"]
    for key, (opened, closed, announced) in PJM_DATES.items():
        if key in events and events[key]["status"] == "published":
            events[key].update({name: val for name, val in zip(("open", "close", "published"), (opened, closed, announced)) if val})
    events[(2024, "BRA")]["revised"] = "2024-06-18"
    for year, (cap, floor) in PJM_PARAMETERS.items():
        if (year, "BRA") in events:
            events[(year, "BRA")].update(cap=cap, floor=floor)
    events[(2028, "BRA")].update(mw=138317.8, shortfall=6831.3, scenario=554.72)
    events[(2027, "BRA")].update(mw=134478.1, shortfall=6516.0)
    events[(2026, "BRA")].update(mw=134205.3)
    events[(2025, "BRA")].update(mw=135684.0)
    return sort_events(events.values())


def seasonal_miso(year, season, published, source, prices, **fields):
    offset, month = {"Summer": (0, 6), "Fall": (0, 9), "Winter": (0, 12), "Spring": (1, 3)}[season]
    first = date(year + offset, month, 1)
    end_year, end_month = divmod(first.year * 12 + month + 1, 12)
    end_month += 1
    last = date(end_year, end_month, calendar.monthrange(end_year, end_month)[1])
    return annual(year, season, published=published, source=source, prices=prices, status="published", **fields) | {
        "start": first.isoformat(), "end": last.isoformat(),
    }


def parse_miso_pdf(payload, year, published, source):
    events = []
    for pdf_page in PdfReader(BytesIO(payload)).pages:
        content = pdf_page.extract_text()
        title = re.search(r"\b(Summer|Fall|Winter|Spring) 20\d{2}(?:/\d{2})? PRA Results by Zone", content)
        price_line = re.search(r"ACP \(\$/MW-Day\)\s+([^\n]+)", content)
        if not title or not price_line:
            continue
        prices = re.findall(r"\$?([\d,]+\.\d{2})", price_line[1])[:10]
        if len(prices) != 10:
            raise ValueError(f"Unexpected MISO Zone table in {source}")
        events.append(seasonal_miso(year, title[1], published, source, {f"Z{i + 1}": value(price) for i, price in enumerate(prices)}))
    if {row["kind"] for row in events} != set(MISO_SEASONS) or len(events) != 4:
        raise ValueError(f"MISO seasonal PDF missing four unique tables: {source}")
    return events


def miso_result_index():
    # This is the public document navigator's PRA filter.
    field = "planningdoctype"
    body = {
        "sort": [{"FileName": {"order": "desc"}}, {"Name": "asc"}, "_score"],
        "filter": {"and": [{"not": {"exists": {"field": "planningyear"}}}]},
        "query": {"filtered": {
            "filter": {"and": [
                {"query": {"term": {"planningarea": "RA"}}},
                {"exists": {"field": "Properties." + field}},
                {"or": [{"query": {"term": {key: "PRA Document"}}} for key in (field, "Properties." + field)]},
            ]},
            "query": {"query_string": {"query": '"PRA Results Posting"'}},
        }},
        "from": 0, "size": 40,
    }
    hits = request(MISO_INDEX, body=body, headers={"Referer": MISO}).json()["hits"]["hits"]
    latest = {}
    for hit in hits:
        row = hit["_source"]
        url = row["SearchHitUrl$$string"]
        match = re.match(r"(20\d{2}) PRA Results Posting", row["Name$$string"], re.I)
        if not match or urlsplit(url).hostname != "cdn.misoenergy.org" or not url.endswith(".pdf"):
            continue
        created = datetime.fromisoformat(row["Created$$date"].replace("Z", "+00:00")).astimezone(ET).date().isoformat()
        revision = row["SearchUpdateDate$$date"][:10]
        year = int(match[1])
        if year not in latest or revision > latest[year][2]:
            latest[year] = (created, quote(url, safe="/:%-_.~"), revision)
    return latest


def collect_miso(previous, today):
    events = {event["id"]: event for event in previous}
    history = {
        2023: ((10, 15, 2, 10), {"Fall": {"Z9": 59.21}, "Winter": {"Z9": 18.88}}),
        2024: ((30, 15, 0.75, 34.10), {"Fall": {"Z5": 719.81}, "Spring": {"Z5": 719.81}}),
    }
    for year, (prices, overrides) in history.items():
        published, source = MISO_SOURCES[year]
        for season, price in zip(MISO_SEASONS, prices):
            row = seasonal_miso(year, season, published, source, {f"Z{i}": price for i in range(1, 11)} | overrides.get(season, {}))
            events[row["id"]] = row
    listings = miso_result_index()
    for year in (2025, 2026):
        published, source = MISO_SOURCES[year]
        listings.setdefault(year, (published, source, ""))
    for year, (published, source, revised) in listings.items():
        if not 2025 <= year <= today.year or published > today.isoformat():
            continue
        old = events.get(f"{year}-Summer", {})
        if old.get("source") == source and old.get("revised") == revised:
            continue
        for row in parse_miso_pdf(request(source).content, year, old.get("published", published), source):
            events[row["id"]] = row | {"revised": revised}
    return sort_events(events.values())


def parse_nyiso(html, month):
    soup = BeautifulSoup(html, "html.parser")
    match = re.search(r"Posted Date:\s*(\d{2}/\d{2}/\d{4}\s+\d{1,2}:\d{2}\s+[AP]M)", soup.get_text(" ", strip=True), re.I)
    if not match:
        return None
    published = datetime.strptime(match[1], "%m/%d/%Y %I:%M %p").replace(tzinfo=ET)
    table = next((t for t in soup.find_all("table")
                  if not t.find("table") and "Price ($/kW-M)" in t.get_text(" ", strip=True)), None)
    if table is None or month not in table.get_text(" ", strip=True)[:24]:
        raise ValueError(f"Unexpected NYISO result for {month}")
    regions = {"G-J Locality": "G-J", "LI": "LI", "NYC": "NYC", "NYCA": "NYCA", "ROS": "ROS", "Rest of State": "ROS"}
    prices = {}
    region = None
    for row in table.find_all("tr"):
        cells = [c.get_text(" ", strip=True) for c in row.find_all(["th", "td"], recursive=False)]
        if len(cells) == 1:
            region = regions.get(cells[0])
        elif region and len(cells) == 2 and cells[0] == "Price ($/kW-M)" and (price := value(cells[1])) is not None:
            prices[region] = price
    if not {"NYC", "LI"} <= prices.keys() or not {"NYCA", "ROS"} & prices.keys():
        raise ValueError(f"NYISO result missing regional prices for {month}: {prices.keys()}")
    dt = datetime.strptime(month, "%m/%Y").date()
    end = dt.replace(day=calendar.monthrange(dt.year, dt.month)[1])
    return {"id": dt.isoformat()[:7], "kind": "Spot", "delivery": dt.isoformat()[:7], "start": dt.isoformat(),
            "end": end.isoformat(), "published": published.date().isoformat(), "published_at": published.isoformat(),
            "status": "published", "prices": prices, "source": NY_SPOT}


def collect_nyiso(previous, today, start_year):
    headers = {"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"}
    seasons = request(NYISO + "/ucap/rest/seasons/public", headers=headers).json()["rows"]
    events = {event["id"]: event for event in previous}
    pending = []
    last = (today.replace(day=1) + timedelta(days=40)).isoformat()[:7]
    revisit = (today.replace(day=1) - timedelta(days=65)).isoformat()[:7]
    for season in seasons:
        first = datetime.strptime(season["startDate"][:10], "%m/%d/%Y").date()
        for offset in range(6):
            year, index = divmod(first.year * 12 + first.month - 1 + offset, 12)
            month = f"{year}-{index + 1:02}"
            if year >= start_year and month <= last and (month not in events or month >= revisit):
                pending.append((season["id"], f"{index + 1:02}/{year}", month))

    def read(task):
        season, month, key = task
        response = request(NYISO + "/ucap/public/auc_view_spot_detail.do",
                           data={"seasonId": str(season), "display": "Display", "month": month},
                           headers={"Referer": NY_SPOT})
        return key, parse_nyiso(response.content, month)

    with ThreadPoolExecutor(max_workers=3) as pool:
        for key, result in pool.map(read, sorted(pending, key=lambda row: row[2], reverse=True)):
            if result and result["published"] <= today.isoformat():
                events[key] = result
    if not events or max(events) < today.replace(day=1).isoformat()[:7]:
        raise ValueError("NYISO did not return the current delivery month")
    return sort_events(events.values())


def collect_iso_ne():
    events = []
    for row in page(ISO_NE).select("table tr"):
        cells = [c.get_text(" ", strip=True) for c in row.find_all(["th", "td"], recursive=False)]
        if len(cells) != 5 or not (match := re.search(r"FCA\s+(\d+)\s+in\s+(20\d{2}).*?(20\d{2})/20\d{2}", cells[0], re.S)):
            continue
        number, auction_year, year = map(int, match.groups())
        raw = cells[4]
        prices = {name: value(price) for name, price in re.findall(r"(ROP|NNE|SENE|NEMA/Boston):\s*\$([\d.]+)", raw)}
        matches = re.findall(r"\$([\d.]+)", raw)
        if "ROP" not in prices and matches:
            prices["ROP"] = value(matches[1] if number == 8 else matches[0])
        if number == 8:
            prices["New"] = value(matches[0])
        if number == 9:
            prices.update({"SEMA/RI 신규": value(matches[1]), "SEMA/RI 기존": value(matches[2])})
        event = annual(year, "FCA", prices=prices, auction_year=auction_year,
                       status="published", source=ISO_NE, mw=value(cells[1]))
        if number in ISO_NE_ANNOUNCED:
            event["published"] = ISO_NE_ANNOUNCED[number]
        if number == 18:
            event.update(open="2024-02-05", close="2024-02-05")
        events.append(event)
    if len(events) < 18:
        raise ValueError("ISO New England summary returned fewer than 18 FCAs")
    return sort_events(events)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nyiso-start", type=int, default=2014)
    args = parser.parse_args()
    today = datetime.now(ET).date()
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"markets": {}, "last_checked": {}}
    markets = old["markets"].copy()
    checked = old["last_checked"].copy()
    collectors = {
        "PJM": lambda: collect_pjm(markets.get("PJM", []), today),
        "MISO": lambda: collect_miso(markets.get("MISO", []), today),
        "NYISO": lambda: collect_nyiso(markets.get("NYISO", []), today, args.nyiso_start),
        "ISO-NE": collect_iso_ne,
    }
    failed = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        pending = {market: pool.submit(run) for market, run in collectors.items()}
        for market, task in pending.items():
            try:
                markets[market] = task.result()
                checked[market] = today.isoformat()
                print(f"{market}: {len(markets[market])} records", flush=True)
            except Exception as exc:
                failed.append(market)
                print(f"{market}: {exc}", file=sys.stderr, flush=True)
    if not markets:
        raise RuntimeError("No auction data collected")
    doc = {"markets": markets, "last_checked": checked, "links": {
        "PJM": PJM, "PJM-schedule": PJM_SCHEDULE, "PJM-next": PJM_OUTLOOK,
        "MISO": MISO, "NYISO": NY_SPOT, "ISO-NE": ISO_NE, "ISO-NE-reform": ISO_NE_REFORM,
    }}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    tmp.replace(OUT)
    if failed:
        raise SystemExit(f"Collection failed for {', '.join(failed)}; preserved available histories")


if __name__ == "__main__":
    main()
