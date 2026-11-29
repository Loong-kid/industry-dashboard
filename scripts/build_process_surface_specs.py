"""Build the source-backed Ashing and Cleaning equipment snapshots."""

import json
from pathlib import Path

from build_process_etch_specs import KIND_NOTE, SOURCE_NOTE


OUT = Path(__file__).resolve().parents[1] / 'data' / 'semicon'
CHECKED = '2026-11-29'
COMPANIES = {'Lam Research': '미국', 'PSK': '한국', 'Mattson Technology': '미국',
             'SCREEN': '일본', 'TEL': '일본', 'ACM Research': '미국'}
COLUMNS = [
    dict(id='name', label='장비', width=190),
    dict(id='country', label='본사 국가', width=86),
    dict(id='method', label='공정 방식', width=180),
    dict(id='launched', label='출시·발표', width=105, date=True),
    dict(id='config', label='웨이퍼·챔버', width=200),
    dict(id='throughput', label='공개 처리량 (WPH)', width=190),
    dict(id='apps', label='적용 공정', width=300),
    dict(id='page', label='공식 자료', width=90, url=True),
]
SOURCES = {
    'lam_gamma': ('Lam Research GAMMA 제품군', 'https://www.lamresearch.com/product/gamma-product-family/', 'page'),
    'lam_g_release': ('Novellus GAMMA G400·GxT 발표', 'https://newsroom.lamresearch.com/2008-05-19-Novellus-Launches-New-Suite-of-Dry-Strip-and-Clean-Systems', 'release'),
    'psk_ir': ('PSK Group 2025 회사 IR 자료 (KRX 게재)', 'https://kind.krx.co.kr/external/dst/irReference/18081/%E2%98%85PSKG_IR_BOOK_ENG_25Y.pdf', 'page'),
    'mattson_aspen': ('Mattson Technology Aspen·Alpine 제품', 'https://mattson.com/technology/aspen/', 'page'),
    'screen_su3400': ('SCREEN SU-3400 제품 사양', 'https://www.screen.co.jp/spe/en/products/su-3400', 'page'),
    'screen_su3400_release': ('SCREEN SU-3400 발표', 'https://www.screen.co.jp/en/news/NR221207E', 'release'),
    'screen_su3300': ('SCREEN SU-3300 제품 사양', 'https://www.screen.co.jp/spe/en/products/300/su-3300', 'page'),
    'screen_fc3100': ('SCREEN FC-3100 제품 사양', 'https://www.screen.co.jp/spe/products/fc-3100', 'page'),
    'screen_sb3300': ('SCREEN SB-3300 제품 사양', 'https://www.screen.co.jp/spe/en/products/300/sb-3300', 'page'),
    'tel_scd': ('TEL CELLESTA SCD 발표', 'https://www.tel.com/news/product/2020/20201208_001.html', 'release'),
    'tel_ms2': ('TEL CELLESTA MS2 발표', 'https://www.tel.com/news/product/2022/20221212_001.html', 'release'),
    'tel_ns': ('TEL NS 시리즈 제품 사양', 'https://www.tel.com/product/ns.html', 'page'),
    'lam_dv': ('Lam Research DV-Prime·Da Vinci 제품군', 'https://www.lamresearch.com/product/dv-prime-da-vinci/', 'page'),
    'acm_saps': ('ACM Research Ultra C SAPS 제품', 'https://www.acmr.com/tools-and-processes/wet-processing/ultra-c-saps-cleaning/', 'page'),
    'acm_tebo': ('ACM Research Ultra C TEBO 제품', 'https://www.acmr.com/tools-and-processes/wet-processing/tebo-technology-systems/', 'page'),
}

STRIP = '포토레지스트 건식 제거'
DESCUM = '애싱·디스컴'
SINGLE = '매엽식 습식 세정'
BATCH = '배치식 습식 세정'
SURFACES = '양면·뒷면·베벨 세정'
DRY = '건식 표면 세정'

ASHING = [
    ('lam-gamma-g400', 'GAMMA G400', 'Lam Research', STRIP, 'lam_g_release', dict(
        launched='2008-05-19', method='고속 플라즈마 애싱', throughput='벌크 스트립 400 초과 · 이온주입 후 스트립 300',
        apps='DRAM·플래시의 벌크 포토레지스트 제거 및 고용량 이온주입 후 스트립')),
    ('lam-gamma-gxt', 'GAMMA GxT', 'Lam Research', STRIP, 'lam_gamma', dict(
        launched=('2008-05-19', 'lam_g_release'), method=('다중 스테이션 순차 플라즈마 처리', 'lam_g_release'),
        apps=('저실리콘 손실 로직용 고용량 이온주입 후 스트립과 BEOL 세정', 'lam_g_release'))),
    ('psk-supra', 'SUPRA 시리즈', 'PSK', STRIP, 'psk_ir', dict(
        method='건식 스트립 (ICP·CCP·마이크로파 플라즈마)', apps='벌크 스트립, 고용량 이온주입 후 스트립, 금속·low-k 공정')),
    ('mattson-aspen-iii', 'Aspen III', 'Mattson Technology', STRIP, 'mattson_aspen', dict(
        method='유도결합 플라즈마(ICP) 스트립·식각', config='200·300 mm', apps='노광 재작업 및 이온주입 후 포토레지스트 제거')),
    ('mattson-alpine', 'Alpine', 'Mattson Technology', DESCUM, 'mattson_aspen', dict(
        method='바이어스 제어 ICP 스트립', apps='플라즈마 스트립 및 일부 식각 응용')),
]

CLEANING = [
    ('screen-su3400', 'SU-3400', 'SCREEN', SINGLE, 'screen_su3400', dict(
        launched=('2022-12-07', 'screen_su3400_release'), method='매엽식 습식 세정', config='6단 타워 · 24개 세정 챔버',
        apps='300 mm 웨이퍼 세정')),
    ('screen-su3300', 'SU-3300', 'SCREEN', SINGLE, 'screen_su3300', dict(
        method='매엽식 습식 세정', apps='300 mm 웨이퍼 세정')),
    ('screen-fc3100', 'FC-3100', 'SCREEN', BATCH, 'screen_fc3100', dict(
        method='배치식 웨트 스테이션', apps='웨이퍼 배치 세정')),
    ('screen-sb3300', 'SB-3300', 'SCREEN', SURFACES, 'screen_sb3300', dict(
        method='웨이퍼 뒷면 세정', config='4단 타워 · 16개 처리 챔버', throughput='최대 700 (웨이퍼 반전 포함)', apps='뒷면 오염 제어')),
    ('tel-cellesta-scd', 'CELLESTA SCD', 'TEL', SINGLE, 'tel_scd', dict(
        launched='2020-12-08', method='매엽 세정과 초임계 유체 건조', apps='세정 후 미세 패턴 붕괴 억제')),
    ('tel-cellesta-ms2', 'CELLESTA MS2', 'TEL', SURFACES, 'tel_ms2', dict(
        launched='2022-12-12', method='양면 동시 물리 세정', apps='양면 파티클 제거 및 웨이퍼 최외곽·베벨 세정')),
    ('tel-ns300z', 'NS300Z', 'TEL', SURFACES, 'tel_ns', dict(
        method='브러시·분무 스핀 스크러버', config='300 mm · 8개 스핀 챔버', throughput='최대 1,000 (기계 처리량)',
        apps='웨이퍼 표면 파티클 제거')),
    ('lam-dv-prime', 'DV-Prime', 'Lam Research', SINGLE, 'lam_dv', dict(
        method='매엽식 습식 세정', apps='웨이퍼 표면 잔류물·파티클 제거')),
    ('acm-ultra-c-saps', 'Ultra C SAPS', 'ACM Research', SINGLE, 'acm_saps', dict(
        method='위상 교번 메가소닉 습식 세정', apps='표면 및 고종횡비 구조의 잔류물·파티클 제거')),
    ('acm-ultra-c-tebo', 'Ultra C TEBO', 'ACM Research', SINGLE, 'acm_tebo', dict(
        method='기포 거동을 제어하는 메가소닉 습식 세정', apps='미세 패턴·고종횡비 구조 세정')),
    ('psk-integer', 'INTEGER', 'PSK', DRY, 'psk_ir', dict(
        method='플라즈마 표면·산화막 세정', apps='웨이퍼 표면의 자연산화막과 불순물 제거')),
]


def build(indicator, label, groups, products, note):
    sources = {key: dict(title=title, url=url, kind=kind, checked=CHECKED, note=SOURCE_NOTE[kind])
               for key, (title, url, kind) in SOURCES.items()}
    fields = {column['id'] for column in COLUMNS}
    rows = []
    used_sources = set()
    for pid, name, company, group, page, values in products:
        if group not in groups or set(values) - fields:
            raise ValueError(f'{pid}: unsupported equipment group or field')
        raw = dict(values, name=name, country=COMPANIES[company], page=sources[page]['url'])
        reviews = {}
        for key, raw_value in raw.items():
            value, source = raw_value if isinstance(raw_value, tuple) else (raw_value, page)
            used_sources.add(source)
            reviews[key] = dict(value=value, source=source, note=KIND_NOTE[sources[source]['kind']])
        rows.append(dict(id=pid, name=name, company=company, group=group, sheet_row=None, original={}, reviews=reviews))
    companies = list(dict.fromkeys(row['company'] for row in rows))
    return dict(
        id=indicator, name=f'{label} 장비 · 업체별 비교', short_name=f'{label} 장비', table_family='process',
        official_only=True, manual=True, frequency='irregular', source='각 제조사 제품 페이지·발표·IR', source_url='',
        source_label='출처는 아래 목록', updated=CHECKED, fetched=CHECKED, basis_label='제조사 공식 자료 기준',
        columns=COLUMNS, rows=rows, groups=groups, name_key='name', default_group='all', default_view='overview',
        views=[dict(id='overview', label='장비 비교', keys=[column['id'] for column in COLUMNS])],
        company_order=companies, countries={c: COMPANIES[c] for c in companies},
        sources={key: doc for key, doc in sources.items() if key in used_sources},
        evidence_summary=f'{len(companies)}개 업체 · {len(rows)}개 장비 또는 제품군 · 제조사 공식 자료',
        group_label='공정 분야', item_label='장비', search_placeholder='장비명·방식·적용 공정 검색',
        caption='제조사 공식 자료 기준 · 날짜는 제조사가 공개한 출시 또는 발표 시점',
        scroll_hint='표 안에서 좌우로 스크롤 · 셀에 마우스를 올리면 근거',
        note=note, evidence_text='장비별 제조사 원문을 셀과 상세 창에서 확인할 수 있습니다.',
        update_note='제조사 자료를 확인한 날짜 기준입니다. 새 제품이나 사양은 출처와 함께 추가합니다.',
    )


def snapshots():
    return [
        build('process_ashing_specs', 'Ashing', [STRIP, DESCUM], ASHING,
              '포토레지스트와 잔여물을 플라즈마로 제거하는 업체별 대표 장비입니다. 처리량은 제조사가 밝힌 특정 스트립 조건의 값입니다.'),
        build('process_cleaning_specs', 'Cleaning', [SINGLE, BATCH, SURFACES, DRY], CLEANING,
              '웨이퍼의 파티클·잔류물·자연산화막을 제거하는 업체별 대표 장비입니다. 처리량은 측정 조건과 세정 대상에 따라 달라집니다.'),
    ]


if __name__ == '__main__':
    for doc in snapshots():
        path = OUT / f"{doc['id']}.json"
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        print(path)
