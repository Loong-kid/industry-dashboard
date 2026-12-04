"""Circle circulation, reserve earnings and quarterly operating-profit inputs."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import re
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from fetch_bitcoin import SEC_HEADERS, get_sec
from fetch_bitcoin_onchain import OUT, document, fetch, refresh
from fetch_cpu_companies import load

CIK = 1876042
CIRCLE_USDC = "https://api.circle.com/v1/stablecoins"
TRANSPARENCY = "https://www.circle.com/transparency"
USDXX = "https://www.blackrock.com/cash/en-us/products/329365/circle-reserve-fund"
LATEST_FINANCE = "circle_operating_bridge"
FIRST_QUARTER = "2025-03-31"
AMOUNTS = {
    "reserve": r"reserve income", "other_revenue": r"other revenue",
    "total_revenue": r"total revenue and reserve income",
    "distribution": r"distribution and transaction costs", "other_direct": r"other costs",
    "direct_costs": r"total distribution, transaction and other costs",
    "opex": r"total operating expenses",
    "operating": r"operating (?:income|loss)(?: \((?:income|loss)\))? from continuing operations",
}
KPIS = {
    "usdc_end": r"usdc in circulation, end of period",
    "usdc_avg": r"usdc in circulation, average of period|average usdc in circulation",
    "reserve_rate": r"reserve return rate",
    "on_platform": r"usdc on platform, end of period",
}
QUARTER_DOCS = (
    "circle_usdc_quarterly", "circle_reserve_rate", "circle_revenue_mix", "circle_cost_mix",
    "circle_operating_bridge", "circle_retained_margins",
)
NOTES = {
    "2025-06-30": "2025년 2분기에는 IPO 관련 주식보상 비용이 반영됐습니다.",
    "2026-09-30": "2026년 3분기 기타매출에는 ARC 토큰 사전판매 수익 181.8백만 달러가 포함됩니다.",
}


def normalized(text):
    return " ".join(text.replace("\u200b", "").split())


def numeric_cells(cells):
    values = []
    for cell in cells:
        token = cell.replace(" ", "").replace(",", "").replace("$", "").removesuffix("%")
        if token in {"—", "–", "-"}:
            values.append(0)
        elif re.fullmatch(r"-?\d+(?:\.\d+)?", token):
            values.append(float(token) if "." in token else int(token))
        elif re.fullmatch(r"\(\d+(?:\.\d+)?\)", token):
            values.append(-float(token[1:-1]) if "." in token else -int(token[1:-1]))
    return values


def row_values(table, fields):
    found = {}
    for row in table.select("tr"):
        cells = [normalized(cell.get_text(" ", strip=True))
                 for cell in row.find_all(["td", "th"], recursive=False)]
        if not cells:
            continue
        label = re.sub(r"\s*\(\s*\d+\s*\)$", "", cells[0]).lower()
        for key, pattern in fields.items():
            if re.fullmatch(pattern, label):
                found[key] = numeric_cells(cells[1:])
    return found


def financial_filing(html):
    soup = BeautifulSoup(html, "html.parser")
    kpis = finance = None
    for table in soup.select("table"):
        text = normalized(table.get_text(" ", strip=True)).lower()
        if kpis is None and "key operating" in text and "reserve return rate" in text:
            rows = row_values(table, KPIS)
            if set(rows) == set(KPIS) and all(len(v) >= 2 for v in rows.values()):
                kpis = rows
        if finance is None and "per share information" in text and "total operating expenses" in text:
            rows = row_values(table, AMOUNTS)
            if set(rows) == set(AMOUNTS) and all(len(v) >= 2 for v in rows.values()):
                finance = rows
        if kpis and finance:
            return dict(kpis=kpis, finance=finance)
    raise ValueError("Circle filing did not contain the KPI and GAAP income tables")


def fiscal_fourth_kpis(html, year):
    text = normalized(BeautifulSoup(html, "html.parser").get_text(" ", strip=True))
    found = re.search(rf"Key Operating Indicators\s+Q4\s+{year}\b(.{{1,1600}}?)\bUSDC on Platform", text, re.I)
    if not found:
        raise ValueError(f"Q4 {year} USDC operating indicators not found")
    avg = re.search(r"USDC in Circulation, average of period\s*\$\s*([\d.]+)", found[1], re.I)
    rate = re.search(r"Reserve Return Rate\s*([\d.]+)\s*%", found[1], re.I)
    if not avg or not rate or "in billions" not in found[1].lower():
        raise ValueError(f"Unrecognized Q4 {year} operating indicator units")
    return dict(usdc_avg=round(float(avg[1]) * 1000), reserve_rate=float(rate[1]))


def filing_url(accession, filename):
    return f"https://www.sec.gov/Archives/edgar/data/{CIK}/{accession.replace('-', '')}/{filename}"


def fourth_release(session, filings, year_end):
    last_day = date.fromisoformat(year_end)
    deadline = (last_day + timedelta(days=105)).isoformat()
    for filing in filings:
        if filing["form"] != "8-K" or "2.02" not in filing["items"].split(","):
            continue
        if not year_end < filing["filingDate"] <= deadline:
            continue
        cover = filing_url(filing["accessionNumber"], filing["primaryDocument"])
        main = BeautifulSoup(get_sec(session, cover).content, "html.parser")
        exhibit = next((a["href"] for a in main.select("a[href]") if "press release" in a.get_text(" ", strip=True).lower()), None)
        if exhibit:
            url = urljoin(cover, exhibit)
            return dict(kpis=fiscal_fourth_kpis(get_sec(session, url).content, last_day.year), url=url)
    raise ValueError(f"No Circle Q4 earnings release found after {year_end}")


def column(rows, index):
    return {key: values[index] for key, values in rows.items()}


def validate_quarter(values):
    if (values["reserve"] + values["other_revenue"] != values["total_revenue"]
            or values["distribution"] + values["other_direct"] != values["direct_costs"]
            or values["total_revenue"] - values["direct_costs"] - values["opex"] != values["operating"]):
        raise ValueError("Circle GAAP operating-profit bridge does not reconcile")
    if not (values["reserve"] > 0 and values["usdc_avg"] > 0 and values["usdc_end"] > 0
            and 0 <= values["reserve_rate"] < 30):
        raise ValueError("Invalid Circle reserve or USDC operating KPI")
    return dict(values, rldc=values["total_revenue"] - values["direct_costs"],
                rldc_margin=round((1 - values["direct_costs"] / values["total_revenue"]) * 100, 2),
                reserve_margin=round((1 - values["distribution"] / values["reserve"]) * 100, 2))


def quarterly_records(session, now, previous):
    issuer = get_sec(session, f"https://data.sec.gov/submissions/CIK{CIK:010d}.json").json()
    if int(issuer["cik"]) != CIK or "CRCL" not in issuer["tickers"]:
        raise ValueError("Unexpected Circle SEC filer")
    raw = issuer["filings"]["recent"]
    keys = ("form", "reportDate", "filingDate", "accessionNumber", "primaryDocument", "items")
    filings = [dict(zip(keys, values)) for values in zip(*(raw[key] for key in keys), strict=True)]
    accepted = dict(previous.get("filing_inputs", {}))
    quarters = {}
    year_to_date = {}
    for filing in reversed(filings):
        form, end, accession = filing["form"], filing["reportDate"], filing["accessionNumber"]
        if form not in {"10-K", "10-Q"} or not FIRST_QUARTER <= end < now.date().isoformat():
            continue
        url = filing_url(accession, filing["primaryDocument"])
        parsed = accepted.get(accession)
        if parsed is None:
            parsed = financial_filing(get_sec(session, url).content)
            if form == "10-K":
                parsed["fourth"] = fourth_release(session, filings, end)
            accepted[accession] = parsed
        if form == "10-Q":
            prior_end = str(int(end[:4]) - 1) + end[4:]
            for index, quarter in ((1, prior_end), (0, end)):
                if quarter >= FIRST_QUARTER:
                    values = {**column(parsed["finance"], index), **column(parsed["kpis"], index)}
                    quarters[quarter] = (validate_quarter(values), [dict(url=url, label="SEC 10-Q")])
            if end.endswith("-09-30"):
                year_to_date[end[:4]] = (column(parsed["finance"], 2), url)
        else:
            cumulative, q3_url = year_to_date[end[:4]]
            annual = column(parsed["finance"], 0)
            q4 = parsed["fourth"]
            values = {key: annual[key] - cumulative[key] for key in annual}
            values.update(usdc_end=parsed["kpis"]["usdc_end"][0],
                          on_platform=parsed["kpis"]["on_platform"][0], **q4["kpis"])
            quarters[end] = (validate_quarter(values), [
                dict(url=q4["url"], label="SEC 4분기 실적"), dict(url=url, label="SEC 10-K"),
                dict(url=q3_url, label="SEC 3분기 누계"),
            ])
    if not quarters or set(previous.get("period_sources", {})) - set(quarters):
        raise ValueError("Incomplete Circle quarterly history")
    return quarters, accepted


def quarterly(now, checked):
    previous = load(OUT / f"{LATEST_FINANCE}.json", {})
    with requests.Session() as session:
        session.headers.update(SEC_HEADERS)
        quarters, inputs = quarterly_records(session, now, previous)
    dates = sorted(quarters)
    latest = dates[-1]
    source_map = {day: dict(supporting_sources=quarters[day][1], source_separator=" · ") for day in dates}
    specs = [
        ("circle_usdc_quarterly", "USDC 분기 유통량", "십억 USD", 1000,
         {"분기 평균 유통량": "usdc_avg", "기말 유통량": "usdc_end", "Circle 플랫폼 기말": "on_platform"},
         "분기 준비금 수익을 추정할 때 쓰는 기준은 기간 평균입니다. 연간 공시의 4분기 평균은 회사 실적 발표 단위에 맞춰 반영합니다."),
        ("circle_reserve_rate", "준비금 실현 수익률", "%", 1, {"공시 준비금 수익률": "reserve_rate"},
         "Circle이 분기 공시에서 발표한 준비금 수익률입니다."),
        ("circle_revenue_mix", "준비금 수익과 기타매출", "백만 USD", 1000, {"준비금 수익": "reserve", "기타매출": "other_revenue"},
         "USDC 등 준비금 운용 수익과 기타 사업 매출입니다."),
        ("circle_cost_mix", "유통·거래 및 영업비용", "백만 USD", 1000,
         {"유통·거래비용": "distribution", "기타 직접비": "other_direct", "GAAP 영업비용": "opex"},
         "유통·거래비용에는 코인베이스 등 파트너 배분이 포함됩니다."),
        (LATEST_FINANCE, "직접비 차감 후 수익과 영업이익", "백만 USD", 1000,
         {"직접비 차감 후 수익(RLDC)": "rldc", "GAAP 영업이익": "operating"},
         "RLDC는 매출과 준비금 수익에서 유통·거래 및 기타 직접비를 차감한 금액입니다. 여기에 GAAP 영업비용을 빼면 영업이익입니다."),
        ("circle_retained_margins", "준비금 순마진과 RLDC 마진", "%", 1,
         {"준비금 순마진": "reserve_margin", "RLDC 마진": "rldc_margin"},
         "준비금 순마진은 준비금 수익 중 유통·거래비용 차감 후 비율입니다. RLDC 마진에는 기타매출과 기타 직접비도 반영됩니다."),
    ]
    docs = []
    for identifier, title, unit, scale, mapping, description in specs:
        series = {label: [[day, round(quarters[day][0][field] / scale, 3)] for day in dates]
                  for label, field in mapping.items()}
        doc = document(identifier, title, latest, checked, "Circle · SEC 공시", quarters[latest][1][0]["url"], 7)
        doc.update(unit=unit, frequency="quarterly", quarter_labels=True, series=series,
                   default_series=list(series), period_sources=source_map, description=description, compact_ticks=True)
        if identifier in {"circle_revenue_mix", LATEST_FINANCE, "circle_retained_margins"}:
            doc["point_notes"] = {day: [note] for day, note in NOTES.items() if day in quarters}
            if latest in NOTES:
                doc["note"] = NOTES[latest]
        if identifier == LATEST_FINANCE:
            doc.update(fetched_at=now.isoformat(timespec="seconds"), filing_inputs=inputs)
        docs.append(doc)
    return docs


def snapshot(identifier, title, label, unit, source, url, day, value, now, checked, description, **details):
    previous = load(OUT / f"{identifier}.json", {})
    rows = dict(previous.get("series", {}).get(label, []))
    rows[day] = value
    doc = document(identifier, title, day, checked, source, url, 5)
    doc.update(unit=unit, frequency="daily", series={label: sorted(rows.items())}, default_series=[label],
               fetched_at=now.isoformat(timespec="seconds"), description=description, compact_ticks=True,
               snapshot_history=True, history_note="공식 출처를 확인한 날짜별 기록입니다.", **details)
    return [doc]


def current_usdc(now, checked):
    payload = next(row for row in fetch(CIRCLE_USDC).json()["data"] if row["symbol"] == "USDC")
    total = Decimal(payload["totalAmount"])
    chains = payload["chains"]
    stamps = [datetime.fromisoformat(row["updateDate"].replace("Z", "+00:00")) for row in chains]
    stamp = max(stamps)
    if (abs(sum(Decimal(row["amount"]) for row in chains) - total) > Decimal("0.01") or not total > 0
            or not timedelta(minutes=-10) <= now - min(stamps) <= timedelta(days=2)):
        raise ValueError("Circle USDC snapshot has incomplete or stale chain data")
    return snapshot("circle_usdc_current", "현재 USDC 유통량", "공식 유통량", "십억 USDC", "Circle · 공식 유통 API",
                    CIRCLE_USDC, stamp.date().isoformat(), round(float(total / 10**9), 5), now, checked,
                    f"Circle API의 {len(chains)}개 체인 합계 · {stamp:%Y-%m-%d %H:%M} UTC 기준.",
                    snapshot_time=stamp.isoformat(), methodology_url=TRANSPARENCY)


def fund_yield(now, checked):
    soup = BeautifulSoup(fetch(USDXX).content, "html.parser")
    text = normalized(soup.get_text(" ", strip=True))
    result = re.search(r"7[ -]Day SEC Yield\s+as of\s+(\d{2}-[A-Za-z]{3}-\d{4})\s+([\d.]+)\s*%", text, re.I)
    if not result or "Circle Reserve Fund" not in text or "USDXX" not in text:
        raise ValueError("BlackRock USDXX SEC yield not found")
    day = datetime.strptime(result[1], "%d-%b-%Y").date()
    value = float(result[2])
    if not 0 <= (now.date() - day).days <= 10 or not 0 <= value < 30:
        raise ValueError("Invalid or stale USDXX observation")
    return snapshot("circle_usdxx_yield", "USDXX · 7일 SEC 수익률", "7일 SEC 수익률", "%", "BlackRock · Circle Reserve Fund",
                    USDXX, day.isoformat(), value, now, checked,
                    "Circle 준비금이 투자되는 머니마켓펀드의 연율 수익률입니다. 예금 등 나머지 준비금은 별도 수익률이 적용됩니다.")


def collect():
    now = datetime.now(timezone.utc)
    checked = now.astimezone(timezone(timedelta(hours=9))).date().isoformat()
    tasks = [(current_usdc, ("circle_usdc_current",)), (fund_yield, ("circle_usdxx_yield",)), (quarterly, QUARTER_DOCS)]
    with ThreadPoolExecutor(max_workers=len(tasks)) as pool:
        results = [pool.submit(refresh, lambda builder=builder: builder(now, checked), identifiers)
                   for builder, identifiers in tasks]
        for result in results:
            result.result()


if __name__ == "__main__":
    collect()
