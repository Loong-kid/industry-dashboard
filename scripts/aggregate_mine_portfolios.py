"""Build the commodity company mine portfolios from reviewed filings and the copper register."""
import json
import math
from datetime import date
from pathlib import Path

from aggregate_copper_mines import LB_TO_T

ROOT = Path(__file__).resolve().parents[1]
COPPER_TO_TONNES = {"t Cu": 1, "kt Cu": 1000, "Mt Cu": 1e6,
                    "million lb Cu": 1e6 * LB_TO_T, "billion lb Cu": 1e9 * LB_TO_T}
STATUSES = {"operating", "ramp_up", "construction", "development", "suspended",
            "closed", "exited", "unconfirmed"}
FIELDS = ("production", "reserves", "production_extra", "reserves_extra")


def fact(raw, defaults, field):
    if raw is None:
        return None
    data = {**defaults, **(raw if isinstance(raw, dict) else {"value": raw})}
    value, unit = data["value"], data["unit"]
    if type(value) not in (float, int) or not math.isfinite(value) or value < 0:
        raise ValueError(f"Invalid {field} value: {value}")
    if unit in COPPER_TO_TONNES:
        target = "kt Cu" if field.startswith("production") else "Mt Cu"
        digits = 3 if target == "kt Cu" else 4
        data.update(value=round(value * COPPER_TO_TONNES[unit] / COPPER_TO_TONNES[target], digits), unit=target)
    return data


def copy_from_copper_register(mine, owner, group, annual_date):
    def refs(ids):
        return [f"register-{key}" for key in ids]

    def source_fact(raw):
        if raw is None:
            return None
        return {key: raw[key] for key in ("value", "unit", "basis", "date", "locator")} | {"sources": refs(raw["sources"])}

    current = next((p for p in mine["production"] if p["date"] == annual_date), None)
    key = mine["id"]
    return {
        "id": key, "name": mine["name"], "country": mine["country"], "status": mine["status"],
        "stake": owner["pct"], "ownership_date": mine["ownership_date"], "status_date": mine["status_date"],
        "note": group.get("register_notes", {}).get(key, ""),
        "sources": refs([*mine["ownership_sources"], *mine["status_sources"]]),
        "production": source_fact(current),
        "reserves": group.get("reserve_overrides", {}).get(key, source_fact(mine.get("reserves"))),
        "reserves_extra": group.get("equity_reserves", {}).get(key),
    }


def build(ledger, register, metal):
    reviewed = ledger["reviewed"]
    annual_date = ledger["annual_date"]
    sources = {**ledger["sources"], **{f"register-{key}": value for key, value in register["sources"].items()}}
    rows, companies, active_sources = [], [], set()
    for group in (g for g in ledger["groups"] if g["metal"] == metal):
        ticker = group["ticker"]
        companies.append({"ticker": ticker, "name": group["name"]})
        original_rows = []
        if group.get("register_owner"):
            for mine in register["rows"]:
                owner = next((o for o in mine["owners"] if o["name"] == group["register_owner"]), None)
                if owner:
                    original_rows.append(copy_from_copper_register(mine, owner, group, annual_date))
            if not original_rows:
                raise ValueError(f"No register assets matched {ticker}")
        original_rows.extend(group["rows"])
        seen = set()
        for original in original_rows:
            row = {**original, "company": ticker}
            row.setdefault("ownership_date", annual_date)
            if row["id"] in seen or row["status"] not in STATUSES:
                raise ValueError(f"Duplicate row or invalid status: {ticker}/{row['id']}")
            seen.add(row["id"])
            stake = row.get("stake")
            if stake is not None and (type(stake) not in (int, float) or not 0 < stake <= 100):
                raise ValueError(f"Invalid stake for {row['id']}")
            for key in ("ownership_date", "status_date"):
                if row.get(key) and date.fromisoformat(row[key]) > date.fromisoformat(reviewed):
                    raise ValueError(f"Future {key} for {row['id']}")
            row.setdefault("sources", list(dict.fromkeys(
                group.get("production_defaults", {}).get("sources", [])
                + group.get("reserve_defaults", {}).get("sources", []))))
            active_sources.update(row["sources"])
            if not row["sources"]:
                raise ValueError(f"Missing ownership source for {row['id']}")
            for field in FIELDS:
                defaults = group.get("production_defaults" if field.startswith("production") else "reserve_defaults", {})
                item = fact(row.get(field), defaults, field)
                row[field] = item
                if item:
                    if not item["sources"] or not item["basis"] or date.fromisoformat(item["date"]) > date.fromisoformat(reviewed):
                        raise ValueError(f"Invalid fact or source for {row['id']}/{field}")
                    if field.startswith("production") and item["date"] != annual_date:
                        raise ValueError(f"Unexpected production period for {row['id']}")
                    active_sources.update(item["sources"])
            rows.append(row)
    if not rows or any(not sources[key]["url"].startswith("https://") for key in active_sources):
        raise ValueError(f"No verified rows or unsupported source in {metal}")
    label = {"gold": "금", "copper": "구리"}[metal]
    return {
        "id": f"{metal}_mine_portfolios", "name": f"{label} 광산별 생산량·매장량",
        "updated": reviewed, "fetched": reviewed, "manual": True, "metal": metal,
        "annual_date": annual_date, "source": "기업 연차·기술 공시 및 운영사 자료",
        "companies": companies, "rows": rows,
        "sources": {key: sources[key] for key in sorted(active_sources)},
    }


def read(path):
    return json.loads((ROOT / path).read_bytes())


def main():
    ledger, register = read("manual/mine_portfolios.json"), read("manual/copper_mines.json")
    for metal in ("gold", "copper"):
        doc = build(ledger, register, metal)
        path = ROOT / "data" / "commodities" / f"{doc['id']}.json"
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"{metal}: {len(doc['rows'])} assets / {len(doc['companies'])} companies")


if __name__ == "__main__":
    main()
