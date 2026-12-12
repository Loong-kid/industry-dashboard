"""Collect monthly US housing indicators without an API key."""

import argparse
import calendar
import csv
import io
import json
import math
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "macro"
SEOUL = timezone(timedelta(hours=9))
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id="
ZILLOW = "https://files.zillowstatic.com/research/public_csvs/"
ZILLOW_DATA = "https://www.zillow.com/research/data/"
REDFIN = "https://datawrapper.dwcdn.net/"
REDFIN_METHOD = "https://www.redfin.com/news/data-center/methodology/"
CENSUS = "https://www.census.gov/construction/nrs/data/series.html"
NAR = "https://www.nar.realtor/research-and-statistics/housing-statistics/existing-home-sales/methodology"
NAR_ARCHIVES = (
    "https://www.nar.realtor/sites/default/files/2024-11/ehs-10-2024-overview-2024-11-21.pdf",
    "https://www.nar.realtor/sites/default/files/2025-11/ehs-10-2025-overview-2025-11-20.pdf",
)
NAR_HISTORY = "2023년 10월부터 NAR 2024·2025년 10월호의 전국 월별 표를 연결했습니다. 최근 13개월은 FRED의 최신 판본으로 갱신합니다."


def download(url):
    response = requests.get(url, timeout=(10, 40))
    response.raise_for_status()
    return response.content.decode("utf-8-sig")


def month_end(raw):
    day = date.fromisoformat(raw)
    return day.replace(day=calendar.monthrange(day.year, day.month)[1]).isoformat()


def monthly_points(rows, *, signed=False, minimum=12):
    points = {}
    for raw_date, raw_value in rows:
        value = (raw_value or "").strip().replace(",", "").removesuffix("%")
        if not raw_date or value in ("", ".", "NA"):
            continue
        day = month_end(raw_date.strip())
        number = float(value)
        if not math.isfinite(number) or (number <= 0 and not signed):
            raise ValueError(f"invalid observation {day}: {raw_value}")
        if day in points:
            raise ValueError(f"duplicate month {day}")
        points[day] = round(number, 2)
    if len(points) < minimum:
        raise ValueError(f"only {len(points)} valid observations")
    latest = max(points)
    if latest[:7] > datetime.now(SEOUL).strftime("%Y-%m"):
        raise ValueError(f"unexpected future observation {latest}")
    return sorted(points.items())


def redfin_chart(chart, column, *, signed=False):
    # The publisher's public chart URL points to the current edition of its download.
    landing = download(f"{REDFIN}{chart}/")
    version = re.search(rf"{re.escape(REDFIN)}{re.escape(chart)}/([0-9]+)/", landing)
    if not version:
        raise ValueError(f"no published edition for Redfin chart {chart}")
    content = download(f"{REDFIN}{chart}/{version[1]}/dataset.csv")
    dialect = "excel-tab" if "\t" in content.splitlines()[0] else "excel"
    rows = csv.DictReader(content.splitlines(), dialect=dialect)
    return monthly_points(((row["MONTH"], row[column]) for row in rows), signed=signed, minimum=100)


def fred_series(code, minimum=12):
    rows = csv.DictReader(download(FRED + code).splitlines())
    return monthly_points(((row.get("observation_date", row.get("DATE")), row[code]) for row in rows), minimum=minimum)


def nar_archive_rows(text):
    sales, marker, prices = text.partition("Sales Price of Existing Homes")
    if not marker:
        raise ValueError("missing NAR median price table")
    pattern = r"^\s*(20\d{2})\s+([A-Z][a-z]{2})\s+(?:[rp]\s+)?\$?([\d,]+)\s+"
    months = {name: month for month, name in enumerate(calendar.month_abbr) if month}

    def parse(table):
        rows = re.findall(pattern, table, flags=re.MULTILINE)
        return monthly_points(((f"{year}-{months[month]:02d}-01", value) for year, month, value in rows))

    return parse(sales), parse(prices)


def backfill_nar(gathered):
    from pypdf import PdfReader

    archive_volume, archive_price = {}, {}
    for url in NAR_ARCHIVES:
        response = requests.get(url, timeout=(10, 30))
        response.raise_for_status()
        page = PdfReader(io.BytesIO(response.content)).pages[0]
        volume, price = nar_archive_rows(page.extract_text(extraction_mode="layout"))
        archive_volume.update(volume)
        archive_price.update(price)
    for key, archive in (("existing_volume", archive_volume), ("existing_price", archive_price)):
        archive.update(gathered[key])
        gathered[key] = sorted(archive.items())


def zillow_series(path, region):
    # The city file contains thousands of regions. Stop streaming after the exact ID.
    with requests.get(ZILLOW + path, timeout=(10, 40), stream=True) as response:
        response.raise_for_status()
        lines = (line.decode("utf-8-sig") for line in response.iter_lines(chunk_size=65536))
        rows = csv.DictReader(lines)
        fields = [column for column in rows.fieldnames or [] if re.fullmatch(r"\d{4}-\d{2}-\d{2}", column)]
        for row in rows:
            if row["RegionID"] == region:
                return monthly_points(((day, row[day]) for day in fields), minimum=95)
    raise ValueError(f"Zillow region {region} missing from {path}")


def zhvi(level, region):
    return zillow_series(f"zhvi/{level}_zhvi_uc_sfr_tier_0.33_0.67_sm_sa_month.csv", region)


def new_ppsf():
    return zillow_series(
        "new_con_median_sale_price_per_sqft/Metro_new_con_median_sale_price_per_sqft_uc_sfrcondo_month.csv",
        "102001",
    )


def collect_today():
    sources = {
        "sales": lambda: redfin_chart("WRC6x", "HOMES_SOLD_SA"),
        "balance": lambda: redfin_chart("RVNhQ", "SELLER_BUYER_PERC_DIFF", signed=True),
        "austin_city": lambda: zhvi("City", "10221"),
        "austin_metro": lambda: zhvi("Metro", "394355"),
        "existing_price": lambda: fred_series("HOSMEDUSM052N"),
        "new_price": lambda: fred_series("MSPNHSUS", 600),
        "existing_volume": lambda: fred_series("EXHOSLUSM495S"),
        "new_volume": lambda: [(day, value * 1000) for day, value in fred_series("HSN1F", 600)],
        "new_ppsf": new_ppsf,
    }
    results = {}
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = {name: pool.submit(fetch) for name, fetch in sources.items()}
        for name, result in futures.items():
            try:
                results[name] = result.result()
                print(f"{name}: {len(results[name])} months, {results[name][-1]}", flush=True)
            except (requests.RequestException, KeyError, ValueError, csv.Error) as exc:
                print(f"::warning::US housing {name}: {exc}", flush=True)
    return results


def save_card(indicator, name, unit, description, source, source_url, series, gathered, notes,
              *, compare_current=False, **extra):
    path = OUT / f"housing_{indicator}.json"
    previous = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    older_series = previous.get("series", {})
    data = {}
    complete = True
    for label, key in series.items():
        prior = dict(older_series.get(label, []))
        feed = gathered.get(key)
        if feed and prior and feed[-1][0] < max(prior):
            print(f"::warning::{key} returned an older snapshot; kept the previous series")
            feed = None
        complete = complete and bool(feed)
        if feed:
            prior.update(feed)
        if not prior:
            raise ValueError(f"{key} has no observations or previous snapshot")
        data[label] = sorted(prior.items())
    today = datetime.now(SEOUL).date().isoformat()
    document = {
        "id": f"housing_{indicator}", "name": name, "unit": unit,
        "frequency": "monthly", "month_labels": True, "monthly_axis": True,
        "span_gaps": False, "data_stale_days": 100, "description": description,
        "source": source, "source_url": source_url, "series": data,
        "default_series": list(data), "basis_details": notes,
        "updated": max(points[-1][0] for points in data.values()),
        "fetched": today if complete else previous.get("fetched", ""),
        **extra,
    }
    if compare_current:
        since = next(iter(data.values()))[0][0]
        document["series_views"] = {
            "compare": {"label": "같은 기간 비교", "series": {
                label: [point for point in points if point[0] >= since] for label, points in data.items()
            }},
            "history": {"label": "장기 이력"},
        }
    if not complete:
        document["collection_status"] = {
            "checked": today, "ok": False,
            "message": "일부 원자료 확인에 실패해 직전 수집분을 표시합니다.",
        }
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(document, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    temp.replace(path)


def basis(**items):
    return [{"label": label.replace("_", " "), "value": value} for label, value in items.items()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backfill-nar", action="store_true", help="Seed earlier NAR data from official archives")
    args = parser.parse_args()
    gathered = collect_today()
    if not gathered:
        raise SystemExit("No US housing sources available. Previous files preserved.")
    if args.backfill_nar:
        backfill_nar(gathered)
    save_card(
        "sales", "미국 주택 거래 완료 건수", "건/월",
        "Redfin의 전국 월간 거래 완료 건수. 계절조정한 월별 수치입니다.",
        "Redfin · 전국 주택 거래", "https://www.redfin.com/news/home-prices-sales-slip/",
        {"거래 완료": "sales"}, gathered,
        basis(집계="Redfin MLS 기반 전국 추정. 매매계약 체결 이후 거래가 완료된 시점으로 집계합니다.",
              단위="당월 계절조정 건수입니다. 아래 NAR 기존주택 판매 연율과 집계 범위와 단위가 다릅니다."),
        methodology_url=REDFIN_METHOD,
    )
    save_card(
        "balance", "미국 주택 매도자 초과율", "%",
        "(활성 매도자 ÷ 추정 활성 매수자 − 1) × 100. +72.6%는 매수자 100명당 매도자 약 173명입니다.",
        "Redfin · 매도자와 매수자", "https://www.redfin.com/news/buyers-vs-sellers-november-2026/",
        {"매도자 초과율": "balance"}, gathered,
        basis(해석="0%는 균형입니다. 양수는 매도자가 더 많고, 음수는 매수자가 더 많음을 뜻합니다.",
              추정_방식="Redfin은 MLS 매물과 매수자의 탐색 기간 및 계약 자료로 활성 시장 참여자를 추정합니다."),
        change_mode="none", methodology_url=REDFIN_METHOD,
    )
    save_card(
        "austin", "오스틴 단독주택 가치 · 시 / 광역권", "USD",
        "Zillow ZHVI. 오스틴 시와 오스틴 광역권의 전형적인 단독주택 가치를 비교합니다.",
        "Zillow Research · ZHVI", ZILLOW_DATA,
        {"오스틴 시": "austin_city", "오스틴 광역권": "austin_metro"}, gathered,
        basis(대상="가운데 가격대 단독주택을 대표하는 Zillow의 모델 기반 월간 가치입니다.",
              시계열="평활화·계절조정 계열. 해당 월 실제 거래 주택의 중위가격과는 집계 방식이 다릅니다.",
              지역="시 RegionID 10221, 광역권 RegionID 394355."),
    )
    save_card(
        "price", "미국 기존·신축 주택 중위 거래가격", "USD",
        "주택 한 채의 중위 판매가격. 조사 범위와 계약 집계 시점이 달라 가격 차이는 거래 구성에도 영향을 받습니다.",
        "NAR · Census Bureau/HUD (FRED)", "https://fred.stlouisfed.org/series/HOSMEDUSM052N",
        {"기존주택": "existing_price", "신축 단독주택": "new_price"}, gathered,
        basis(기존주택="NAR HOSMEDUSM052N. 기존 단독주택, 타운홈, 콘도·협동조합 주택. 비계절조정 중위 거래가격.",
              신축주택="Census/HUD MSPNHSUS. 신규 단독주택 판매계약 가격의 중위값. 비계절조정.",
              이력=NAR_HISTORY),
        compare_current=True, methodology_url=NAR,
    )
    save_card(
        "volume", "미국 기존·신축 주택 판매량", "호/년",
        "계절조정 연율(SAAR). 해당 월의 판매 속도를 1년치로 환산한 값입니다.",
        "NAR · Census Bureau/HUD (FRED)", "https://fred.stlouisfed.org/series/EXHOSLUSM495S",
        {"기존주택": "existing_volume", "신축 단독주택": "new_volume"}, gathered,
        basis(기존주택="NAR EXHOSLUSM495S. 기존 주택 거래 완료 기준.",
              신축주택="Census/HUD HSN1F. 신규 단독주택 계약 서명 또는 계약금 납부 기준.",
              이력=NAR_HISTORY),
        compare_current=True, methodology_url=CENSUS,
    )
    save_card(
        "ppsf", "미국 신축 주택 면적당 중위 거래가격", "USD/ft²",
        "Zillow 월간 신축 주택 거래의 면적당 중위가격. 단독주택과 콘도를 포함합니다.",
        "Zillow Research · 신축 주택 데이터", ZILLOW_DATA,
        {"전국 신축주택": "new_ppsf"}, gathered,
        basis(산출="월별 신축 거래에서 개별 판매가격을 면적(ft²)으로 나눈 값의 중위값.",
              기존주택_비교="Zillow 별도 분석의 2026년 7월 전국 값은 기존 $212·신축 $205/ft², 오스틴 광역권은 기존 $228·신축 $184/ft²입니다. 별도 분석의 공표값이며 월간 다운로드와 자료 판본이 다를 수 있습니다."),
        methodology_url="https://www.zillow.com/research/new-construction-cost-square-foot-2026/",
    )


if __name__ == "__main__":
    main()
