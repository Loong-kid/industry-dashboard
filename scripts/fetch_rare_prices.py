"""Archive AC-REI daily oxide ranges and join KOMIS and ECB on the observation day."""
import json
import re
from datetime import date, datetime, timezone
from pathlib import Path
from uuid import UUID

import requests
from bs4 import BeautifulSoup

from fetch_game_fx import SOURCE, parse_rates

BASE = "https://www.ac-rei.org.cn"
DIR = Path(__file__).resolve().parents[1] / "data" / "commodities"
OUT = DIR / "comm_rare_prices.json"
# AC-REI code, symbol, oxide, minimum purity, KOMIS file suffix.
OXIDES = [
    ("R001", "La", "镧", "99", "komis_lanthanum_813"),
    ("R004", "Ce", "铈", "99", "komis_cerium_802"),
    ("R005", "Pr", "镨", "99", "praseodymium"),
    ("R006", "Nd", "钕", "99", "neodymium"),
    ("R008", "Sm", "钐", "99.9", "komis_samarium_804"),
    ("R009", "Eu", "铕", "99", "komis_europium_808"),
    ("R010", "Gd", "钆", "99", "komis_gadolinium_809"),
    ("R012", "Tb", "铽", "99.9", "terbium"),
    ("R013", "Dy", "镝", "99", "dysprosium"),
    ("R014", "Ho", "钬", "99.5", "komis_holmium_811"),
    ("R015", "Er", "铒", "99", "komis_erbium_810"),
    ("R016", "Yb", "镱", "99.99", "komis_ytterbium_9005221"),
    ("R017", "Lu", "镥", "99.9", "komis_lutetium_807"),
    ("R018", "Y", "钇", "99.999", "komis_yttrium_805"),
    ("R033", "Sc", "钪", "99.5", "komis_scandium_812"),
]


def publication(html, index_day):
    issues = {}
    for node in BeautifulSoup(html, "html.parser").select(".card_title_desc[title]"):
        stamp = re.fullmatch(r"(\d{4})年(\d{1,2})月(\d{1,2})日主要稀土产品价格", node["title"])
        if stamp:
            key = re.search(r'view\("([0-9a-f-]+)"\)', node["onclick"])[1]
            issues[date(*map(int, stamp.groups())).isoformat()] = str(UUID(key))
    if not issues or max(issues) != index_day:
        raise ValueError("AC-REI bulletin and daily index dates disagree")
    return issues[index_day]


def ranges(rows):
    def clean(value):
        return BeautifulSoup(value, "html.parser").get_text(strip=True)

    items = {clean(item["code"]): item for item in rows}
    if len(items) != len(rows):
        raise ValueError("Duplicate AC-REI code")
    result = {}
    for code, sym, name, purity, _ in OXIDES:
        item = items[code]
        if clean(item["name"]) != "氧化" + name or clean(item["fspec"]) != f"≥{purity}%":
            raise ValueError(f"Changed AC-REI specification for {sym}")
        low, high = map(float, clean(item["price"]).replace(",", "").split("~"))
        if not 0 < low <= high < float("inf"):
            raise ValueError(f"Bad range for {sym}")
        result[sym] = [low, high]
    return result


def latest():
    with requests.Session() as session:
        session.headers.update({"User-Agent": "Mozilla/5.0", "Referer": BASE + "/",
                                "X-Requested-With": "XMLHttpRequest"})

        def get(path):
            response = session.get(BASE + path, timeout=35)
            response.raise_for_status()
            return response

        html = get("/").content.decode("utf-8")
        day = get("/price/priceIndex.json").json()["data"]["priceIndex"][-1]["baseName"]
        article = publication(html, day)
        rows = get("/price/loadGridData.json?page=1&limit=10").json()["data"]
        return day, {"article": article, "cny": ranges(rows)}


def komis():
    specs, quotes = {}, {}
    for _, sym, _, purity, suffix in OXIDES:
        doc = json.loads((DIR / f"comm_{suffix}.json").read_bytes())
        ref = doc["komis_info"]["prcCrtr"]
        match = re.fullmatch(r"[A-Za-z]+ Oxide ([0-9.]+)%min (FOB|EXW) China", ref)
        if not match:
            raise ValueError(f"Unexpected KOMIS specification {ref}")
        specs[sym] = dict(purity=purity, komisPurity=match[1], basis=match[2])
        factor = {"USD/kg": 1, "USD/t": 1000}[doc["unit"]]
        points, = doc["series"].values()
        quotes[sym] = {day: round(price / factor, 6) for day, price in points if price and price > 0}
    return specs, quotes


def merge(history, day, issue, rates, quotes):
    if history and day < max(history):
        raise ValueError("Stale AC-REI bulletin")
    history[day] = {**history.get(day, {}), **issue}
    # Revisit older dates when KOMIS and ECB publish later than the bulletin.
    for stamp, record in history.items():
        if rate := rates.get(stamp, {}).get("CNY"):
            record["cnyPerUsd"] = round(rate, 8)
        record.setdefault("usd", {}).update({sym: points[stamp] for sym, points in quotes.items()
                                             if stamp in points})


def main():
    old = json.loads(OUT.read_bytes()) if OUT.exists() else {}
    history = old.get("history", {})
    specs, quotes = komis()
    if old.get("specs", specs) != specs:
        raise ValueError("Review changed specifications before combining history")
    day, issue = latest()
    response = requests.get(SOURCE, timeout=60)
    response.raise_for_status()
    merge(history, day, issue, parse_rates(response.content), quotes)
    doc = dict(id=OUT.stem, name="희토류 산화물 내수·수출 가격", frequency="daily", updated=day,
               fetched=datetime.now(timezone.utc).isoformat(timespec="seconds"), specs=specs, history=history)
    temp = OUT.with_suffix(".tmp")
    temp.write_text(json.dumps(doc, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temp.replace(OUT)
    print(day, len(history), "bulletins,", len(history[day]["usd"]), "KOMIS quotes")


if __name__ == "__main__":
    main()
