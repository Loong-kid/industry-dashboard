"""Collect gold demand, macro indicators and US-listed gold miners' closing prices."""
import argparse
import calendar
import datetime as dt
import json
import math
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from fetch_commodities import OUT_DIR, YH
from semicon_valuation_sources import price_rows

WGC = "https://www.gold.org/goldhub/research/gold-demand-trends"
TREASURY = "https://www.treas.gov/resource-center/data-chart-center/interest-rates"
DOLLAR = "https://www.federalreserve.gov/releases/h10/summary/jrxwtfb_nb.htm"
QUARTER = re.compile(r"Q([1-4])\s*['’‘]?\s*(\d{4}|\d{2})", re.I)
FROM = "2022-01-01"
WGC_FIELDS = {
    "mine": ("mine production",),
    "recycled": ("recycled gold",),
    "central": ("central bank and other institutions", "central banks and other inst", "central banks and other institutions"),
    "etf": ("etfs and similar products",),
    "bars": ("total bar and coin", "total bar and coin demand"),
    "jewellery": ("jewellery fabrication",),
    "technology": ("technology",),
}
WGC_CARDS = (
    ("gold_investment_demand", "금 투자 수요 · 중앙은행·ETF·골드바/금화",
     {"central": "중앙은행·공적기관 순매입", "etf": "글로벌 금 ETF 순유입", "bars": "골드바·금화 수요"},
     "중앙은행·공적기관과 금 ETF는 순매입·순유입으로 집계합니다. 음수는 순매도·순유출입니다. 골드바·금화는 실물 투자 수요입니다."),
    ("gold_fabrication_demand", "금 실물 사용 · 장신구·기술",
     {"jewellery": "장신구 가공", "technology": "기술·산업용"},
     "장신구 가공은 해당 분기에 장신구 생산에 사용된 금입니다. 소매 소비와는 재고 변동만큼 차이가 날 수 있습니다."),
    ("gold_global_supply", "세계 금 공급 · 광산 생산·재활용",
     {"mine": "광산 생산", "recycled": "재활용"},
     "세계 분기 광산 생산과 재활용 공급입니다. 생산자 헤지 물량은 두 시리즈에 포함하지 않습니다."),
)


def get(url, **params):
    response = requests.get(url, params=params, headers={"User-Agent": "Mozilla/5.0"}, timeout=(8, 25))
    response.raise_for_status()
    return response


def numeric(text):
    try:
        value = float(text.replace(",", "").replace("−", "-"))
    except (ValueError, AttributeError):
        return None
    return value if math.isfinite(value) else None


def quarter_end(match):
    quarter, year = map(int, match.groups())
    year = year + 2000 if year < 100 else year
    month = quarter * 3
    return dt.date(year, month, calendar.monthrange(year, month)[1]).isoformat()


def parse_wgc(html):
    aliases = {label: key for key, variants in WGC_FIELDS.items() for label in variants}
    for table in BeautifulSoup(html, "html.parser").find_all("table"):
        columns = {}
        result = {}
        for row in table.find_all("tr"):
            cells = [cell.get_text(" ", strip=True) for cell in row.find_all(["td", "th"], recursive=False)]
            if not cells:
                continue
            header = {i: quarter_end(match) for i, cell in enumerate(cells) if (match := QUARTER.fullmatch(cell))}
            if header:
                columns = header
                continue
            label = re.sub(r"\s+", " ", cells[0].lower().replace("&", "and")).rstrip(".")
            key = aliases.get(label)
            if not columns or not key:
                continue
            result[key] = {date: value for i, date in columns.items() if i < len(cells)
                           and (value := numeric(cells[i])) is not None}
        if result.keys() == WGC_FIELDS.keys() and all(result.values()):
            return result
    raise ValueError("Complete WGC supply and demand table not found")


def latest_wgc_url(html):
    page = BeautifulSoup(html, "html.parser")
    for link in page.select("a[href]"):
        href = urljoin(WGC, link["href"])
        if re.fullmatch(re.escape(WGC) + r"/gold-demand-trends-(?:q[1-4]|full-year)-20\d{2}", href):
            return href
    raise ValueError("Latest WGC report link not found")


def read(cid):
    path = OUT_DIR / f"{cid}.json"
    return json.loads(path.read_bytes()) if path.exists() else {}


def save(cid, name, unit, frequency, series, source, source_url, today, **extra):
    if not series or not all(series.values()):
        raise ValueError(f"Empty series for {cid}")
    updated = max(points[-1][0] for points in series.values())
    if updated < read(cid).get("updated", ""):
        raise ValueError(f"Older observation for {cid}")
    doc = dict(id=cid, name=name, unit=unit, frequency=frequency, series=series, source=source,
               source_url=source_url, updated=updated, fetched=today, **extra)
    path = OUT_DIR / f"{cid}.json"
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    temp.replace(path)
    print(f"{cid} {updated} ({sum(map(len, series.values()))} observations)", flush=True)


def collect_wgc(today):
    latest = latest_wgc_url(get(WGC).text)
    observed = parse_wgc(get(latest).text)
    # Each Q3 table covers five quarters. Backfill only on first run, then apply
    # revisions from the latest publication to its overlapping periods.
    archive = []
    if not all(read(cid) for cid, *_ in WGC_CARDS):
        year = int(latest[-4:])
        urls = [f"{WGC}/gold-demand-trends-q3-{yr}" for yr in range(year - 3, year) if yr >= 2023]
        with ThreadPoolExecutor(max_workers=3) as pool:
            archive = list(pool.map(lambda url: parse_wgc(get(url).text), urls))
    for cid, name, labels, note in WGC_CARDS:
        old = read(cid).get("series", {})
        series = {}
        for key, label in labels.items():
            values = dict(old.get(label, []))
            for report in [*archive, observed]:
                values.update({date: value for date, value in report[key].items() if FROM <= date <= today})
            series[label] = sorted(values.items())
        save(cid, name, "톤", "quarterly", series, "World Gold Council · Gold Demand Trends",
             latest, today, full_range=True, default_series=list(labels), chart_type="bar",
             change_mode="none", note=note)


def parse_real_yields(xml):
    ns = "{http://schemas.microsoft.com/ado/2007/08/dataservices}"
    properties = "{http://schemas.microsoft.com/ado/2007/08/dataservices/metadata}properties"
    rows = {}
    for prop in ET.fromstring(xml).iter(properties):
        date = prop.findtext(ns + "NEW_DATE", "")[:10]
        value = numeric(prop.findtext(ns + "TC_10YEAR"))
        if date and value is not None:
            rows[dt.date.fromisoformat(date).isoformat()] = value
    if not rows:
        raise ValueError("No Treasury 10-year real yields")
    return rows


def collect_real_yields(today):
    cid = "gold_us_real_yield"
    name = "미국 10년물 실질금리 (TIPS)"
    old = dict(read(cid).get("series", {}).get(name, []))
    current_year = int(today[:4])
    # Refresh last year too when the current year's early holidays have no rows.
    years = range(current_year - 1 if old else int(FROM[:4]), current_year + 1)
    for year in years:
        response = get(TREASURY + "/pages/xml", data="daily_treasury_real_yield_curve", field_tdr_date_value=year)
        try:
            rows = parse_real_yields(response.content)
        except ValueError:
            if year == current_year and today[5:] < "01-08":
                continue
            raise
        old.update({date: value for date, value in rows.items() if FROM <= date <= today})
    save(cid, name, "%", "daily", {name: sorted(old.items())}, "미국 재무부",
         TREASURY + "/TextView?type=daily_treasury_real_yield_curve", today,
         change_mode="percentage_points", note="미국 물가연동국채의 10년 만기 실질 수익률입니다.")


def parse_dollar(html, today):
    dates = {}
    for row in BeautifulSoup(html, "html.parser").select("table tr"):
        cells = row.find_all(["td", "th"])
        if len(cells) != 2:
            continue
        label, text = [cell.get_text(strip=True) for cell in cells]
        value = numeric(text)
        if value is None or not re.fullmatch(r"\d{1,2}-[A-Z]{3}-\d{2}", label):
            continue
        date = dt.datetime.strptime(label, "%d-%b-%y").date().isoformat()
        if FROM <= date <= today:
            dates[date] = value
    if not dates:
        raise ValueError("No Federal Reserve broad dollar index observations")
    return sorted(dates.items())


def collect_dollar(today):
    name = "미 달러 실효환율 지수"
    points = parse_dollar(get(DOLLAR).text, today)
    save("gold_broad_dollar", name, "지수", "daily", {name: points}, "미 연방준비제도 H.10",
         DOLLAR, today, note="미국의 주요 교역 상대국을 교역 가중치로 반영한 명목 달러 지수입니다.")


def collect_quote(ticker, name, today):
    cid = f"gold_quote_{ticker.lower()}"
    now = dt.datetime.now(dt.timezone.utc)
    rows, _, meta = price_rows(get(YH.format(t=ticker), range="10y", interval="1d").json(),
                               ticker, "USD", today, now.timestamp(), since=FROM)
    if len(rows) < 250 or meta.get("exchangeTimezoneName") != "America/New_York":
        raise ValueError(f"Unexpected history for {ticker}")
    previous = read(cid).get("series", {}).get(name)
    if previous and rows[0][0] > previous[0][0]:
        raise ValueError(f"Truncated history for {ticker}")
    # The refresh button polls GDX for same-day manual runs.
    refresh_stamp = {"fetched_at": now.isoformat(timespec="seconds")} if ticker == "GDX" else {}
    save(cid, name, "USD", "daily", {name: rows}, "Yahoo Finance",
         f"https://finance.yahoo.com/quote/{ticker}/history/", today,
         note="미국 상장 종목의 장 마감 종가입니다. 배당 재투자는 반영하지 않습니다.", **refresh_stamp)


def run(only=None):
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    tasks = {
        "wgc": lambda: collect_wgc(today),
        "rates": lambda: collect_real_yields(today),
        "dollar": lambda: collect_dollar(today),
    }
    if only in (None, "quotes"):
        for company in read("gold_miners")["companies"]:
            ticker = company["ticker"]
            name = f"{company['name']} ({ticker}) 주가"
            tasks[ticker] = lambda ticker=ticker, name=name: collect_quote(ticker, name, today)
        tasks["GDX"] = lambda: collect_quote("GDX", "금광 기업 ETF (GDX)", today)
    if only == "quotes":
        tasks = {key: fn for key, fn in tasks.items() if key.isupper()}
    elif only:
        tasks = {only: tasks[only]}
    errors = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for name, future in [(name, pool.submit(task)) for name, task in tasks.items()]:
            try:
                future.result()
            except (requests.RequestException, ValueError, KeyError, IndexError, ET.ParseError) as exc:
                errors.append(f"{name}: {exc}")
    if errors:
        raise SystemExit("\n".join(errors))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=["wgc", "rates", "dollar", "quotes"])
    run(parser.parse_args().only)
