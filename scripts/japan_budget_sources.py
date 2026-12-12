"""Japan's general account, from the Ministry of Finance budget and settlement archives."""
import csv
import io
import re
import unicodedata
import zipfile
from collections import defaultdict
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from openpyxl import load_workbook

from national_budget_sources import today

MOF = "https://www.mof.go.jp/policy/budget/"
ARCHIVE = "https://www.bb.mof.go.jp/archive/"
STATISTICS = MOF + "reference/statistics/"
THOUSAND_YEN_PER_TRILLION = 10**9
YEN_PER_TRILLION = 10**12
FIRST_YEAR = 2014

# Classification codes in the Ministry's budget book and settlement CSVs.
SECTORS = {
    "social": ("사회보장", ("社会保障関係費",), range(2, 9)),
    "education": ("교육·과학", ("文教及び科学振興費",), range(11, 17)),
    "debt": ("국채비", ("国債費",), (20,)),
    "pensions": ("은급·유족 원호", ("恩給関係費",), range(25, 30)),
    "local": ("지방교부세·교부금", ("地方交付税交付金", "地方特例交付金"), (31, 32)),
    "defense": ("방위", ("防衛関係費",), (35,)),
    "works": ("공공사업", ("公共事業関係費",), range(41, 50)),
    "cooperation": ("국제 경제협력", ("経済協力費",), (50,)),
    "sme": ("중소기업 지원", ("中小企業対策費",), (60,)),
    "energy": ("에너지 대책", ("エネルギー対策費",), (63,)),
    "food": ("식량 안정공급", ("食料安定供給関係費",), (65,)),
    "other": ("기타 경비", ("その他の事項経費",), (95,)),
    "reserve": ("예비비", ("予備費",), (93, 94, 98)),
}
SECTOR_BY_CODE = {code: sector for sector, (_, _, codes) in SECTORS.items() for code in codes}
SECTOR_BY_LABEL = {label: sector for sector, (_, labels, _) in SECTORS.items() for label in labels}
AGENCIES = {
    "皇室費": "황실비", "国会": "국회", "裁判所": "법원", "会計検査院": "회계검사원",
    "内閣": "내각", "内閣府": "내각부", "デジタル庁": "디지털청", "復興庁": "부흥청",
    "防災庁": "방재청", "こども家庭庁": "아동가정청", "総務省": "총무성", "法務省": "법무성",
    "外務省": "외무성", "財務省": "재무성", "文部科学省": "문부과학성", "厚生労働省": "후생노동성",
    "農林水産省": "농림수산성", "経済産業省": "경제산업성", "国土交通省": "국토교통성",
    "環境省": "환경성", "防衛省": "방위성",
}


def compact(value):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(value if value is not None else "")))


def era_year(title):
    match = re.fullmatch(r"(H|R|平成|令和)(元|[0-9]+)", compact(title))
    if not match:
        return None
    era, year = match.groups()
    return (1988 if era in {"H", "平成"} else 2018) + (1 if year == "元" else int(year))


def yen_amount(value):
    return 0 if compact(value) in {"-", "―", "ー", ""} else int(value)


def published_budgets(raw):
    """Read Table 19(2), keeping the initial and post-supplement totals separate."""
    book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    result = {}
    try:
        for sheet in book.worksheets:
            year = era_year(sheet.title)
            if year is None or year < FIRST_YEAR:
                continue
            rows = list(sheet.values)
            header = [compact(cell) for cell in rows[2]]
            columns = [header.index("当初予算"), header.index("計")]
            amounts = [defaultdict(int), defaultdict(int)]
            parent = None
            for row in rows[3:]:
                label = compact(row[1])
                if label == "合計":
                    totals = [yen_amount(row[col]) for col in columns]
                    break
                if label == "計":
                    label, parent = parent, None
                elif label in SECTOR_BY_LABEL and row[columns[0]] is None:
                    parent = label
                    continue
                sector = SECTOR_BY_LABEL.get(label)
                if label and label.endswith("予備費"):
                    sector = "reserve"
                if sector:
                    for values, col in zip(amounts, columns):
                        values[sector] += yen_amount(row[col])
            else:
                raise ValueError(f"Japan FY{year}: missing general-account total")
            for values, total in zip(amounts, totals):
                if set(values) != SECTORS.keys() or sum(values.values()) != total:
                    raise ValueError(f"Japan FY{year}: Table 19 sectors do not reconcile")
            result[year] = amounts
    finally:
        book.close()
    return result


def archive_url(year):
    era = f"heisei{year-1988}" if year < 2019 else f"reiwa{year-2018}"
    return ARCHIVE + era + ".html"


def archive_link(client, year, book_code, recent):
    url = archive_url(year)
    archive = BeautifulSoup(client.get(f"jp-archive-{year}.html", url, refresh=recent), "html.parser")
    path = f"/server/{year}/csv/DL{year}{book_code}.zip"
    return next((urljoin(url, link["href"]) for link in archive.select("a[href]") if link["href"].endswith(path)), None)


def budget_book(raw, year, actual):
    """Aggregate detail at appropriation-item level and return yen amounts."""
    code = "77001" if actual else "11001"
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        expenditures, receipts = (
            csv.DictReader(io.StringIO(archive.read(f"DL{year}{code}{suffix}.csv").decode("utf-8-sig")))
            for suffix in ("b", "a")
        )
        expenditure = "支出済歳出額(円)" if actual else expenditures.fieldnames[11]
        revenue = "収納済歳入額(円)" if actual else receipts.fieldnames[9]
        if not actual and (not expenditure.startswith(("平成", "令和")) or "要求額" not in expenditure
                           or not revenue.startswith(("平成", "令和")) or "予算額" not in revenue):
            raise ValueError(f"Japan FY{year}: unexpected budget-book columns")
        scale = 1 if actual else 1000
        by_sector = defaultdict(int)
        by_item = defaultdict(int)
        by_receipt = defaultdict(int)
        for row in expenditures:
            amount = yen_amount(row[expenditure]) * scale
            if not amount:
                continue
            sector = SECTOR_BY_CODE[int(row["主要経費別分類コード"])]
            by_sector[sector] += amount
            by_item[sector, row["所管"], row["組織"], row["項名"]] += amount
        for row in receipts:
            by_receipt[row["部名"]] += yen_amount(row[revenue]) * scale
    if sum(by_sector.values()) < 50 * YEN_PER_TRILLION or not by_receipt.get("公債金"):
        raise ValueError(f"Japan FY{year}: incomplete general account")
    if not actual and sum(by_receipt.values()) != sum(by_sector.values()):
        raise ValueError(f"Japan FY{year}: budget-book receipts and spending differ")
    return by_sector, by_item, by_receipt


def mof_outlooks(client, budget_year):
    url = MOF + f"topics/outlook/sy{budget_year}a.htm"
    soup = BeautifulSoup(client.get(f"jp-outlook-{budget_year}.html", url, refresh=True), "html.parser")
    date = re.search(r"令和(\d+)年(\d+)月", compact(soup.get_text()))
    if not date:
        raise ValueError("Missing MoF scenario publication date")
    published = f"{2018 + int(date[1])}-{int(date[2]):02d}"
    outlooks = []
    for case, table in enumerate(soup.select("table.table1a")[:2], 1):
        heading = table.find_previous(["h2", "h3"])
        growth = re.search(r"([\d.]+)%", compact(heading.get_text())) if heading else None
        if not growth:
            raise ValueError("Missing MoF scenario growth assumption")
        columns = re.findall(r"(20\d{2})年度", compact(table.find_all("tr")[1].get_text()))
        series = {}
        for metric, marker in (("spending", "6"), ("revenue", "10"), ("balance", "11")):
            cell = table.select_one(f'img[alt="{marker}"]').find_parent(["td", "th"])
            values = [float(td.get_text(strip=True)) for td in cell.find_next_siblings("td")]
            if len(values) != len(columns):
                raise ValueError("Japan outlook year/value misalignment")
            # The published difference is spending minus non-bond receipts.
            series[metric] = {y: (-v if metric == "balance" else v) for y, v in zip(columns, values)
                              if int(y) >= budget_year}
        outlooks.append(dict(
            id=f"mof-{budget_year}-{case}", label=f"명목 성장률 {growth[1]}% · {budget_year}년도판",
            publication_date=published, series=series,
            base_note="재무성의 일반회계 시산입니다. 기준연도의 정부안과 이후 3년의 가정별 전망을 표시합니다.",
        ))
    return url, outlooks


def collect_jp(client):
    budgets = published_budgets(client.get("jp-table-19b.xlsx", STATISTICS + "19b.xlsx", refresh=True))
    current = int(today()[:4])
    totals = {b: {} for b in ("approved", "supplemented", "actual")}
    sectors = {sid: dict(id=sid, name=name, values={b: {} for b in totals}) for sid, (name, _, _) in SECTORS.items()}
    macro = {metric: {} for metric in ("spending", "revenue", "balance")}
    programs = {}
    account_sources = {b: {} for b in ("approved", "actual")}

    def add_totals(basis, year, values, divisor):
        totals[basis][year] = sum(values.values()) / divisor
        for sid in sectors:
            sectors[sid]["values"][basis][year] = values.get(sid, 0) / divisor

    for fiscal_year, amounts in sorted(budgets.items()):
        year = str(fiscal_year)
        recent = fiscal_year >= current - 1
        for basis, values in zip(("approved", "supplemented"), amounts):
            add_totals(basis, year, values, THOUSAND_YEN_PER_TRILLION)
        for basis, book in (("approved", "11001"), ("actual", "77001")):
            actual = basis == "actual"
            if actual and fiscal_year >= current:
                continue
            link = archive_link(client, fiscal_year, book, recent)
            if link is None and actual and fiscal_year == current - 1:
                continue
            if link is None:
                raise ValueError(f"Japan FY{year}: missing {basis} archive CSV")
            by_sector, by_item, receipts = budget_book(
                client.get(f"jp-{basis}-{year}.zip", link, refresh=recent), fiscal_year, actual,
            )
            account_sources[basis][year] = archive_url(fiscal_year)
            if actual:
                add_totals(basis, year, by_sector, YEN_PER_TRILLION)
                non_bond = sum(receipts.values()) - receipts["公債金"]
                macro["spending"][year] = totals[basis][year]
                macro["revenue"][year] = non_bond / YEN_PER_TRILLION
                macro["balance"][year] = (non_bond - sum(by_sector.values())) / YEN_PER_TRILLION
            elif any(by_sector.get(sid, 0) != amount * 1000 for sid, amount in amounts[0].items()):
                raise ValueError(f"Japan FY{year}: approved budget archive and Table 19 disagree")
            for key, value in by_item.items():
                sid, agency, bureau, name = key
                program = programs.setdefault(key, dict(
                    sector=sid, agency=AGENCIES.get(agency, agency), bureau=bureau, name=name,
                    values={b: {} for b in account_sources},
                ))
                program["values"][basis][year] = value / YEN_PER_TRILLION

    outlook_url, outlooks = mof_outlooks(client, max(budgets))
    doc = dict(
        id="jp", name="일본", scope="일본 중앙정부 · 일반회계", unit="조 엔", currency="JPY",
        fiscal_note="4월 1일~다음 해 3월 31일", default_basis="approved",
        basis=[
            dict(id="approved", label="국회확정 본예산", note="국회에서 성립한 일반회계 당초예산입니다."),
            dict(id="supplemented", label="추경 반영 예산", note="성립한 보정예산을 반영한 연도별 일반회계 예산입니다."),
            dict(id="actual", label="결산", note="일반회계 세출 결산의 실제 지출액입니다."),
        ],
        totals=totals, sectors=list(sectors.values()), macro=macro, outlooks=outlooks, account_sources=account_sources,
        metric_labels=dict(spending="총지출", revenue="국채 수입을 뺀 세입", balance="국채 수입을 뺀 세입 − 지출"),
        sources=[
            dict(id="budget", label="일본 재무성 · 예산서·결산서 연도별 원문", url=ARCHIVE),
            dict(id="statistics", label="일본 재무성 · 재정통계 제19표(2) 당초·보정 예산", url=STATISTICS + "19b.xlsx"),
            dict(id="outlook", label="일본 재무성 · 후년도 세출·세입 시산", url=outlook_url),
        ],
        notes=[
            "일반회계만 집계합니다. 특별회계와 지방정부 예산은 별도 범위입니다.",
            "재무성 주요 경비 분류에서 지방교부세와 지방특례교부금은 한 행으로 합쳤습니다. 일반·목적별 예비비도 합산했습니다.",
            "본예산과 결산의 상세는 예산서·결산서의 소관과 항(項) 단위로 집계합니다. 세부 항목명은 원문 일본어를 사용합니다.",
            "결산 세입은 국채 수입을 제외한 값으로, 전년도 잉여금이 포함될 수 있습니다. 세입과 지출의 차이는 기초재정수지와 정의가 다릅니다.",
        ],
    )
    return doc, dict(programs=list(programs.values()), source_url=ARCHIVE)
