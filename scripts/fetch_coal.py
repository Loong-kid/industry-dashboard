"""Collect coal benchmarks, power demand and listed producers' closes."""
from calendar import monthrange
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from io import BytesIO, StringIO
from pathlib import Path
from urllib.parse import quote
from zipfile import BadZipFile
from zoneinfo import ZoneInfo
import csv
import re

from bs4 import BeautifulSoup
from openpyxl import load_workbook
import requests

from fetch_cpu_companies import load
from fetch_semicon_valuation import save
from semicon_valuation_sources import finite, price_rows

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "coal"
KST = ZoneInfo("Asia/Seoul")
START = "2014-01-01"
WORLD_BANK = "https://www.worldbank.org/en/research/commodity-markets"
EMBER = "https://ember-energy.org/data/monthly-electricity-data/"
EMBER_CSV = "https://files.ember-energy.org/public-downloads/generation/outputs/release_generation_monthly_global.csv"
QLD = "https://www.data.qld.gov.au/dataset/quarterly-coal-reports"
QLD_API = "https://www.data.qld.gov.au/api/3/action/package_show"
QLD_TRADE_COAL = {"Hard Coking Coal": "강점결탄", "Thermal Coal": "발전탄"}
QLD_PRODUCTION_COAL = {"Coking": "제철탄", "Thermal": "발전탄"}
QLD_DESTINATIONS = {"India": "인도", "Japan": "일본", "South Korea": "한국", "China": "중국"}
COAL_COLUMNS = {"Coal, Australian": "호주 뉴캐슬", "Coal, South African": "남아공 리처즈베이"}
COUNTRIES = {"CHN": "중국", "IND": "인도", "USA": "미국", "KOR": "한국", "JPN": "일본"}

# Keep reorganized and merged issuers within the period represented by the current equity.
STOCKS = {
    "btu": ("Peabody Energy", "BTU", "USD", "2017-04-03", "미국·호주 발전용 석탄과 해상 제철탄. 2017년 구조조정 이후 상장 주식입니다."),
    "cnr": ("Core Natural Resources", "CNR", "USD", "2025-01-15", "CONSOL Energy와 Arch Resources가 합병해 출범했습니다. 미국 발전탄·제철탄에 노출됩니다."),
    "hcc": ("Warrior Met Coal", "HCC", "USD", "2017-04-13", "미국 앨라배마산 제철탄 중심입니다. Blue Creek 광산의 판매량과 실현단가를 공시합니다."),
    "amr": ("Alpha Metallurgical Resources", "AMR", "USD", START, "미국 애팔래치아 제철탄 중심이며 발전탄도 일부 판매합니다."),
    "metc": ("Ramaco Resources", "METC", "USD", START, "미국 제철탄 사업과 희토류 개발 프로젝트를 보유합니다. 클래스 A 보통주입니다."),
    "whc": ("Whitehaven Coal", "WHC.AX", "AUD", START, "호주 발전탄·제철탄 생산사입니다. 2024년 Daunia·Blackwater 인수로 제철탄 비중이 확대됐습니다."),
    "yal": ("Yancoal Australia", "YAL.AX", "AUD", START, "호주 발전탄·제철탄 생산사입니다. 2026년 10월 Kestrel 인수로 제철탄 노출이 확대됐습니다."),
    "shenhua": ("China Shenhua Energy", "1088.HK", "HKD", START, "중국 석탄 채굴·발전·철도·항만 통합 기업의 홍콩 H주입니다."),
    "coalindia": ("Coal India", "COALINDIA.NS", "INR", START, "인도 국내 발전용 석탄 공급 비중이 큰 생산사입니다. 인도 NSE 상장 주식입니다."),
    "aadi": ("Adaro Andalan Indonesia", "AADI.JK", "IDR", START, "인도네시아 발전탄 생산·운송 사업을 보유합니다. 2024년 상장한 AADI의 시계열입니다."),
}


def get(url, **params):
    response = requests.get(url, params=params, headers={"User-Agent": "Mozilla/5.0"}, timeout=35)
    response.raise_for_status()
    return response


def card(key, name, unit, series, frequency, source, url, checked, description, stale, **details):
    return {
        "id": key, "name": name, "unit": unit, "series": series,
        "default_series": list(series), "frequency": frequency, "source": source,
        "source_url": url, "updated": max(rows[-1][0] for rows in series.values()),
        "fetched": checked, "compact_ticks": True, "description": description,
        "data_stale_days": stale, **details,
    }


def pink_sheet_rows(raw, asof):
    workbook = load_workbook(BytesIO(raw), read_only=True, data_only=True)
    try:
        sheet = workbook["Monthly Prices"]
        header, units = sheet.iter_rows(min_row=5, max_row=6, values_only=True)
        positions = {str(label).rstrip(" *"): i for i, label in enumerate(header)}
        columns = {name: positions[name] for name in COAL_COLUMNS}
        if any(units[i] != "($/mt)" for i in columns.values()):
            raise ValueError("Unexpected Pink Sheet coal price units")
        values = {label: [] for label in COAL_COLUMNS.values()}
        for row in sheet.iter_rows(min_row=7, values_only=True):
            match = re.fullmatch(r"(\d{4})M(\d{2})", str(row[0]))
            if not match:
                continue
            month = date(int(match[1]), int(match[2]), 1).isoformat()
            if month > asof:
                continue
            for column, i in columns.items():
                if finite(row[i]) and row[i] > 0:
                    values[COAL_COLUMNS[column]].append([month, row[i]])
        return values
    finally:
        workbook.close()


def thermal_prices(asof):
    page = get(WORLD_BANK)
    links = BeautifulSoup(page.content, "html.parser").select("a[href]")
    link = next(
        (a["href"] for a in links if a["href"].endswith("/CMO-Historical-Data-Monthly.xlsx")),
        None,
    )
    if not link or not link.startswith("https://thedocs.worldbank.org/"):
        raise ValueError("World Bank monthly workbook link missing")
    series = pink_sheet_rows(get(link).content, asof)
    return card(
        "thermal_benchmarks", "국제 발전탄 가격 · 뉴캐슬·리처즈베이", "USD/t",
        series, "monthly", "World Bank · Pink Sheet", WORLD_BANK, asof,
        "월평균, 미터톤 기준입니다. 호주 뉴캐슬은 6,000 kcal/kg 규격으로 2015년~2022년 1월 현물, "
        "2022년 2월부터 선물입니다. 남아공은 리처즈베이 NAR 6,000 kcal/kg 익월물 기준입니다. "
        "장기 이력의 세부 규격 변경은 Pink Sheet 품목 정의를 확인하세요.",
        75, frequency_label="월간 · 평균",
    )


def generation_rows(raw, asof):
    volumes = {name: [] for name in COUNTRIES.values()}
    shares = {name: [] for name in COUNTRIES.values()}
    for row in csv.DictReader(StringIO(raw)):
        name = COUNTRIES.get(row["ISO 3 code"])
        if not name or row["Electricity source"] != "Coal" or row["Area type"] != "Country or economy":
            continue
        day = date.fromisoformat(row["Date"]).isoformat()
        if day > asof:
            continue
        for target, column in ((volumes, "Generation (TWh)"), (shares, "Share of generation (%)")):
            if row[column]:
                value = float(row[column])
                if finite(value) and value >= 0:
                    target[name].append([day, value])
    return volumes, shares


def power_cards(asof):
    volume, share = generation_rows(get(EMBER_CSV).content.decode("utf-8-sig"), asof)
    generation = "전력 생산량 기준입니다. 석탄 사용량(톤)은 발전 효율과 연료 열량에 따라 달라집니다. 국가별 관측월은 차이가 있습니다."
    return [
        card("power_asia", "석탄 발전량 · 중국·인도", "TWh", {name: volume[name] for name in ("중국", "인도")},
             "monthly", "Ember · Monthly Electricity Data", EMBER, asof, generation, 145),
        card("power_us_korea_japan", "석탄 발전량 · 미국·한국·일본", "TWh",
             {name: volume[name] for name in ("미국", "한국", "일본")},
             "monthly", "Ember · Monthly Electricity Data", EMBER, asof, generation, 145),
        card("power_share", "국가별 석탄 발전 비중", "%", share, "monthly",
             "Ember · Monthly Electricity Data", EMBER, asof,
             "각 국가의 총발전량에서 석탄 발전이 차지하는 비중입니다. 전력 수입은 분모에서 제외됩니다. "
             "국가별 관측월은 차이가 있습니다.", 145),
    ]


def quarter_end(year, quarter):
    if quarter not in ("Q1", "Q2", "Q3", "Q4"):
        raise ValueError("Unexpected Queensland reporting quarter")
    month = int(quarter[1]) * 3
    year = int(year)
    return date(year, month, monthrange(year, month)[1]).isoformat()


def queensland_rows(raw, sheet_name, header):
    workbook = load_workbook(BytesIO(raw), read_only=True, data_only=True)
    try:
        cells = workbook[sheet_name].iter_rows(min_row=6, max_col=len(header), values_only=True)
        if next(cells, None) != header:
            raise ValueError(f"Unexpected Queensland headings: {sheet_name}")
        yield from (row for row in cells if any(value is not None for value in row))
    finally:
        workbook.close()


def queensland_production(raw, asof):
    header = ("Year", "Quarter", "Mine Type", "Coal type", "Total Net Output (tonnes)")
    totals = {label: defaultdict(float) for label in QLD_PRODUCTION_COAL.values()}
    for year, quarter, _, grade, tonnes in queensland_rows(raw, "Saleable Coal Production", header):
        if grade not in QLD_PRODUCTION_COAL:
            continue
        day = quarter_end(year, quarter)
        if day <= asof and finite(tonnes) and tonnes >= 0:
            totals[QLD_PRODUCTION_COAL[grade]][day] += tonnes
    return million_tonnes(totals)


def million_tonnes(totals):
    return {
        label: [[day, round(tonnes / 1e6, 4)] for day, tonnes in sorted(points.items())]
        for label, points in totals.items()
    }


def queensland_trade(raw, asof):
    header = ("Region", "Country", "Year", "Quarter", "Coal type", "Total Tonnes", "Total Sales Value (AUD)")
    weights = {label: defaultdict(float) for label in QLD_TRADE_COAL.values()}
    values = {label: defaultdict(float) for label in QLD_TRADE_COAL.values()}
    destinations = {label: defaultdict(float) for label in QLD_DESTINATIONS.values()}
    unpriced = set()
    for _, country, year, quarter, grade, tonnes, revenue in queensland_rows(raw, "Export by country and coal type", header):
        label = QLD_TRADE_COAL.get(grade)
        if not label:
            continue
        day = quarter_end(year, quarter)
        if day > asof or not finite(tonnes) or tonnes <= 0:
            continue
        weights[label][day] += tonnes
        if finite(revenue) and revenue > 0:
            values[label][day] += revenue
        else:
            unpriced.add((label, day))
        if grade == "Hard Coking Coal" and country in QLD_DESTINATIONS:
            destinations[QLD_DESTINATIONS[country]][day] += tonnes
    prices = {
        label: [[day, round(revenue / weights[label][day], 2)] for day, revenue in sorted(points.items())
                if (label, day) not in unpriced]
        for label, points in values.items()
    }
    return prices, million_tonnes(weights), million_tonnes(destinations)


def queensland_cards(asof):
    response = get(QLD_API, id="quarterly-coal-reports").json()
    links = {item["name"]: item["url"] for item in response["result"]["resources"]}
    names = ("Quarterly Coal Production", "Quarterly Coal Sales")
    for name in names:
        if not links[name].startswith("https://www.data.qld.gov.au/") or not links[name].endswith(".xlsx"):
            raise ValueError("Unexpected Queensland quarterly coal workbook link")
    production = queensland_production(get(links[names[0]]).content, asof)
    prices, exports, destinations = queensland_trade(get(links[names[1]]).content, asof)
    source = "호주 퀸즐랜드 주정부 · 분기 석탄 통계"
    return [
        card("qld_export_prices", "호주 퀸즐랜드 · 강점결탄·발전탄 수출단가", "AUD/t",
             prices, "quarterly", source, QLD, asof,
             "품목별 수출 판매금액(AUD)을 수출량(미터톤)으로 나눈 실현단가입니다. "
             "계약 조건과 품질·수출국 구성의 영향을 받는 분기 평균이며 현물 벤치마크와 별개입니다.", 195),
        card("qld_production", "호주 퀸즐랜드 · 판매 가능 석탄 생산량", "백만 톤",
             production, "quarterly", source, QLD, asof,
             "채굴 원탄에서 선별·처리한 뒤 판매 가능한 순생산량입니다. 노천과 지하광산을 합산합니다. "
             "별도 공표된 미분탄주입용 석탄(PCI)은 제철탄 선에서 제외합니다.", 195),
        card("qld_exports", "호주 퀸즐랜드 · 강점결탄·발전탄 수출량", "백만 톤",
             exports, "quarterly", source, QLD, asof,
             "주정부 수출 신고자료에서 강점결탄과 발전탄의 목적지별 물량을 합산했습니다. "
             "반연질 점결탄과 PCI는 별도 품목입니다.", 195),
        card("qld_hcc_destinations", "호주 퀸즐랜드 강점결탄 · 주요 수출국별 물량", "백만 톤",
             destinations, "quarterly", source, QLD, asof,
             "인도·일본·한국·중국이 퀸즐랜드에서 받은 강점결탄 물량입니다. "
             "통계에 해당 목적지가 없는 분기는 공란이며, 각국의 전체 강점결탄 수입량과 범위가 다릅니다.", 195),
    ]


def stock_card(key, spec, now, asof):
    name, ticker, currency, since, exposure = spec
    symbol = quote(ticker, safe="")
    params = {
        "period1": int(datetime.fromisoformat(since).replace(tzinfo=timezone.utc).timestamp()) - 86400,
        "period2": int(now.timestamp()), "interval": "1d", "events": "splits",
    }
    for host in ("query1", "query2"):
        try:
            payload = get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{symbol}", **params).json()
            meta = payload["chart"]["result"][0]["meta"]
            if meta.get("instrumentType") != "EQUITY":
                raise ValueError("Expected listed equity")
            rows, _, _ = price_rows(payload, ticker, currency, asof, now.timestamp(), since)
            return card(
                key, f"{name} · {ticker}", f"{currency}/주", {ticker: rows}, "daily", "Yahoo Finance",
                f"https://finance.yahoo.com/quote/{symbol}/history/", asof,
                f"{exposure} 거래소 현지 통화 기준 일별 종가입니다. 주식분할을 반영하며 배당은 포함하지 않습니다.",
                10, frequency_label="일별 · 종가",
            )
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as error:
            last_error = error
    raise ValueError(f"Unable to obtain {ticker} closes") from last_error


def validate_series(doc, previous, asof):
    if (date.fromisoformat(asof) - date.fromisoformat(doc["updated"])).days > doc["data_stale_days"]:
        raise ValueError("Source observation is stale")
    for label, rows in doc["series"].items():
        dates = [day for day, _ in rows]
        if len(dates) < 24 or dates != sorted(set(dates)) or dates[-1] > asof:
            raise ValueError(f"Incomplete or invalid observations for {label}")
        old = previous.get("series", {}).get(label)
        if old and (dates[0] > old[0][0] or dates[-1] < old[-1][0]):
            raise ValueError(f"History regressed for {label}")


def collect():
    now = datetime.now(timezone.utc)
    asof = now.astimezone(KST).date().isoformat()
    missing = []
    delayed = []
    latest = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        batches = [
            (("thermal_benchmarks",), pool.submit(lambda: [thermal_prices(asof)])),
            (("power_asia", "power_us_korea_japan", "power_share"), pool.submit(power_cards, asof)),
            (("qld_export_prices", "qld_production", "qld_exports", "qld_hcc_destinations"),
             pool.submit(queensland_cards, asof)),
        ]
        for key, spec in STOCKS.items():
            batches.append(((key,), pool.submit(lambda k, s: [stock_card(k, s, now, asof)], key, spec)))
        for keys, future in batches:
            previous = {key: load(OUT / f"{key}.json", {}) for key in keys}
            try:
                docs = future.result()
                for doc in docs:
                    validate_series(doc, previous[doc["id"]], asof)
            except (requests.RequestException, BadZipFile, OSError, ValueError, KeyError, IndexError, TypeError) as error:
                print(f"::warning::{', '.join(keys)} 조회 지연 ({type(error).__name__}): {error}", flush=True)
                delayed.extend(keys)
                for key, doc in previous.items():
                    if not doc.get("series"):
                        missing.append(key)
                        continue
                    latest.append(doc["updated"])
                    doc["collection_status"] = {
                        "ok": False, "checked": asof, "message": "조회 지연 · 마지막 확인 이력 표시",
                    }
                    save(OUT / f"{key}.json", doc)
                continue
            for doc in docs:
                doc["collection_status"] = {"ok": True, "checked": asof, "message": "공개 원문 조회 완료"}
                save(OUT / f"{doc['id']}.json", doc)
                latest.append(doc["updated"])
                print(doc["id"], [(name, len(rows), rows[-1]) for name, rows in doc["series"].items()], flush=True)
    if missing:
        raise RuntimeError(f"No verified data for: {', '.join(missing)}")
    save(OUT / "status.json", {
        "updated": max(latest), "fetched_at": now.isoformat(timespec="seconds"),
        "delayed": delayed,
    })


if __name__ == "__main__":
    collect()
