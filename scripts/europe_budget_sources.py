"""German federal budgets and the EU's annual commitment and payment budgets."""
import io
import re
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from openpyxl import load_workbook

from national_budget_sources import ROOT, load, number, today

MANUAL = ROOT / 'manual/national-budget'
DE_LAW = 'https://www.gesetze-im-internet.de/hg_{year}/'
DE_HISTORY_START = 2010
DE_NAMES = {
    '01': '연방대통령실', '02': '연방하원', '03': '연방상원', '04': '연방총리실',
    '05': '외교부', '06': '내무부', '07': '법무·소비자보호부', '08': '재무부',
    '09': '경제·산업', '10': '농업·식품', '11': '노동·사회부',
    '12': '교통·인프라', '14': '국방부', '15': '보건부', '16': '환경·기후',
    '17': '가족·여성·청소년', '19': '연방헌법재판소', '20': '연방감사원',
    '21': '개인정보·정보공개위원', '22': '독립감독위원회', '23': '경제협력·개발부',
    '24': '디지털·행정현대화부', '25': '주택·도시개발·건설부',
    '30': '교육·연구·기술', '32': '연방채무', '60': '일반재정관리',
}
DE_COST_TYPES = (
    ('personnel', '인건비'), ('administration', '행정 운영비'),
    ('procurement', '군수품 조달·시설'), ('debt', '채무 상환 관련 지출'),
    ('grants', '보조금·이전지출(비투자)'), ('investment', '투자 지출'),
    ('financing', '특별 금융 지출'),
)
DE_FUNDS = {
    'military': ('Bundeswehr', '연방군 특별기금'),
    'infrastructure': ('Infrastruktur und Klimaneutralität', '인프라·기후중립 특별기금'),
    'climate': ('Klima- und Transformationsfonds', '기후·전환기금'),
    'recovery': ('Aufbauhilfe 2021', '2021년 재건지원기금'),
}
EU_SOURCE = 'https://commission.europa.eu/strategy-and-policy/eu-budget/how-it-works/annual-lifecycle/figures-2021-2027_en'
EU_BASES = ('commitments', 'payments')
EU_HEADINGS = {
    '1': '단일시장·혁신·디지털', '2': '결속·회복력·가치', '3': '천연자원·환경',
    '4': '이주·국경관리', '5': '안보·국방', '6': '인접국·대외협력',
    '7': 'EU 공공행정', 'special': '특별 수단·한도 외 지출',
}
EU_DETAILS = {
    '01': ('1', '연구·혁신'), '02': ('1', '유럽 전략 투자'), '03': ('1', '단일시장'),
    '04': ('1', '우주'), '05': ('2', '지역개발·결속'), '06': ('2', '회복·복원력'),
    '07': ('2', '인적 투자·사회 결속·가치'), '08': ('3', '농업·해양 정책'),
    '09': ('3', '환경·기후 행동'), '10': ('4', '이주'), '11': ('4', '국경 관리'),
    '12': ('5', '안보'), '13': ('5', '국방'), '14': ('6', '대외 활동'),
    '15': ('6', 'EU 가입 준비 지원'), 'schools': ('7', '유럽 학교'),
    'ukraine': ('special', '우크라이나 지원 기금'),
}


def german_integer(value):
    value = re.sub(r'\s+', '', value).replace('−', '-').replace('–', '-')
    return 0 if value == '-' else int(value)


def german_tables(raw, year):
    soup = BeautifulSoup(raw, 'html.parser')
    tables = [
        [[cell.get_text(' ', strip=True) for cell in row.find_all(['td', 'th'])]
         for row in table.find_all('tr')]
        for table in soup.find_all('table')
    ]
    summary = next(rows for rows in tables if rows and rows[0][:3] == ['Epl.', 'Bezeichnung', 'Summe Ausgaben'])
    if summary[1][:2] != [str(year), str(year - 1)]:
        raise ValueError('Unexpected German budget years')
    total_row = next(row for row in summary if row[:2] == ['', 'Ausgaben'])
    organizations = {row[0]: row[1] for row in summary[4:] if re.fullmatch(r'\d{2}', row[0])}
    values = [{row[0]: german_integer(row[column]) for row in summary if row[0] in organizations}
              for column in (2, 3)]
    totals = [german_integer(total_row[column]) for column in (2, 3)]
    if any(sum(amounts.values()) != total for amounts, total in zip(values, totals)):
        raise ValueError('German ministry appropriations do not reconcile')

    operating = next(rows for rows in tables if rows and rows[0][:2] == ['Epl.', 'Bezeichnung'] and
                     rows[0][2].startswith('Personal-'))
    other = next(rows for rows in tables if rows and rows[0][:2] == ['Epl.', 'Bezeichnung'] and
                 rows[0][2].startswith('Zuweisungen und Zuschüsse'))
    if operating[1] != [str(year)] * 4 or other[1] != [str(year)] * 3:
        raise ValueError('Unexpected German budget detail years')
    detail = {row[0]: [german_integer(x) for x in row[2:]] for row in operating if row[0] in organizations}
    for row in other:
        if row[0] in organizations:
            detail[row[0]].extend(german_integer(x) for x in row[2:])
    if any(len(detail[code]) != len(DE_COST_TYPES) or sum(detail[code]) != amount for code, amount in values[0].items()):
        raise ValueError('German budget cost types do not reconcile')
    return organizations, values, totals, detail


def german_funds(raw, total):
    body = BeautifulSoup(raw, 'html.parser').get_text(' ', strip=True)
    amounts = re.findall(r'([\d\s]+) Euro festgestellt', body)
    if not amounts or german_integer(amounts[0]) != total * 1000:
        raise ValueError('German budget law and annex totals differ')
    funds = {}
    for key, (title, _) in DE_FUNDS.items():
        match = re.search(f'„{re.escape(title)}“[^.]+?([0-9][0-9\\s]+) Euro festgestellt', body)
        if match:
            funds[key] = german_integer(match[1]) // 1000
    return funds


def collect_de(client):
    ref = load(MANUAL / 'de_reference.json')
    adopted = ref['parliament']
    history = load(MANUAL / 'de_budget_history.json')
    if list(map(int, history)) != list(range(DE_HISTORY_START, 2026)):
        raise ValueError('German gazette history is incomplete')
    totals, values, costs, sources_by_year = {}, {}, {}, {}
    statuses, funds = {}, {}
    for year, record in history.items():
        values[year], totals[year] = record['ministry_eur_thousand'], record['total_eur_thousand']
        if sum(values[year].values()) != totals[year]:
            raise ValueError(f'German gazette ministries do not reconcile for {year}')
        if 'costs_eur_thousand' in record:
            costs[year] = record['costs_eur_thousand']
            if costs[year].keys() != values[year].keys() or any(
                len(costs[year][code]) != len(DE_COST_TYPES) or sum(costs[year][code]) != amount
                for code, amount in values[year].items()
            ):
                raise ValueError(f'German gazette cost types do not reconcile for {year}')
        if record.get('special_funds_eur_thousand'):
            funds[year] = record['special_funds_eur_thousand']
        sources_by_year[year] = record['source']

    german_names = {}
    for year in range(2026, max(adopted['year'], int(today()[:4]) + 1) + 1):
        base = DE_LAW.format(year=year)
        try:
            annex = client.get(f'de-annex-{year}.html', base + 'anlage.html', refresh=True)
        except FileNotFoundError:
            if not client.offline or year == 2026:
                raise
            continue
        except requests.HTTPError as error:
            if year == 2026 or error.response is None or error.response.status_code != 404:
                raise
            continue
        names, amounts, published, detail = german_tables(annex, year)
        law = client.get(f'de-law-{year}.html', base + '__1.html', refresh=True)
        german_names.update(names)
        values.setdefault(str(year - 1), amounts[1])
        totals.setdefault(str(year - 1), published[1])
        sources_by_year.setdefault(str(year - 1), base + 'anlage.html')
        values[str(year)], totals[str(year)], costs[str(year)] = amounts[0], published[0], detail
        sources_by_year[str(year)] = base + 'anlage.html'
        funds[str(year)] = german_funds(law, published[0])

    year = str(adopted['year'])
    if year not in totals:
        values[year], totals[year] = adopted['ministry_eur_thousand'], adopted['total_eur_thousand']
        funds[year], sources_by_year[year] = adopted['special_funds_eur_thousand'], adopted['source']
        statuses[year] = '연방하원 의결안'

    sectors, programs = [], []
    for code in sorted(set().union(*values.values())):
        original = german_names.get(code, '')
        label = DE_NAMES.get(code) or original or f'예산 항목 {code}'
        sectors.append(dict(id=code, name=label, description=original,
                            values={'approved': {y: amounts[code] / 1e6 for y, amounts in values.items() if code in amounts}}))
        for i, (cost, name) in enumerate(DE_COST_TYPES):
            series = {y: amounts[code][i] / 1e6 for y, amounts in costs.items() if code in amounts}
            if series:
                programs.append(dict(id=f'{code}-{cost}', sector=code, name=name, agency=label,
                                     program=original, values={'approved': series}))
    fund_years = sorted(funds)
    extra = dict(title='별도 특별기금', first_column='기금',
                 columns=[f'{y}년 · {statuses.get(y, "법정 예산")}' for y in fund_years],
                 rows=[dict(label=label, values=[funds[y][key] / 1e6 if key in funds[y] else None for y in fund_years])
                       for key, (_, label) in DE_FUNDS.items() if any(key in amounts for amounts in funds.values())],
                 note='해당 연도 예산법에서 확인한 특별기금입니다. 연방 본예산에서 특별기금으로 이전되는 금액이 있어, 아래 금액을 본예산 총액에 합산하면 중복될 수 있습니다.')
    doc = dict(
        id='de', name='독일', title='독일 연방예산', currency='EUR', unit='십억 유로',
        scope='연방정부 본예산', fiscal_note='회계연도 1~12월',
        default_basis='approved', basis=[dict(id='approved', label='연방 본예산',
            note='부처·기관별 최초 본예산(독일 예산서 Einzelplan). 특별기금은 별도 표에서 확인할 수 있습니다.')],
        totals={'approved': {y: v / 1e6 for y, v in totals.items()}}, sectors=sectors,
        year_status={'approved': {'default': '법정 예산', **statuses}},
        detail_kind='지출 유형', account_sources={'approved': {y: sources_by_year[y] for y in costs}},
        year_sources={'approved': sources_by_year},
        macro=ref['actual_eur_bn'], progress=ref['progress'], extra_tables=[extra],
        outlooks=[dict(id='de-finance-plan-2026', label='연방 중기 재정계획', publication_date=ref['outlook_date'],
                      base_note='독일 재무부의 2026~2030년 중기 재정계획에서 2028~2030년 연방 본예산 지출을 표시합니다.',
                      series={'spending': ref['outlook_spending_eur_bn']})],
        notes=[
            '주정부·지방정부 예산은 집계 범위에서 제외합니다. 부처 개편에 따라 같은 예산 번호(Einzelplan)도 소관 업무와 지출 범위가 달라질 수 있습니다.',
            '2010~2025년은 각 연도 최초 법정 예산을 연방 관보 원문에서 추출했습니다. 추경 또는 다음 해 예산서의 전년 비교 열은 이 시계열에 포함하지 않습니다.',
            '실적은 재무부 월보의 연방정부 수입·지출입니다. 예산·결산의 집계 범위와 내부거래 조정에 따라 차이가 생길 수 있습니다.',
            '법정 예산은 공식 법령을 확인해 갱신합니다. 하원 의결안과 재무부 실적·중기 계획은 원문 검토 자료입니다.',
        ],
        sources=[
            dict(id='budget', label='연방 예산법 · 부처별 예산 부속표', url=DE_LAW.format(year=2026)+'anlage.html'),
            dict(id='gazette', label='독일 재무부 · 연도별 연방예산 원문 안내', url='https://www.bundeshaushalt.de/DE/Download-Portal/download-portal.html'),
            dict(id='funds', label='2026년 예산법 제1조 · 특별기금', url=DE_LAW.format(year=2026)+'__1.html'),
            dict(id='parliament', label='2027년 하원 의결문 · 2026년 11월 27일', url=adopted['source']),
            dict(id='adjustment', label='2027년 하원 최종 수정안 · 일반재정관리 예산 조정', url=adopted['adjustment_source']),
            dict(id='actual', label='독일 재무부 · 2020~2025년 연방예산 실적', url=ref['historical_source']),
            *[dict(id=f'actual-archive-{i}', **item) for i, item in enumerate(ref['historical_archive_sources'])],
            dict(id='progress', label='독일 재무부 · 2026년 10월 집행 실적', url=ref['progress_source']),
            dict(id='plan', label='독일 연방 중기 재정계획 2026~2030', url=ref['outlook_source']),
        ],
    )
    return doc, dict(source_url=doc['sources'][0]['url'], programs=programs)


def eu_workbook(raw):
    with io.BytesIO(raw) as stream:
        book = load_workbook(stream, read_only=True, data_only=True)
        try:
            rows = list(book['OFF MAIN'].values)
        finally:
            book.close()
    columns = {}
    for i, header in enumerate(rows[2]):
        match = re.fullmatch(r'(20\d{2}) budget', str(header).strip(), flags=re.I)
        if match:
            if rows[3][i:i+2] != ('CA', 'PA') or match[1] in columns:
                raise ValueError('Unexpected EU budget basis or duplicate year')
            columns[match[1]] = (i, i + 1)

    headings, detail = {}, {}
    for row in rows[4:]:
        code, label = str(row[1] or '').strip(), str(row[2] or '').strip()
        if code in {f'{n}.' for n in range(1, 8)}:
            headings[code[0]] = row
        if label.upper() in {'APPROPRIATIONS FOR HEADINGS', 'TOTAL APPROPRIATIONS'}:
            headings[label.upper()] = row
        cluster = re.match(r'Cluster (\d\d)\b', label)
        if cluster:
            detail[cluster[1]] = row
        if label in ('European Schools', 'Ukraine Facility'):
            detail['schools' if label == 'European Schools' else 'ukraine'] = row

    annual = {}
    for year, positions in columns.items():
        annual[year] = {}
        for basis, col in zip(EU_BASES, positions):
            parts = {k: number(headings[k][col]) for k in EU_HEADINGS if k != 'special'}
            subtotal = number(headings['APPROPRIATIONS FOR HEADINGS'][col])
            total = number(headings['TOTAL APPROPRIATIONS'][col])
            details = {k: number(row[col]) for k, row in detail.items()}
            missing = [code for code, value in parts.items() if value is None]
            if year == '2024' and missing == ['6']:
                # The workbook puts the adopted heading 6 total in the cluster 14
                # row for 2024. The legal summary confirms the same heading total.
                parts['6'] = details['14']
                details['14'] -= details['15']
            elif missing:
                raise ValueError(f'Missing EU headings for {year} {basis}: {missing}')
            if abs(sum(parts.values()) - subtotal) > .01:
                raise ValueError('EU headings do not match the published subtotal')
            annual[year][basis] = (total, parts, details)
    if not {str(y) for y in range(2021, 2027)} <= set(annual):
        raise ValueError('Missing 2021–2026 adopted EU budgets')
    return annual


def collect_eu(client):
    adoption = load(MANUAL / 'eu_approved_2027.json')
    landing = BeautifulSoup(client.get('eu-annual-budget.html', EU_SOURCE, refresh=True), 'html.parser')
    links = [a['href'] for a in landing.select('a[href]') if re.search(r'mff_abl_2021_2027[^/]*\.xlsx', a['href'], re.I)]
    if len(set(links)) != 1:
        raise ValueError('Unable to identify the EU annual budget workbook')
    workbook_url = urljoin(EU_SOURCE, links[0])
    annual = eu_workbook(client.get('eu-annual-budget.xlsx', workbook_url, refresh=True))
    annex_year = str(adoption['year'])
    annex_only = annex_year not in annual
    if annex_only:
        annual[annex_year] = {
            basis: (adoption['total_eur_million'][i],
                    {code: pair[i] for code, pair in adoption['headings_eur_million'].items()},
                    {code: pair[i] for code, pair in adoption['details_eur_million'].items()})
            for i, basis in enumerate(EU_BASES)
        }
    sources = {year: (adoption['source'] if annex_only and year == annex_year else EU_SOURCE) for year in sorted(annual)}
    totals = {basis: {} for basis in EU_BASES}
    sectors = {code: dict(id=code, name=label, values={basis: {} for basis in EU_BASES})
               for code, label in EU_HEADINGS.items()}
    programs = {key: dict(id=key, sector=code, name=label, agency=EU_HEADINGS[code],
                          values={basis: {} for basis in EU_BASES}) for key, (code, label) in EU_DETAILS.items()}
    for code, name in EU_HEADINGS.items():
        key = f'{code}-other'
        programs[key] = dict(id=key, sector=code, name='기타 분야 내 예산 항목', agency=name,
                             values={basis: {} for basis in EU_BASES})
    for year, bases in sorted(annual.items()):
        for basis, (total, parts, detail) in bases.items():
            parts['special'] = total - sum(parts.values())
            totals[basis][year] = round(total / 1000, 9)
            detailed_totals = dict.fromkeys(parts, 0)
            for key, value in detail.items():
                if key in EU_DETAILS and value is not None:
                    programs[key]['values'][basis][year] = round(value / 1000, 9)
                    detailed_totals[EU_DETAILS[key][0]] += value
            for code, value in parts.items():
                sectors[code]['values'][basis][year] = round(value / 1000, 9)
                remainder = value - detailed_totals[code]
                if remainder < -.2:
                    raise ValueError(f'EU {year} {basis} subheadings exceed heading {code}')
                if remainder > .2:
                    programs[f'{code}-other']['values'][basis][year] = round(remainder / 1000, 9)
    doc = dict(
        id='eu', name='EU', title='EU 공동예산', currency='EUR', unit='십억 유로',
        scope='유럽연합 기관의 공동예산', fiscal_note='회계연도 1~12월',
        default_basis='commitments', basis=[
            dict(id='commitments', label='지출 약정(CA)',
                 note='해당 연도에 신규 법적 지급 의무를 약정할 수 있는 예산입니다. 실제 지급은 여러 해에 걸칠 수 있습니다.'),
            dict(id='payments', label='지급 예산(PA)',
                 note='올해와 이전 연도에 체결된 약정에 대해 해당 연도에 지급할 수 있는 예산입니다.'),
        ],
        year_status={basis: {'default': '채택 예산'} for basis in EU_BASES},
        totals=totals, sectors=list(sectors.values()), macro={}, outlooks=[],
        detail_kind='세부 지출 분야', account_sources={basis: sources for basis in EU_BASES},
        comparison=dict(title='약정과 지급 예산 추이',
                        note='각 연도의 최초 채택 예산입니다. 지급 예산에는 과거 약정에 따른 지급액도 포함됩니다.'),
        notes=[
            'EU 기관 공동예산 기준입니다. 독일 등 회원국의 자체 예산은 집계 범위에서 제외합니다.',
            '최초 채택 예산을 비교합니다. 연중 수정예산, 연말 결산 및 NextGenerationEU 차입 재원은 이 표와 범위가 다릅니다.',
            '특별 수단·한도 외 지출은 공식 총계와 다년 재정계획의 7대 지출 분야 합계의 차이입니다. 2027년 우크라이나 지원 기금은 해당 분야에서 볼 수 있습니다.',
            '2027년 최초 채택 예산은 2026년 11월 25일 합의문으로 확인했으며, 다른 연도는 EU 집행위원회 원본 표를 사용합니다.',
        ],
        sources=[
            dict(id='budget', label='EU 집행위원회 · 2021~2027년 연도별 예산', url=EU_SOURCE),
            dict(id='workbook', label='EU 집행위원회 · 약정·지급 예산 원본 XLSX', url=workbook_url),
            dict(id='2024', label='EUR-Lex · 2024년 최초 채택 예산', url='https://eur-lex.europa.eu/legal-content/EN/LSU/?uri=budget:BUDGET-2024-1'),
            dict(id='adopted', label='EU 이사회 · 2027년 최종 합의 수치', url=adoption['source']),
            dict(id='procedure', label='유럽의회 · 2027년 예산 채택 경과', url=adoption['adoption_source']),
        ],
    )
    return doc, dict(source_url=EU_SOURCE, programs=[p for p in programs.values() if any(p['values'].values())])
