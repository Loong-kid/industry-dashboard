"""Deposition equipment compared across makers (전공정 세부 > 증착).

One row per tool, grouped by deposition method, so the same film step can be compared across Applied Materials,
Lam, TEL, ASM, Kokusai, KLA (SPTS), NAURA, Piotech, AMEC and Korean makers (원익IPS, 주성엔지니어링, 유진테크, 테스).
Every value cites the maker's own source (checked 2026-11-29): product page, press release / news, or company
history. Applied Materials rows are reused from build_amat_dep_specs.py so the two tables never drift apart.
Throughput is filled only where the maker itself publishes a number (TEL LEXIA-EX, Piotech PECVD); price stays
blank until the user supplies figures - add them to USER_VALUES with a source of kind 'user'.

    python scripts/build_process_dep_specs.py
"""
import json
import re
from pathlib import Path

import build_amat_dep_specs as amat
from build_process_etch_specs import DART_SOURCES, KIND_NOTE, NO_FIG, ON_SALE, SOURCE_NOTE

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data/semicon/process_dep_specs.json'
CHECKED = '2026-11-29'

COLUMNS = [
    dict(id='name', label='장비', width=190),
    dict(id='country', label='국가', width=70),
    dict(id='method', label='증착 방식', width=180),
    dict(id='status', label='단계', width=90),
    dict(id='launched', label='출시', width=100, date=True),
    dict(id='config', label='웨이퍼·챔버 구성', width=200),
    dict(id='throughput', label='처리량 (WPH)', width=120),
    dict(id='price', label='가격', width=110),
    dict(id='adoption', label='채택·설치 기반', width=280),
    dict(id='figures', label='공개 수치·비용 주장', width=300),
    dict(id='apps', label='주요 막·공정', width=300),
    dict(id='lineup', label='모델 라인업', width=220),
    dict(id='tech', label='핵심 기술', width=300),
    dict(id='page', label='공식 자료', width=90, url=True),
]
VIEWS = [
    dict(id='overview', label='한눈에 보기', keys=['name', 'country', 'method', 'launched', 'figures', 'adoption', 'apps']),
    dict(id='cost', label='비용·생산성', keys=['name', 'country', 'launched', 'config', 'throughput', 'price', 'figures', 'adoption']),
    dict(id='detail', label='전체', keys=[c['id'] for c in COLUMNS]),
]
PECVD, ALD, METAL, PVD, GAP, EPI, FURNACE, BACK, PKG, ECD = (
    'PECVD 유전막 (하드마스크·적층·low-k)', 'ALD·PEALD 유전막', '금속 CVD·ALD (W·Mo·Ti/TiN)', 'PVD (스퍼터링)',
    '갭필 (HDP·SACVD·FCVD)', '에피택시', 'LPCVD·배치 퍼니스', '뒷면 증착·휨 제어', '첨단 패키징 (TSV·본딩·다이 갭필)', '전기도금 (ECD)')
GROUPS = [PECVD, ALD, METAL, PVD, GAP, EPI, FURNACE, BACK, PKG, ECD]
COMPANIES = {  # display order = matrix column order; value = country
    'Applied Materials': '미국', 'Lam Research': '미국', 'TEL': '일본', 'ASM': '네덜란드', 'Kokusai Electric': '일본',
    'KLA (SPTS)': '미국', 'NAURA': '중국', 'Piotech': '중국', 'AMEC': '중국',
    '원익IPS': '한국', '주성엔지니어링': '한국', '유진테크': '한국', '테스': '한국',
}

LAM = 'https://www.lamresearch.com/product/'
LAM_NEWS = 'https://newsroom.lamresearch.com/'
TEL = 'https://www.tel.com/'
ASM = 'https://www.asm.com/our-technology-products/'
KOK = 'https://www.kokusai-electric.com/en/'
AMEC = 'https://www.amec-inc.com/en/index/Lists/show/catid/144/id/'
NAURA = 'https://www.naura.com/product/details_15_'
NAURA_NEWS = 'https://www.naura.com/content/details_30_'
PIO = 'https://www.piotech.cn/index.php/Pro/detail?id='
WONIK = 'https://www.ips.co.kr/ko/business/product.php?board_code=product&product_category=Semiconductor&page_type=view&idx='
EUGENE = 'https://www.eugenetech.co.kr/sub/'

# source id -> (title, url, kind)
SOURCES = {
    # Lam Research
    'lam_p_altus': ('Lam · ALTUS 제품군 페이지', LAM + 'altus-product-family/', 'page'),
    'lam_p_striker': ('Lam · Striker 제품군 페이지', LAM + 'striker-product-family/', 'page'),
    'lam_p_vector': ('Lam · VECTOR 제품군 페이지', LAM + 'vector-product-family/', 'page'),
    'lam_p_speed': ('Lam · SPEED 제품군 페이지', LAM + 'speed-product-family/', 'page'),
    'lam_p_sola': ('Lam · SOLA 제품군 페이지', LAM + 'sola-product-family/', 'page'),
    'lam_p_sabre': ('Lam · SABRE 제품군 페이지', LAM + 'sabre/', 'page'),
    'lam_p_sabre3d': ('Lam · SABRE 3D 제품 페이지', LAM + 'sabre-3d/', 'page'),
    'lam_p_prestis': ('Lam · Prestis 제품 페이지', LAM + 'prestis-product-family/', 'page'),
    'lam_r_sabre3d': ('Lam(Novellus) 보도자료 2010-07-12 · SABRE 3D 등 첨단 패키징 제품군',
                      LAM_NEWS + '2010-07-12-Novellus-Announces-New-Suite-of-Products-For-The-Advanced-Wafer-Level-Packaging-Market', 'release'),
    'lam_r_extremefill': ('Lam(Novellus) 보도자료 2011-07-11 · ALTUS Max ExtremeFill',
                          LAM_NEWS + '2011-07-11-NOVELLUS-INTRODUCES-ALTUS-R-MAX-EXTREMEFILL-TM-TUNGSTEN-CVD', 'release'),
    'lam_r_strata': ('Lam 보도자료 2014-07-07 · 3D NAND용 신제품 (VECTOR Q Strata)',
                     LAM_NEWS + '2014-07-07-Lams-New-Products-Deliver-Critical-Capability-for-Building-3D-NAND-Memory-Devices', 'release'),
    'lam_r_lfw': ('Lam 보도자료 2016-08-09 · 저불소 텅스텐 ALD (ALTUS Max E)',
                  LAM_NEWS + '2016-08-09-Lam-Research-Enables-Next-Generation-Memory-with-Industrys-First-ALD-Process-for-Low-Fluorine-Tungsten-Fill', 'release'),
    'lam_r_vectordt': ('Lam 보도자료 2019-08-07 · VECTOR DT 뒷면 증착',
                       LAM_NEWS + '2019-08-07-Lam-Research-Adds-Global-Wafer-Stress-Management-Solutions-to-Portfolio-for-3D-NAND-Scaling', 'release'),
    'lam_r_strikerfe': ('Lam 보도자료 2020-09-21 · Striker FE (ICEFill)',
                        LAM_NEWS + '2020-09-21-Lam-Research-Introduces-Advanced-Dielectric-Gapfill-Technology-to-Enable-Next-Generation-Devices', 'release'),
    'lam_r_halo': ('Lam 보도자료 2025-02-19 · ALTUS Halo 몰리브덴 ALD',
                   LAM_NEWS + '2025-02-19-Lam-Research-Ushers-in-New-Era-of-Semiconductor-Metallization-with-ALTUS-R-Halo-for-Molybdenum-Atomic-Layer-Deposition', 'release'),
    'lam_r_teos3d': ('Lam 보도자료 2025-09-09 · VECTOR TEOS 3D',
                     LAM_NEWS + '2025-09-09-Lam-Research-Introduces-VECTOR-R-TEOS-3D-to-Address-Critical-Advanced-Packaging-Challenges-in-Chipmaking', 'release'),
    # TEL
    'tel_p_episode': ('TEL · Episode 증착 제품 페이지', TEL + 'product/episode.html', 'page'),
    'tel_p_triase': ('TEL · Triase+ 제품 페이지', TEL + 'product/triase.html', 'page'),
    'tel_p_telindy': ('TEL · TELINDY·EVAROS 배치 제품 페이지', TEL + 'product/telindy.html', 'page'),
    'tel_p_nt333': ('TEL · NT333 제품 페이지', TEL + 'product/nt333.html', 'page'),
    'tel_p_exim': ('TEL · EXIM·LEXIA-EX 제품 페이지', TEL + 'product/exim.html', 'page'),
    'tel_r_episode': ('TEL 뉴스 2024-07-08 · Episode 1·Episode 2 DMR 출시', TEL + 'news/product/2024/20240708_001.html', 'release'),
    'tel_r_lexia': ('TEL 뉴스 2024-12-09 · LEXIA-EX 스퍼터링 장비 출시', TEL + 'news/product/2024/20241209_002.html', 'release'),
    'tel_r_evaros': ('TEL 뉴스 2025-12-15 · EVAROS 배치 열처리 장비 출시', TEL + 'news/product/2025/20251215_001.html', 'release'),
    'tel_h': ('TEL · 회사 연혁 (Milestones)', TEL + 'about/milestones/index.html', 'history'),
    # ASM
    'asm_p_qcm': ('ASM · XP8 QCM PEALD 제품 페이지', ASM + 'ald/xp8-qcm-peald', 'page'),
    'asm_p_magma': ('ASM · XP8 Magma PEALD 제품 페이지', ASM + 'ald/xp8-magma-peald', 'page'),
    'asm_p_jqcm': ('ASM · XP8 JQCM PEALD 제품 페이지', ASM + 'ald/xp8-jqcm-peald', 'page'),
    'asm_p_dcm': ('ASM · XP8 DCM PEALD 제품 페이지', ASM + 'ald/xp8-dcm-peald', 'page'),
    'asm_p_eagle': ('ASM · Eagle XP8 PEALD 제품 페이지', ASM + 'ald/eagle-xp8', 'page'),
    'asm_p_synergis': ('ASM · XP8 Synergis 제품 페이지', ASM + 'ald/xp8-synergis', 'page'),
    'asm_p_pulsar': ('ASM · XP4 Pulsar 제품 페이지', ASM + 'ald/xp4-pulsar', 'page'),
    'asm_p_emerald': ('ASM · XP4 EmerALD 제품 페이지', ASM + 'ald/xp4-emerald', 'page'),
    'asm_p_intrepid': ('ASM · Intrepid ES·ESA 에피 제품 페이지', ASM + 'epitaxy/intrepid-es', 'page'),
    'asm_p_epi': ('ASM · 에피택시 제품군 페이지', ASM + 'epitaxy', 'page'),
    'asm_p_pecvd': ('ASM · XP8 DCM PECVD 제품 페이지', ASM + 'pecvd/xp8-dcm-pecvd', 'page'),
    'asm_p_vertos': ('ASM · XP8 Vertos 제품 페이지', ASM + 'pecvd/xp8-vertos', 'page'),
    'asm_p_sonora': ('ASM · SONORA 수직 퍼니스 제품 페이지', ASM + 'vertical-furnace/sonora', 'page'),
    'asm_r_qcm': ('ASM 보도자료 2019-01-23 · XP8 QCM 출시', 'https://www.asm.com/press-releases/1704260', 'release'),
    'asm_r_q3': ('ASM 2026년 3분기 실적 발표 (XP8 Vertos 출시)',
                 'https://www.asm.com/media/bebbzlnv/20261027-asm-reports-third-quarter-2026-results.pdf', 'release'),
    # Kokusai Electric
    'kok_p': ('Kokusai Electric · 제품 페이지 (증착·처리 장비)', KOK + 'products/', 'page'),
    'kok_h': ('Kokusai Electric · 회사 연혁', KOK + 'company/history', 'history'),
    # KLA (SPTS)
    'kla_p_dep': ('KLA · SPTS 증착 제품 페이지 (Sigma PVD·Delta·Osprey PECVD)',
                  'https://www.kla.com/products/chip-manufacturing/deposition', 'page'),
    # NAURA (product pages and news in Chinese; 2026 news links to NAURA's WeChat account)
    'naura_optima': ('NAURA · Cygnus Optima Prime PECVD 제품 페이지', NAURA + '2442.html', 'page'),
    'naura_uv': ('NAURA · Pollux Luxon HTUV UV 경화 제품 페이지', NAURA + '2443.html', 'page'),
    'naura_capella': ('NAURA · Cygnus Capella SiO PEALD 제품 페이지', NAURA + '2441.html', 'page'),
    'naura_hk430': ('NAURA · Scaler HK430 열 ALD 제품 페이지', NAURA + '2437.html', 'page'),
    'naura_ascella': ('NAURA · Polaris Ascella Ti/TiN 제품 페이지', NAURA + '2438.html', 'page'),
    'naura_surefill': ('NAURA · Surefill W CVD 제품 페이지', NAURA + '2439.html', 'page'),
    'naura_orion': ('NAURA · Orion W·WN CVD 제품 페이지', NAURA + '2440.html', 'page'),
    'naura_evictor': ('NAURA · eVictor 12인치 범용 PVD 제품 페이지', NAURA + '2444.html', 'page'),
    'naura_evictor_cx30': ('NAURA · eVictor CX30 PVD 제품 페이지', NAURA + '2448.html', 'page'),
    'naura_h630': ('NAURA · Polaris H630 TiN 하드마스크 PVD 제품 페이지', NAURA + '2449.html', 'page'),
    'naura_polaris': ('NAURA · Polaris 패키징 PVD 제품 페이지', NAURA + '2447.html', 'page'),
    'naura_e630r': ('NAURA · Hesper E630R 선택적 에피 제품 페이지', NAURA + '2491.html', 'page'),
    'naura_te430r': ('NAURA · Hesper TE430R 감압 에피 제품 페이지', NAURA + '2486.html', 'page'),
    'naura_sn302p': ('NAURA · DEMAX SN302P PEALD SiN 수직로 제품 페이지', NAURA + '2425.html', 'page'),
    'naura_py302u': ('NAURA · SICRIUS PY302U II a-Si/Poly LPCVD 제품 페이지', NAURA + '2429.html', 'page'),
    'naura_sn302d2': ('NAURA · SICRIUS SN302D II SiN LPCVD 제품 페이지', NAURA + '2432.html', 'page'),
    'naura_sn302d_adv': ('NAURA · THEORIS SN302D Adv SiN LPCVD 제품 페이지', NAURA + '2433.html', 'page'),
    'naura_r_tin_hm': ('NAURA 뉴스 2019-11-27 · TiN 하드마스크 PVD 100만 장 양산', NAURA_NEWS + '2057.html', 'release'),
    'naura_r_sn302d': ('NAURA 뉴스 2020-04-20 · 12인치 SiN LPCVD 중국 IC 선두 업체 투입', NAURA_NEWS + '2074.html', 'release'),
    'naura_r_epi': ('NAURA 뉴스 2023-06-30 · 에피 장비 전 공정 커버', NAURA_NEWS + '2168.html', 'release'),
    'naura_r_hdp': ('NAURA 뉴스 2024-01-08 · 12인치 HDPCVD 고객 라인 진입', NAURA_NEWS + '2270.html', 'release'),
    'naura_r_ald_furnace': ('NAURA 뉴스 2024-03-15 · 12인치 수직로 ALD 3종 발표', NAURA_NEWS + '2279.html', 'release'),
    'naura_r_hk430': ('NAURA 뉴스 2024-03-21 · high-k ALD Scaler HK430 대량 주문', NAURA_NEWS + '2283.html', 'release'),
    'naura_r_furnace1000': ('NAURA 뉴스 2025-01-15 · 수직로 1,000대 출하', NAURA_NEWS + '2295.html', 'release'),
    'naura_r_ecp': ('NAURA 뉴스 2025-03-27 · 첫 12인치 전기도금 장비 Ausip T830', NAURA_NEWS + '2297.html', 'release'),
    'naura_r_pvd1000': ('NAURA 뉴스 2025-06-10 · PVD 장비 1,000대 출하', NAURA_NEWS + '2310.html', 'release'),
    'naura_r_py302': ('NAURA 뉴스 2025-07-07 · SICRIUS PY302 Si LPCVD 수직로 발표', NAURA_NEWS + '2313.html', 'release'),
    'naura_r_sn302d2': ('NAURA 뉴스 2026-07-31 · 3세대 전석영 SiN LPCVD SICRIUS SN302D II', 'https://mp.weixin.qq.com/s/Oc-3JyOtqelOqPpEjDNIug', 'release'),
    # Piotech (拓荆)
    'pio_pf300t': ('Piotech · PF-300T PECVD 제품 페이지', PIO + '96', 'page'),
    'pio_nf300h': ('Piotech · NF-300H PECVD 제품 페이지', PIO + '130', 'page'),
    'pio_astra': ('Piotech · PF-300T Astra PEALD 제품 페이지', PIO + '131', 'page'),
    'pio_saf': ('Piotech · PF-300T SAF SACVD 제품 페이지', PIO + '134', 'page'),
    'pio_hesper': ('Piotech · TS-300S Hesper HDPCVD 제품 페이지', PIO + '534', 'page'),
    'pio_bianca': ('Piotech · PF-300T Bianca 뒷면 증착 제품 페이지', PIO + '684', 'page'),
    'pio_ex': ('Piotech · PF-300T eX PECVD 제품 페이지', PIO + '685', 'page'),
    'pio_px': ('Piotech · PF-300T Plus pX PECVD 제품 페이지', PIO + '686', 'page'),
    'pio_suprad': ('Piotech · PF-300M Supra-D PECVD 제품 페이지', PIO + '687', 'page'),
    'pio_astras': ('Piotech · VS-300T Astra-s PEALD 제품 페이지', PIO + '688', 'page'),
    'pio_flora': ('Piotech · PF-300T Flora FCVD 제품 페이지', PIO + '689', 'page'),
    'pio_suprah': ('Piotech · NF-300M Supra-H PECVD 제품 페이지', PIO + '695', 'page'),
    'pio_altair': ('Piotech · TS-300 Altair 열 ALD 제품 페이지', PIO + '698', 'page'),
    'pio_ux': ('Piotech · PF-300T Plus uX PECVD 제품 페이지', PIO + '851', 'page'),
    'pio_nx': ('Piotech · PF-300L Plus nX PECVD 제품 페이지', PIO + '852', 'page'),
    'pio_pesaf': ('Piotech · PF-300T Plus PESAF SACVD 제품 페이지', PIO + '854', 'page'),
    'pio_altair_tin': ('Piotech · PF-300T Altair TiN 열 ALD 제품 페이지', PIO + '856', 'page'),
    'pio_astras_sin': ('Piotech · VS-300T Astra-s SiN PEALD 제품 페이지', PIO + '857', 'page'),
    'pio_sico': ('Piotech · PF-300T Astra SiCO 제품 페이지', PIO + '858', 'page'),
    'pio_h': ('Piotech · 회사 연혁 (发展历程)', 'https://www.piotech.cn/index.php/About/about3', 'history'),
    # AMEC
    'amec_p_cw': ('AMEC · Preforma Uniflex CW 제품 페이지', AMEC + '576.html', 'page'),
    'amec_p_hw': ('AMEC · Preforma Uniflex HW 제품 페이지', AMEC + '610.html', 'page'),
    'amec_p_aw': ('AMEC · Preforma Uniflex AW 제품 페이지', AMEC + '611.html', 'page'),
    'amec_p_tin': ('AMEC · Preforma Uniflash TiN 제품 페이지', AMEC + '612.html', 'page'),
    'amec_p_tan': ('AMEC · Preforma Uniflash TaN 제품 페이지', AMEC + '613.html', 'page'),
    'amec_h': ('AMEC · 회사 연혁 (Milestones)', 'https://www.amec-inc.com/en/index/Lists/index/catid/14.html', 'history'),
    # 원익IPS
    'wonik_gemipro': ('원익IPS · GEMIPRO PECVD 제품 페이지', WONIK + '863', 'page'),
    'wonik_cuarto': ('원익IPS · CUARTO PECVD 제품 페이지', WONIK + '864', 'page'),
    'wonik_hyeta': ('원익IPS · HyEta ALD 제품 페이지', WONIK + '866', 'page'),
    'wonik_noa': ('원익IPS · NOA 금속 증착 제품 페이지', WONIK + '867', 'page'),
    'wonik_levata': ('원익IPS · LEVATA Poly LPCVD 제품 페이지', WONIK + '871', 'page'),
    'wonik_prosel': ('원익IPS · ProSel 선택적 에피 제품 페이지', WONIK + '872', 'page'),
    'wonik_tin': ('원익IPS · Advance ALD TiN 제품 페이지', WONIK + '873', 'page'),
    'wonik_claro': ('원익IPS · CLARO ALD 제품 페이지', WONIK + '874', 'page'),
    'wonik_corbit': ('원익IPS · CORBIT PEALD 제품 페이지', WONIK + '875', 'page'),
    'wonik_lepida': ('원익IPS · LEPIDA Co 캡핑 제품 페이지', WONIK + '881', 'page'),
    'wonik_gemipro_ald': ('원익IPS · GEMIPRO ALD PEALD 제품 페이지', WONIK + '886', 'page'),
    'wonik_h': ('원익IPS · 회사 연혁', 'https://www.ips.co.kr/ko/company/history.php', 'history'),
    # 주성엔지니어링
    'jus_p': ('주성엔지니어링 · 반도체 장비 페이지', 'https://www.jseng.com/document/semiconductor', 'page'),
    'jus_h': ('주성엔지니어링 · 기술 연혁 (Milestone)', 'https://www.jseng.com/document/milestone_technology', 'history'),
    # 유진테크
    'eug_bluejay': ('유진테크 · Thermal LPCVD (BlueJay) 제품 페이지', EUGENE + 'product_1.php', 'page'),
    'eug_harrier_l': ('유진테크 · 대형 배치 ALD (Harrier-L) 제품 페이지', EUGENE + 'product_3.php', 'page'),
    'eug_harrier_m': ('유진테크 · 미니 배치 ALD (Harrier-M) 제품 페이지', EUGENE + 'product_4.php', 'page'),
    'eug_h': ('유진테크 · 회사 성장과정', EUGENE + 'company_3.php', 'history'),
    # 테스
    'tes_p': ('테스 · 반도체 장비 제품 페이지 (PECVD)', 'https://www.hites.co.kr/bbs/board.php?bo_table=b1', 'page'),
}
SOURCES.update(DART_SOURCES)
# Applied Materials sources keep their own ids with an amat_ prefix.
for sid, (title, url) in amat.SOURCES.items():
    SOURCES['amat_' + sid] = (title, url, 'release')

# Figures the user supplies later: {(row id, 'throughput'|'price'): (value, source id)}; add the source to SOURCES with kind 'user'.
USER_VALUES = {}

AMAT_GROUP = {
    'xtera-epi': EPI, 'prime-epi': EPI, 'trillium-ald': METAL, 'selective-nitride': PECVD, 'spectral-sin': ALD,
    'gaa-oxide-ims': ALD, 'spectral-mo': METAL, 'cubs-ims': PVD, 'volta-ru': METAL, 'black-diamond': PECVD,
    'pioneer': PECVD, 'stensar': PECVD, 'insepra': PKG, 'invia2': PKG, 'ventura2': PKG, 'avila': PKG, 'avila2': PKG,
    'nokota-vmax2': ECD,
}
CERT_USED = '인증 중고 판매'

# (id, name, company, group, page source, fields). A value is text (cites the page source) or (text, source id).
PRODUCTS = [
    # ---------------- Lam Research ----------------
    ('lam-altus-halo', 'ALTUS Halo', 'Lam Research', METAL, 'lam_r_halo', dict(
        method='몰리브덴(Mo) ALD (열·플라즈마)', status=ON_SALE, launched='2025-02-19',
        config=('쿼드 스테이션 모듈(QSM) · 다중 온도 순차·배치 처리', 'lam_p_altus'),
        figures='대부분 경우 기존 텅스텐 금속화 대비 저항 50% 이상 개선',
        adoption='Micron 최신 NAND 양산에 적용 · 모든 선두 칩 업체와 인증·램프 중 (2025 발표)',
        apps='NAND·DRAM·로직 콘택·배선의 텅스텐→몰리브덴 전환',
        lineup=('ALTUS Halo · Concept Two ALTUS · ALTUS Max · Max ExtremeFill · DirectFill Max · Max ICEFill · LFW', 'lam_p_altus'),
        tech=('고온 진공 척 세라믹 받침(휨 관리·뒷면 증착 없음) · 서브팹 승화 캐비닛으로 고체 전구체 공급 · ACE 통합 세정', 'lam_p_altus'))),
    ('lam-altus-lfw', 'ALTUS Max E Series (저불소 W ALD)', 'Lam Research', METAL, 'lam_r_lfw', dict(
        method='저불소 텅스텐(LFW) ALD', status=ON_SALE, launched='2016-08-09', config='QSM · 시스템당 받침대 최대 12개',
        figures='CVD 텅스텐 대비 불소 최대 100배↓ · 응력 최대 10배↓ · 비저항 30% 이상↓',
        adoption='3D NAND·DRAM 선두 업체 양산 채택, R&D 거점 다수 (2016 발표)',
        apps='3D NAND 워드라인 · DRAM 매립 워드라인 · 로직 메탈 게이트·콘택', tech='제어된 표면 반응으로 응력·불소 조절 · 업계 첫 LFW ALD')),
    ('lam-altus-extremefill', 'ALTUS Max ExtremeFill', 'Lam Research', METAL, 'lam_r_extremefill', dict(
        method='텅스텐 CVD (EFx 모듈)', status=ON_SALE, launched='2011-07-11', figures='단차 피복 100% 초과 충전',
        adoption='기존 ALTUS·ALTUS Max에 업그레이드 가능 (Novellus 발표)', apps='2x nm·3D 구조 텅스텐 충전',
        tech='다중 스테이션 순차 증착(MSSD) · 핵생성층과 CVD 충전을 한 챔버의 다른 스테이션에서')),
    ('lam-striker-fe', 'Striker FE', 'Lam Research', ALD, 'lam_r_strikerfe', dict(
        method='ALD 유전막 (ICEFill 바텀업 갭필)', status=ON_SALE, launched='2020-09-21', config='쿼드 스테이션 모듈(QSM)',
        figures=NO_FIG, adoption=NO_FIG, apps='3D NAND·DRAM·로직 고종횡비 산화막 갭필 (DRAM·로직 패턴 쓰러짐 방지)',
        lineup=('Striker · Striker FE', 'lam_p_striker'),
        tech='표면 개질로 바닥부터 채우는 ICEFill · ALD 막질 유지 · 기존 CVD·퍼니스·스핀온 갭필 대체')),
    ('lam-vector-strata', 'VECTOR Q Strata', 'Lam Research', PECVD, 'lam_r_strata', dict(
        method='PECVD 적층막', status=ON_SALE, launched='2014-07-07',
        figures='팹 면적 ㎡당 처리량 업계 최고 (2014 발표, 수치 미기재)', adoption=NO_FIG, apps='3D NAND 산화막·질화막 교대 적층',
        lineup=('VECTOR · TEOS · AHM · MD · Strata · DT · TEOS 3D', 'lam_p_vector'),
        tech=('증착과 독립된 웨이퍼 가열 · 쿼드 스테이션 모듈(QSM)', 'lam_p_vector'))),
    ('lam-vector-ahm', 'VECTOR AHM', 'Lam Research', PECVD, 'lam_p_vector', dict(
        method='PECVD 애싱 가능 하드마스크(AHM) · 반사방지막', status=ON_SALE, figures=NO_FIG, adoption=NO_FIG,
        apps='하드마스크 · 반사방지막(ARL) · 이중·사중 패터닝 코어층 · 전체 웨이퍼 응력 관리층',
        tech='증착과 독립된 웨이퍼 가열 · QSM으로 전·후처리 모듈 구성')),
    ('lam-vector-dt', 'VECTOR DT', 'Lam Research', BACK, 'lam_r_vectordt', dict(
        method='뒷면 PECVD (응력 상쇄막)', status=ON_SALE, launched='2019-08-07', figures=NO_FIG,
        adoption='출시 뒤 설치 기반 확대, 96단 이상 3D NAND로 전환 중인 고객 채택 (2019)',
        apps='3D NAND 웨이퍼 휨 관리 (노광 초점·오버레이·구조 변형 개선)',
        tech='앞면 비접촉으로 뒷면에 조절 가능한 역응력막을 한 번에 증착 · EOS GS 습식으로 뒷면·베벨 막 제거 병행')),
    ('lam-teos3d', 'VECTOR TEOS 3D', 'Lam Research', PKG, 'lam_r_teos3d', dict(
        method='PECVD TEOS 다이 사이 갭필', status=ON_SALE, launched='2025-09-09', config='QSM 4스테이션 병렬 처리',
        figures='다이 사이 최대 60 µm (100 µm 이상 확장) · 30 µm 이상 무균열 한 번에 · 이전 세대 대비 처리량 약 70%↑(내부 시험 68%) · CoO 최대 20% 개선',
        adoption='선두 로직·메모리 팹에 설치', apps='칩렛·3D 적층의 다이 사이 두꺼운 유전막 갭필 (AI·HPC)',
        tech='휜 웨이퍼 전용 처리 · Equipment Intelligence 모니터링')),
    ('lam-speed', 'SPEED', 'Lam Research', GAP, 'lam_p_speed', dict(
        method='HDP-CVD 갭필', status=ON_SALE, figures=NO_FIG, adoption=NO_FIG, apps='STI · PMD · ILD · IMD · 패시베이션',
        lineup='SPEED NExT · SPEED Max', tech='증착·인시투 식각 프로파일 조절 · 세정 사이 배치 크기 확대·빠른 세정')),
    ('lam-sola', 'SOLA', 'Lam Research', PECVD, 'lam_p_sola', dict(
        method='UV 경화 처리 (증착막 개질)', status=ON_SALE, figures=NO_FIG, adoption=NO_FIG, apps='low-k 막 처리 · 인장 질화막 처리',
        lineup='SOLA Excel', tech='다중 스테이션 순차 처리(MSSP)로 스테이션별 온도·파장·세기 독립 제어')),
    ('lam-prestis', 'Prestis', 'Lam Research', PVD, 'lam_p_prestis', dict(
        method='PVD (AlScN 등 세라믹 압전막)', status=ON_SALE, figures=NO_FIG, adoption=NO_FIG,
        apps='RF MEMS · MEMS 마이크 · 압전 초음파(PMUT) · 마이크로스피커', tech='2300 이송 모듈 공유 · 웨이퍼 내 두께·응력 조정')),
    ('lam-sabre', 'SABRE', 'Lam Research', ECD, 'lam_p_sabre', dict(
        method='구리 전기도금(ECD) 다마신', status=ON_SALE, figures=NO_FIG, adoption=NO_FIG, apps='로직·메모리 배선',
        lineup='SABRE Extreme · Max · Excel · F Series', tech='고종횡비 바텀업 충전 · 여러 라이너 위 직접 구리 증착 · 가장자리 제외 영역 최소화')),
    ('lam-sabre3d', 'SABRE 3D', 'Lam Research', ECD, 'lam_r_sabre3d', dict(
        method='웨이퍼 레벨 패키징 전기도금', status=ON_SALE, launched='2010-07-12', figures=NO_FIG, adoption=NO_FIG,
        apps=('TSV · 구리 필러 · RDL · UBM · C4 범프 · 마이크로범프 · HDFO', 'lam_p_sabre3d'),
        lineup=('SABRE 3D · SABRE 3D xT', 'lam_p_sabre3d'),
        tech='APT(보이드 없는 충전) · XMM(구리 과잉층 감소) · TurboCell(고처리량 균일 충전)')),
    # ---------------- TEL ----------------
    ('tel-episode1', 'Episode 1', 'TEL', METAL, 'tel_r_episode', dict(
        method='단일 웨이퍼 증착 플랫폼 (전세정 + CVD Ti)', status=ON_SALE, launched='2024-07-08',
        config=('300 mm · 공정 모듈 1~8개', 'tel_p_episode'), figures=NO_FIG, adoption='Triase+ 계열 후속 (수치 미기재)',
        apps='첨단 로직 금속 배선 콘택 저항 저감', tech='OPTCURE(자연 산화막 제거)·ORTAS(Ti 증착) 모듈 · 장비 데이터 수집·엣지 처리')),
    ('tel-episode2', 'Episode 2 DMR', 'TEL', METAL, 'tel_r_episode', dict(
        method='ASFD TiN (2매 동시 증착)', status=ON_SALE, launched='2024-07-08', config=('300 mm · 2매 동시 이송 · 챔버 1~4개', 'tel_p_episode'),
        figures=NO_FIG, adoption='메모리 업체가 널리 채택한 Triase+ EX-II 후속',
        apps=('커패시터 전극 · 워드라인 TiN · 배리어 금속', 'tel_p_episode'),
        lineup='Episode 2 DMR · Episode 2 QMR(4매 동시, 플라즈마 증착, 2026 양산 출시 예정)', tech='3D 적층·고종횡비 대응 신기능')),
    ('tel-triase', 'Triase+', 'TEL', METAL, 'tel_p_triase', dict(
        method='단일 웨이퍼 금속 CVD·ASFD (Ti·TiN·W) + SPA 플라즈마 처리', status=CERT_USED, config='300 mm · EX-II TiN 챔버 최대 4개',
        figures=NO_FIG, adoption=('EX-II TiN 금속화 장비 250대 출하 (2014)', 'tel_h'),
        apps='콘택 배리어 · 커패시터 전극 · 워드라인 배리어 · 메탈 게이트 · 콘택 플러그·비아 W · 게이트 질화',
        lineup='EX-II TiN(Plus·Plus HT·TiON) · Ti/TiN · W · SPAi', tech='ASFD 저온 나노 금속막 · SFD(ALD 피복 + CVD 생산성) · ClF3 세정')),
    ('tel-telindy', 'TELINDY PLUS', 'TEL', FURNACE, 'tel_p_telindy', dict(
        method='대형 배치 퍼니스 (LPCVD·ALD·산화·어닐)', status=ON_SALE, config='300 mm · 배치 125장 · 듀얼 보트 옵션',
        figures=NO_FIG, adoption='TELINDY 계열 10,000대 이상 출하',
        apps='Poly·a-Si·SiO2·Si3N4 LPCVD · ALD SiO2·Si3N4·high-k · 라디칼 산화',
        lineup='TELINDY PLUS · IRad(플라즈마 저온 ALD) · TELFORMULA(미니 배치) · ALPHA-8SE i(200 mm, 2018)',
        tech='FTPS 급속 승·하강 히터 · 건식 가스 세정 · 저산소 로딩 영역')),
    ('tel-evaros', 'EVAROS', 'TEL', FURNACE, 'tel_r_evaros', dict(
        method='대형 배치 열처리 (ALD·LPCVD)', status=ON_SALE, launched='2025-12-15', config='300 mm · 배치 최대 200장 (TEL 300 mm 모델 중 최대)',
        figures='TELINDY PLUS 대비 웨이퍼당 CO2 약 25%↓', adoption=NO_FIG,
        apps=('ALD SiO2 · ALD SiN · Poly (이후 high-k 등 확대)', 'tel_p_telindy'),
        tech='다구역 히터로 승·하강·안정화 시간 단축 · 대구경 배기관 · 웨이퍼 핸들러 자동 위치 조정')),
    ('tel-nt333', 'NT333', 'TEL', ALD, 'tel_p_nt333', dict(
        method='공간 분할 반배치 ALD (열·플라즈마)', status=ON_SALE, config='300 mm · 챔버 2개 · 챔버당 6장 (시스템 12장)',
        figures=NO_FIG, adoption=NO_FIG, apps='SiO2 · SiN · high-k', tech='스테이지 1회전 = ALD 1사이클 · 플라즈마 차폐로 손상 저감 · 막 응력 조절')),
    ('tel-lexia', 'LEXIA-EX', 'TEL', PVD, 'tel_r_lexia', dict(
        method='PVD 스퍼터링 (다중 캐소드)', status=ON_SALE, launched='2024-12-09', throughput=('최대 100 WPH (TEL 공개)', 'tel_p_exim'),
        config=('300 mm · 4캐소드 mPVD + 대형 2캐소드 dPVD 챔버', 'tel_p_exim'),
        figures=('이전 모델 대비 설치 면적 약 40%↓ · CO2 14%↓ · 최대 처리량 20%↑', 'tel_p_exim'), adoption=NO_FIG,
        apps=('첨단 로직·DRAM·3D NAND 금속·금속 산화/질화막 · DRAM 커패시터 차세대 하드마스크', 'tel_p_exim'),
        lineup=('LEXIA-EX · EXIM(STT-MRAM 자기터널접합, 2015 올해의 반도체상)', 'tel_p_exim'),
        tech=('초고진공 챔버 · 다중 캐소드로 계면·조성 제어', 'tel_p_exim'))),
    # ---------------- ASM ----------------
    ('asm-qcm', 'XP8 QCM PEALD', 'ASM', ALD, 'asm_r_qcm', dict(
        method='PEALD·PECVD (쿼드 챔버 모듈)', status=ON_SALE, launched='2019-01-23', config='300 mm · QCM 최대 4개 · 16장 동시',
        figures=NO_FIG, adoption='기존 XP8 DCM 수백 대가 수년간 로직·파운드리·메모리 양산 (2019 발표)',
        apps=('SiO 라이너·하드마스크·스페이서 · 다중 패터닝 · 희생·영구 갭필 · CIS TiO 갭필', 'asm_p_qcm'),
        tech='반응기 4개를 한 모듈에 통합 · DCM과 같은 반응기 기술')),
    ('asm-magma', 'XP8 Magma PEALD', 'ASM', ALD, 'asm_p_magma', dict(
        method='PEALD 유전막', status=ON_SALE, config='300 mm · 반응 챔버 최대 4개 · 최대 16장 동시', figures=NO_FIG, adoption=NO_FIG,
        apps='첨단 메모리·로직 SiO·SiN', tech='소용량 독립 반응 챔버 · 챔버 간 매칭')),
    ('asm-jqcm', 'XP8 JQCM PEALD', 'ASM', ALD, 'asm_p_jqcm', dict(
        method='PEALD SiN', status=ON_SALE, config='300 mm · 쿼드 챔버 모듈 4개 (모듈당 반응 챔버 4개)', figures=NO_FIG, adoption=NO_FIG,
        apps='로직 첨단 SiN', tech='저온 고품질 SiN · 응력·단차 피복 정밀 제어 · 전구체 효율·짧은 ALD 사이클')),
    ('asm-dcm-peald', 'XP8 DCM PEALD (Eagle XP8)', 'ASM', ALD, 'asm_p_dcm', dict(
        method='PEALD 유전막 (듀얼 챔버 모듈)', status=ON_SALE, config='300 mm · DCM 최대 4개 · 8챔버', figures=NO_FIG, adoption=NO_FIG,
        apps='SiO·SiN·TiO 라이너·스페이서 · 다중 패터닝 저온 스페이서 · TSV 절연 라이너 · 도핑막',
        lineup=('XP8 DCM PEALD · Eagle XP8', 'asm_p_eagle'), tech='독립 반응 챔버 · 소용량 챔버로 가스 절약·빠른 처리')),
    ('asm-synergis', 'XP8 Synergis', 'ASM', ALD, 'asm_p_synergis', dict(
        method='열 ALD', status=ON_SALE, config='300 mm · DCM 최대 4개 · 8챔버', figures=NO_FIG, adoption=NO_FIG,
        apps='금속 산화막·유전막·금속 질화막·순금속 · 식각 정지막·하드마스크 · 초박막 배리어 · 봉지막',
        tech='정밀 온도 제어로 컨포멀 · 짧은 예방 정비 · 낮은 웨이퍼당 비용')),
    ('asm-pulsar', 'XP4 Pulsar', 'ASM', ALD, 'asm_p_pulsar', dict(
        method='high-k ALD (고체 전구체)', status=ON_SALE, config='300 mm · Pulsar 모듈 최대 4개 (XP4)', figures=NO_FIG,
        adoption='Hf 기반 high-k 게이트 전환을 이끈 반응기, FinFET 등 첨단 노드에 사용', apps='HKMG high-k 게이트 유전막',
        lineup='Pulsar · AXIS 반응기', tech='저용적 등온 반응기 · 최소 퍼지 시간 · 고체 전구체 공급')),
    ('asm-emerald', 'XP4 EmerALD', 'ASM', METAL, 'asm_p_emerald', dict(
        method='금속·유전막 ALD (샤워헤드)', status=ON_SALE, config='300 mm · 모듈 최대 4개 (XP 플랫폼)', figures=NO_FIG, adoption=NO_FIG,
        apps='메탈 게이트층 · 저온 산화막 · 커패시터 전극', tech='샤워헤드 가스 분배 · 직접·원격 플라즈마 · 인시투 챔버 세정')),
    ('asm-intrepid', 'Intrepid ES · ESA', 'ASM', EPI, 'asm_p_intrepid', dict(
        method='단일 웨이퍼 에피택시 (등온 반응기)', status=ON_SALE, config='300 mm · 모듈 최대 4개 · Previum 전세정 통합',
        figures=NO_FIG, adoption=NO_FIG, apps='첨단 트랜지스터·메모리 핵심 에피(ES) · 아날로그·전력·웨이퍼 제조용 두꺼운 에피(ESA)',
        lineup=('Intrepid ES · ESA · Epsilon 2000(150·200 mm) · PE1O6A·PE1O8·PE2O8(SiC)', 'asm_p_epi'),
        tech='폐루프 반응기 제어 · 한 번에 두꺼운 에피')),
    ('asm-pecvd', 'XP8 DCM PECVD', 'ASM', PECVD, 'asm_p_pecvd', dict(
        method='PECVD 유전막', status=ON_SALE, config='300 mm · DCM 4개 · 8챔버', figures=NO_FIG, adoption='전 세계 인증 (로직·메모리)',
        apps='배선층 · 패시베이션 · 식각 정지막 · 하이브리드 본딩 SiCN · 응력 조절 SiN',
        tech='챔버별 RF·온도·액체 소스 독립 + 가스·압력 공유 · 원격 플라즈마 세정·고온 벽')),
    ('asm-vertos', 'XP8 Vertos', 'ASM', GAP, 'asm_p_vertos', dict(
        method='PECVD 유동성 탄소(Flowable Carbon) 갭필·평탄화', status=ON_SALE, launched=('2026', 'asm_r_q3'), figures=NO_FIG,
        adoption=('업계 첫 PECVD 유동성 탄소막, 이미 양산 투입 (2026년 3분기 출시)', 'asm_r_q3'),
        apps='로직·메모리 고종횡비 구조 무보이드·무심 충전과 자가 평탄화 · 다이폴·일함수 금속 패터닝',
        tech='갭필과 평탄화를 한 PECVD 공정으로 통합')),
    ('asm-sonora', 'SONORA', 'ASM', FURNACE, 'asm_p_sonora', dict(
        method='배치 수직 퍼니스 (LPCVD·확산·산화·어닐)', status=ON_SALE, config='300 mm · 듀얼 반응기·듀얼 보트 · 배치 최대 150장',
        figures='이전 모델 A412 대비 생산성 최대 30%↑ · 설치 면적 축소', adoption=NO_FIG,
        apps='Poly·SiN·SiO LPCVD · 도펀트 확산·활성화 · 어닐 · 산화 (로직·메모리·아날로그·전력)', lineup='SONORA · A400 DUO(200 mm 이하)')),
    # ---------------- Kokusai Electric ----------------
    ('kok-tsurugi-plus3', 'Advanced TSURUGI Plus-III', 'Kokusai Electric', FURNACE, 'kok_p', dict(
        method='미니 배치 열처리 증착 (ALD 등)', status=ON_SALE, figures=NO_FIG, adoption='증착 장비군 최상위 모델',
        apps='차세대 3D 적층 소자 고난도 증착', lineup='Advanced TSURUGI Plus-III · Advanced TSURUGI',
        tech='성막 표면적 대폭 확대 · 3D 적층 구조용 신기술')),
    ('kok-tsurugi-c2', 'TSURUGI-C2', 'Kokusai Electric', FURNACE, 'kok_p', dict(
        method='미니 배치 열처리 증착', status=ON_SALE, launched=('2020', 'kok_h'), figures=NO_FIG, adoption=NO_FIG,
        apps='차세대 소자 고난도 증착', tech='웨이퍼 반응기 등 고품질 증착 기술')),
    ('kok-advancedace2', 'AdvancedAce-II', 'Kokusai Electric', FURNACE, 'kok_p', dict(
        method='대형 배치 열처리 (CVD·산화막)', status=ON_SALE, launched=('2019', 'kok_h'), config='300 mm', figures=NO_FIG, adoption=NO_FIG,
        apps='박막 증착 · CVD·산화막', lineup=('AdvancedAce-II · AdvancedAce-300(2015 개발)', 'kok_h'),
        tech='온도 제어·웨이퍼 이송 자동화·반응기 퍼지 기술로 고처리량')),
    ('kok-quixace2', 'QUIXACE-II', 'Kokusai Electric', FURNACE, 'kok_p', dict(
        method='대형 배치 열처리 (CVD·산화막)', status=ON_SALE, config='300 mm', figures=NO_FIG, adoption=NO_FIG, apps='박막 증착 · CVD·산화막',
        lineup=('QUIXACE(2003, Q-TAT) · NEW QUIXACE L/L(2005) · QUIXACE ULTIMATE(2011) · QUIXACE-II', 'kok_h'),
        tech='온도 제어·웨이퍼 이송 자동화·반응기 퍼지 기술로 고처리량')),
    ('kok-quixace-lv', 'QUIXACE-LV', 'Kokusai Electric', EPI, 'kok_p', dict(
        method='대형 배치 에피 증착', status=ON_SALE, config='300 mm · 진공 로드록', figures=NO_FIG, adoption=NO_FIG, apps='에피 박막 증착',
        tech='진공 로드록으로 자연 산화막·오염 감소')),
    ('kok-vertron', 'VERTRON Revolution', 'Kokusai Electric', FURNACE, 'kok_p', dict(
        method='배치 열처리 (CVD·산화막)', status=ON_SALE, config='200 mm (150 mm 이하 호환)', figures=NO_FIG, adoption=NO_FIG,
        apps='200 mm 다품종 소량~양산 박막·산화막', lineup=('VERTRON 계열 (1985 출시) 최신 모델', 'kok_h'))),
    # ---------------- KLA (SPTS) ----------------
    ('kla-sigma', 'SPTS Sigma PVD', 'KLA (SPTS)', PVD, 'kla_p_dep', dict(
        method='PVD 스퍼터링 (fxP 클러스터)', status=ON_SALE, config='100~300 mm', figures=NO_FIG, adoption=NO_FIG,
        apps='FO-WLP·UBM/RDL 구리 시드 · 알루미늄 배선 · 얇은 웨이퍼 뒷면 금속 · AlN/AlScN 압전막 · TSV·W 플러그 배리어/시드',
        lineup='Std PVD · Hi-Fill · Advanced Hi-Fill(이온화 스퍼터) · Inspira 모듈', tech='전처리·증착 모듈 조합')),
    ('kla-delta', 'SPTS Delta PECVD', 'KLA (SPTS)', PECVD, 'kla_p_dep', dict(
        method='PECVD (400°C 미만 저온)', status=ON_SALE, figures=NO_FIG, adoption=NO_FIG, apps='RF·전력·포토닉스·MEMS 유전막 (SiN 등)',
        tech='혼합 주파수 플라즈마로 응력 조절 · 능동 냉각(175°C 미만)')),
    ('kla-osprey', 'SPTS Osprey PECVD', 'KLA (SPTS)', PKG, 'kla_p_dep', dict(
        method='PECVD (첨단 패키징 저온)', status=ON_SALE, config='300 mm 본딩 기판·몰드 호환', figures='능동 냉각으로 175°C 미만 저온 증착',
        adoption=NO_FIG, apps='하이브리드 본딩 SiCN · 다이 사이 두꺼운 SiO 갭필 · 비아 리빌 패시베이션', tech='혼합 주파수 플라즈마로 응력 조절')),
    # ---------------- NAURA ----------------
    ('naura-optima', 'Cygnus Optima Prime', 'NAURA', PECVD, 'naura_optima', dict(
        method='PECVD (실란계 SiO·SiN·SiON·SiOC)', status=ON_SALE, config='300 mm · 모듈형 챔버 (수·위치 선택)', figures=NO_FIG,
        adoption=NO_FIG, apps='층간·금속간 유전막 · 하드마스크 · 패시베이션', tech='다단 증착 · 고·저주파 RF + Vi-Sensor')),
    ('naura-uv', 'Pollux Luxon HTUV', 'NAURA', PECVD, 'naura_uv', dict(
        method='UV 경화 처리', status=ON_SALE, config='300 mm · 2챔버', figures=NO_FIG, adoption=NO_FIG,
        apps='40 nm 이하 low-k·ULK UV 경화 · SiN·SiO 처리', tech='UV 조사 제어 · 인시투 챔버 세정')),
    ('naura-capella', 'Cygnus Capella SiO', 'NAURA', ALD, 'naura_capella', dict(
        method='PEALD 산화막', status=ON_SALE, config='300 mm · 4챔버', figures=NO_FIG, adoption=NO_FIG,
        apps='TSV·딥 트렌치 산화막 충전 (IC·첨단 패키징·CIS·실리콘 포토닉스)', tech='표준 이송 + 모듈형 챔버 · 작은 면적·높은 면적당 생산성')),
    ('naura-hk430', 'Scaler HK430', 'NAURA', ALD, 'naura_hk430', dict(
        method='열 ALD (high-k, 횡류 가스)', status=ON_SALE, config='300 mm · 챔버당 1매', figures=NO_FIG,
        adoption=('안정 양산·대량 주문 확보, 중국 high-k 양산 라인 주력 장비 (2024-03)', 'naura_r_hk430'),
        apps='HfO·ZrO·AlO 게이트 유전막·유전막·패시베이션 (HKMG)', tech='회전 히터 · 산 부식 방지 챔버')),
    ('naura-ascella', 'Polaris Ascella', 'NAURA', METAL, 'naura_ascella', dict(
        method='Ti·TiN CVD·ALD', status=ON_SALE, config='300 mm · 8K 플랫폼 · 공정 챔버 최대 6개', figures='40:1 이상 고종횡비 충전',
        adoption=NO_FIG, apps='Ti·TiN 금속 박막', tech='PLC 밸브 제어 · ClF3 건식 세정 · 자동 액체 공급')),
    ('naura-surefill', 'Surefill', 'NAURA', METAL, 'naura_surefill', dict(
        method='W CVD·ALD', status=ON_SALE, config='300·200 mm · 챔버 2~6개 (단일·이중 온도)', figures=NO_FIG, adoption=NO_FIG,
        apps='W 갭필 (저저항·저불소)', tech='단일 웨이퍼 챔버 · 낮은 가스 사용량')),
    ('naura-orion', 'Orion', 'NAURA', METAL, 'naura_orion', dict(
        method='W·WN CVD (4스테이션)', status=ON_SALE, config='300 mm · 4공정 위치 · 무손상 전세정 챔버', figures=NO_FIG, adoption=NO_FIG,
        apps='W·WN 금속 증착', tech='균일 기류장 · 배기관 파티클 막힘 방지')),
    ('naura-proxima', 'Orion Proxima', 'NAURA', GAP, 'naura_r_hdp', dict(
        method='HDP-CVD (증착-식각-증착)', status='고객 검증 진입 (2024-01)', launched='2024-01-08', config='300 mm', figures=NO_FIG,
        adoption='12인치 HDPCVD 고객 라인 검증 진입 (2024-01)', apps='STI 절연막 충전 (PMD·IMD 포함)',
        tech='식각 기술 기반 고증착 속도·저온 치밀막')),
    ('naura-evictor', 'eVictor', 'NAURA', PVD, 'naura_evictor', dict(
        method='PVD 마그네트론 스퍼터링 (클러스터)', status=ON_SALE, config='300 mm · 이중 이송 플랫폼 · 공정 모듈 최대 10개', figures=NO_FIG,
        adoption=('PVD 누적 1,000대·5,000챔버 이상 출하 (2025-05, 2008년 개발 시작·양산형 40여 종)', 'naura_r_pvd1000'),
        apps='Al 패드·배선 · TaN·TiN 배리어 · Ti 접착층 · ITO · 메탈 게이트·실리사이드·구리 시드',
        lineup=('eVictor · eVictor CX30(Ta/TaN/Cu 배리어·시드) · eVictor 12인치(메탈 게이트·실리사이드)', 'naura_evictor_cx30'),
        tech='자동 개폐 챔버 · 고온 ESC · Whisker 결함 해결')),
    ('naura-h630', 'Polaris H630', 'NAURA', PVD, 'naura_h630', dict(
        method='PVD TiN 금속 하드마스크', status=ON_SALE, config='300 mm · exiTin TTN 챔버', figures=NO_FIG,
        adoption=('전작 exiTin H430: 2012 고객 진입 · 2015 28 nm 라인 기준 장비 · 100만 장 양산 (2019-11)', 'naura_r_tin_hm'),
        apps='BEOL 금속 하드마스크', tech='두께·면저항 균일도 · 높은 타깃 활용률')),
    ('naura-polaris', 'Polaris (패키징 PVD)', 'NAURA', PKG, 'naura_polaris', dict(
        method='PVD (첨단 패키징)', status=ON_SALE, config='150·200·300 mm · 유리·휜·본딩 기판 이송', figures=NO_FIG, adoption=NO_FIG,
        apps='전극 · UBM/RDL (Cu·Ti·TiN·Ta·TaN·TiW·Au·Al)', tech='낮은 접촉 저항 · 파티클·응력 제어')),
    ('naura-hesper', 'Hesper E630R · TE430R', 'NAURA', EPI, 'naura_e630r', dict(
        method='12인치 감압 선택적 에피 (SiGe·SiP·Si·Ge)', status=ON_SALE, config='300 mm · 전처리(ASSC) + 에피 모듈', figures=NO_FIG,
        adoption=('양산형 에피 20여 종, 누적 약 1,000챔버 (2023-06) · 2012년 첫 고객 진입', 'naura_r_epi'),
        apps='로직·메모리 채널·소스/드레인 에피',
        lineup=('E630R(선택적) · TE430R(사각 챔버, 채널층) · E230A(상압) · SiC·GaN 에피', 'naura_te430r'),
        tech='다구역 적외선 가열 · 신형 기류장 설계')),
    ('naura-sn302p', 'DEMAX SN302P', 'NAURA', FURNACE, 'naura_r_ald_furnace', dict(
        method='수직로 PEALD SiN (배치)', status=ON_SALE, launched='2024-03-15', config=('300 mm 배치', 'naura_sn302p'), figures=NO_FIG,
        adoption='중국 첫 양산 PEALD SiN 수직로, 로직·메모리 선두 고객 다수 수주·재주문',
        apps='배리어(ALD SiN/HRP) · 측벽 절연 · SiCN·SiBN 도핑막',
        lineup='같이 발표: DEMAX CON302X(low-k ALD, 고객 검증) · SN302T(3D NAND 갭필 SiO ALD, 고객 진입)', tech='RF 플라즈마 · 인시투 세정')),
    ('naura-py302', 'SICRIUS PY302', 'NAURA', FURNACE, 'naura_r_py302', dict(
        method='수직로 LPCVD a-Si·Poly', status=ON_SALE, launched='2025-07-07', config=('300 mm · 전석영 챔버', 'naura_py302u'), figures=NO_FIG,
        adoption=('NAURA 수직로 누적 1,000대 출하 (2025-01, 제품군 합계)', 'naura_r_furnace1000'),
        apps='로직·메모리 a-Si·Poly (고종횡비 충전·게이트 평탄막·저온)', tech='다구역 정밀 온도 · 바텀업 무결함 충전')),
    ('naura-sn302d2', 'SICRIUS SN302D II', 'NAURA', FURNACE, 'naura_r_sn302d2', dict(
        method='전석영 수직로 LPCVD SiN (3세대)', status=ON_SALE, launched='2026-07-31', config=('300 mm', 'naura_sn302d2'), figures=NO_FIG,
        adoption='NAURA 3세대 12인치 SiN LPCVD, 세계 시장 출시', apps='첨단 로직·메모리·전력·첨단 패키징·실리콘 포토닉스 SiN',
        tech='전석영 일체 챔버로 금속 오염 차단 · 온라인 열장 시뮬레이션으로 자동 온도 튜닝')),
    ('naura-sn302d', 'THEORIS SN302D · Adv', 'NAURA', FURNACE, 'naura_sn302d_adv', dict(
        method='수직로 LPCVD SiN', status=ON_SALE, launched=('2020-04-07', 'naura_r_sn302d'),
        figures='막 두께 5~400 nm · 630~780°C · 단차 피복 95% 이상 · (Adv) WPH 45% 이상 향상',
        adoption=('2020-04 중국 IC 제조 선두 업체 라인 투입', 'naura_r_sn302d'), apps='SiN 절연·마스크·STI·패시베이션',
        lineup='THEORIS SN302D · SN302D Adv', tech='급속 승·하강 가열 · 노구 기류 최적화 · 긴 균온 구역')),
    ('naura-ausip', 'Ausip T830', 'NAURA', ECD, 'naura_r_ecp', dict(
        method='구리 전기도금(ECP) TSV 충전', status=ON_SALE, launched='2025-03-27', config='300 mm · 2층 2셀 (2매 동시)', figures=NO_FIG,
        adoption='NAURA 첫 12인치 전기도금 장비', apps='2.5D/3D 첨단 패키징 TSV 구리 충전',
        tech='고진공 프리웨팅 · 전기장·유동장·약액 농도 최적화')),
    # ---------------- Piotech ----------------
    ('pio-pf300t', 'PF-300T', 'Piotech', PECVD, 'pio_pf300t', dict(
        method='PECVD (범용 유전막·ACHM·low-k)', status=ON_SALE, launched=('2012-12', 'pio_h'), figures=NO_FIG,
        adoption=('2014 첫 양산 수주 · 고객 라인 누적 100만 장 (2017-10) · 2024년 반응 챔버 1,000개 이상 출하 (회사 전체)', 'pio_h'),
        apps='SiO·SiN·TEOS · ACHM 하드마스크 · ADC-I 식각 정지막 · Lok-I/II low-k · TSV 저온(200°C 미만) TEOS',
        tech='액체 소스 1~3개 · S2·F47 인증')),
    ('pio-ex', 'PF-300T eX', 'Piotech', PECVD, 'pio_ex', dict(
        method='PECVD (다재료 유전막)', status=ON_SALE, throughput='220 WPH 이상 (Piotech 공개)', figures=NO_FIG, adoption=NO_FIG,
        apps='28 nm 이하 로직·메모리 ACHM · low-k · NDC 식각 정지막 · ULK', tech='가스·RF·파티클 제어 강화 챔버')),
    ('pio-px', 'PF-300T Plus pX', 'Piotech', PECVD, 'pio_px', dict(
        method='PECVD (균일도·결함 제어)', status=ON_SALE, launched=('2023-05', 'pio_h'), throughput='260 WPH (Piotech 공개)',
        figures='eX 대비 챔버 부피 30%↓ · 샤워헤드 독립 온도 (최고 180°C)', adoption=NO_FIG, apps='ACHM · low-k · ADC-I · Lok-II',
        tech='이중 퍼지 · 모듈형 정비 구조')),
    ('pio-ux', 'PF-300T Plus uX', 'Piotech', PECVD, 'pio_ux', dict(
        method='PECVD 반사방지막(DARC)', status=ON_SALE, throughput='200 WPH 초과 (기계 이송 처리량, Piotech 공개)',
        figures='막 두께 균일도 0.5% 미만', adoption=NO_FIG, apps='노광 반사방지막(DARC)', tech='받침 자동 수평 · 이중 구역 ESC 옵션(휜 웨이퍼)')),
    ('pio-suprad', 'PF-300M Supra-D', 'Piotech', PECVD, 'pio_suprad', dict(
        method='PECVD (직렬 고생산성 플랫폼)', status=ON_SALE, launched=('2023-07', 'pio_h'), config='직렬 플랫폼 · 2스테이션 독립 챔버 5개',
        figures=NO_FIG, adoption=('신제품 Supra-D ACHM IV 출하 (2025-04)', 'pio_h'),
        apps='SiO/SiN 적층 · OPN · SiB/SiBN · SiN · TEOS · ACHM', tech='이중 챔버 분리 · 전용 RPS · 받침 자동 수평')),
    ('pio-suprah', 'NF-300M Supra-H', 'Piotech', PECVD, 'pio_suprah', dict(
        method='PECVD 적층막 (6스테이션 챔버)', status=ON_SALE, config='6스테이션 챔버 4개 · 웨이퍼 회전', figures='700°C 고온 · 100층 이상 ONON 적층',
        adoption=NO_FIG, apps='3D NAND ONON 적층 · 두꺼운 TEOS', tech='여러 막 빠른 전환 · 장시간 증착')),
    ('pio-nf300h', 'NF-300H', 'Piotech', PECVD, 'pio_nf300h', dict(
        method='PECVD 초후막 (6스테이션 챔버)', status=ON_SALE, config='6스테이션 챔버 3개', figures=NO_FIG,
        adoption='CIS 양산 라인에 처음 들어간 중국산 증착 장비', apps='CIS·HBM 초후막 유전체 충전', tech='고온 공정 · 파티클·응력 제어')),
    ('pio-nx', 'PF-300L Plus nX', 'Piotech', PECVD, 'pio_nx', dict(
        method='PECVD low-k', status=ON_SALE, config='2스테이션 챔버 3개', figures=NO_FIG, adoption=NO_FIG,
        apps='첨단 로직 배선 고탄성 low-k', tech='CMP·패키징을 견디는 기계 강도')),
    ('pio-astra', 'PF-300T Astra', 'Piotech', ALD, 'pio_astra', dict(
        method='PEALD 유전막', status=ON_SALE, config='2스테이션 챔버 3개', figures='종횡비 10:1에서 단차 피복 100%',
        adoption=('Piotech 첫 12인치 ALD 출하 (2016-03) · 고객 공정 검증 (2018-10)', 'pio_h'), apps='SiO2·SiN (첨단 칩·패키징)',
        tech='시계열 펄스 제어 + 플라즈마 결합')),
    ('pio-astras', 'VS-300T Astra-s', 'Piotech', ALD, 'pio_astras', dict(
        method='PEALD 유전막 (오각형 플랫폼)', status=ON_SALE, config='오각형 플랫폼 · 챔버 4개', figures='종횡비 20:1에서 단차 피복 95% 이상',
        adoption=NO_FIG, apps=('SiO·SiN·TiO · (SiN판) 메탈 게이트 스페이서·단일 확산 분리·DRAM 비트라인 스페이서', 'pio_astras_sin'),
        lineup=('Astra-s · Astra-s SiN', 'pio_astras_sin'))),
    ('pio-sico', 'PF-300T Astra SiCO', 'Piotech', ALD, 'pio_sico', dict(
        method='CVD·ALD 결합 low-k SiCO', status=ON_SALE, config='2스테이션 챔버 3개', figures=NO_FIG, adoption=NO_FIG,
        apps='첨단 로직·메모리 low-k 측벽층 SiCO', tech='플라즈마 직접 손상 저감 · 높은 단차 피복')),
    ('pio-altair', 'TS-300 Altair', 'Piotech', ALD, 'pio_altair', dict(
        method='열 ALD (AlN)', status=ON_SALE, launched=('2022-08', 'pio_h'), config='육각 플랫폼 · 챔버 5개',
        figures='종횡비 20:1에서 단차 피복 95% 이상', adoption=('첫 고객 검증 통과 (2023-12)', 'pio_h'), apps='AlN 막 (첨단 로직·메모리)')),
    ('pio-altair-tin', 'PF-300T Altair TiN', 'Piotech', METAL, 'pio_altair_tin', dict(
        method='열 ALD (TiN)', status=ON_SALE, launched=('2022-10', 'pio_h'), config='2스테이션 챔버 3개',
        figures='초고종횡비 단차 피복 90% 이상', adoption='첨단 로직·메모리·패키징에 널리 적용 (수치 미기재)', apps='TiN 금속 박막',
        tech='온도·두께별 TiN · 막 두께·저항 균일도')),
    ('pio-saf', 'PF-300T SAF', 'Piotech', GAP, 'pio_saf', dict(
        method='SACVD (O3/TEOS)', status=ON_SALE, launched=('2019-09', 'pio_h'), config='챔버 1~3개', figures=NO_FIG, adoption=NO_FIG,
        apps='STI · PMD/ILD TEOS SiO2·BPSG 무보이드 충전', tech='이중 구동 온도 제어 받침')),
    ('pio-pesaf', 'PF-300T Plus PESAF', 'Piotech', GAP, 'pio_pesaf', dict(
        method='SACVD SiO2 + PETEOS 겸용', status=ON_SALE, figures='휨 500 µm 웨이퍼 안정 처리', adoption='중국 첫 PESAF 공정 양산 적용 장비',
        apps='첨단 공정 고종횡비 트렌치 유전체 충전', tech='HF/LF 이중 주파수 RF · 특수 가열 척')),
    ('pio-hesper', 'TS-300S Hesper', 'Piotech', GAP, 'pio_hesper', dict(
        method='HDP-CVD', status=ON_SALE, launched=('2023-03', 'pio_h'), config='육각 플랫폼 · 챔버 5개', figures=NO_FIG,
        adoption=('HDP 개발 완료·고객 검증 진입 (2021-12) → 첫 고객 검증 통과 (2023-03)', 'pio_h'), apps='STI · PMD · ILD · IMD',
        tech='웨이퍼 자동 온도 제어 · 독립 산소 라인 · 고증착·고세정 속도')),
    ('pio-flora', 'PF-300T Flora', 'Piotech', GAP, 'pio_flora', dict(
        method='FCVD (UV·증기 경화)', status=ON_SALE, figures='종횡비 8:1 이상 무보이드·무심 충전', adoption=('양산 라인 진입 (2024-12)', 'pio_h'),
        apps='첨단 로직·메모리 고종횡비 미세 갭 SiO2 충전', tech='출력 조절 독립 RPS · 이중 챔버 독립 화학 소스')),
    ('pio-bianca', 'PF-300T Bianca · Bianca-U', 'Piotech', BACK, 'pio_bianca', dict(
        method='뒷면 PECVD (SiN·SiO2)', status=ON_SALE, figures='응력 구역 조절 -1000~400 MPa · 280~550°C',
        adoption=('양산 라인 진입 (2024-12)', 'pio_h'), apps='3D 적층 웨이퍼 X/Y 휨 교정 · 뒷면 보호',
        tech='웨이퍼 뒤집기·가장자리 제거 공정 불필요')),
    # ---------------- AMEC ----------------
    ('amec-uniflex-cw', 'Preforma Uniflex CW', 'AMEC', METAL, 'amec_p_cw', dict(
        method='W CVD', status=ON_SALE, launched=('2023-05', 'amec_h'), config='300 mm · 2스테이션 챔버 최대 5개 (10스테이션, 챔버당 2매)',
        figures=NO_FIG, adoption=NO_FIG, apps='첨단 로직·DRAM·3D NAND W 비아·트렌치',
        tech='자체 가스 믹서·샤워헤드·배기·진공 척 · 휜 웨이퍼 처리')),
    ('amec-uniflex-hw', 'Preforma Uniflex HW', 'AMEC', METAL, 'amec_p_hw', dict(
        method='W CVD (경사형 성장 억제)', status=ON_SALE, launched=('2024-05', 'amec_h'), config='300 mm · 2스테이션 챔버 최대 5개',
        figures=NO_FIG, adoption=NO_FIG, apps='고종횡비·복잡 구조 W 갭필', tech='억제 공정을 밀리초~수천 초 단위로 제어')),
    ('amec-uniflex-aw', 'Preforma Uniflex AW', 'AMEC', METAL, 'amec_p_aw', dict(
        method='W ALD', status=ON_SALE, launched=('2024-05', 'amec_h'), config='300 mm · 2스테이션 챔버 최대 5개',
        figures=NO_FIG, adoption=NO_FIG, apps='3D·복잡 구조 W 충전 (저불순물·고단차 피복)', tech='초고속 가스 전환 · 핵생성·벌크 같은 챔버')),
    ('amec-uniflash', 'Preforma Uniflash (TiN·TaN·TiAl)', 'AMEC', METAL, 'amec_p_tin', dict(
        method='금속 ALD', status=ON_SALE, config='300 mm · 2스테이션 챔버 최대 5개 · 고진공 통합', figures=NO_FIG,
        adoption='고처리량·낮은 CoO 주장 (수치 미기재)', apps='첨단 로직 메탈 게이트·라이너(TiN·TiAl) · 로직·메모리(TaN)',
        lineup=('Uniflash TiN · TaN · TiAl', 'amec_p_tan'), tech='다단 가스 믹서 · 시뮬레이션 기반 히터 설계')),
    # ---------------- 원익IPS ----------------
    ('wonik-gemipro', 'GEMIPRO', '원익IPS', PECVD, 'wonik_gemipro', dict(
        method='PECVD 유전막', status=ON_SALE, figures=NO_FIG, adoption='초고적층 3D NAND ON 스택·DRAM·로직 패터닝 막 양산 성과 (수치 미기재)',
        apps='하드마스크·ARC·패터닝 맨드릴·식각 정지막·확산 방지·패시베이션·ILD·IMD (a-Si·SiO·SiN·SiON·SiCN·TEOS)',
        tech='고밀도 막 · 휨 제어 · 균일도·결함 제어')),
    ('wonik-cuarto', 'CUARTO', '원익IPS', PECVD, 'wonik_cuarto', dict(
        method='PECVD 적층·후막', status=ON_SALE, config='4단계 동시 증착 플랫폼', figures=NO_FIG, adoption=NO_FIG,
        apps='3D NAND 셀 스택(ON) · 두꺼운 TEOS ILD', tech='휨 제어 · 저수소 · 무균열 고생산성 갭필')),
    ('wonik-gemipro-ald', 'GEMIPRO ALD', '원익IPS', ALD, 'wonik_gemipro_ald', dict(
        method='PEALD 유전막', status=ON_SALE, figures=NO_FIG, adoption=NO_FIG, apps='DPT·QPT 스페이서 · 산화막 라이너 · 무심 갭필 SiO/TiO',
        tech='고밀도·고탄성 막 · 무심 갭필(SGF) · 저산화막 증착 · 휨 제어')),
    ('wonik-corbit', 'CORBIT', '원익IPS', ALD, 'wonik_corbit', dict(
        method='PEALD (마이크로파 플라즈마, 공간 분할)', status=ON_SALE, figures=NO_FIG, adoption=NO_FIG,
        apps='DRAM·3D 소자 저온 SiN·BN 라이너·스페이서', tech='2축 자공전 공간 분할 ALD · 고밀도 마이크로파 플라즈마 · 인시투 세정')),
    ('wonik-hyeta', 'HyEta', '원익IPS', ALD, 'wonik_hyeta', dict(
        method='열 ALD (공간 분할 6매 미니 배치)', status=ON_SALE, config='6매 미니 배치 · 회전 1~240 RPM',
        figures='50:1 홀 단차 피복 우수 · 130:1 홀 무보이드 갭필(SGF)', adoption=NO_FIG,
        apps='DRAM 커패시터 ZrO2·AlO · 3D NAND 블록 산화막 · SiO2 무심 갭필', tech='독립 샤워헤드·이중 펌핑으로 가스 혼합 차단')),
    ('wonik-claro', 'CLARO', '원익IPS', ALD, 'wonik_claro', dict(
        method='미니 배치 열 ALD (시스템당 반응기 2개)', status=ON_SALE, figures='±0.5°C 평탄 구역 · 웨이퍼 간 균일도 1 Å 미만',
        adoption=NO_FIG, apps='3D NAND 터널 산화막 · 트랩 SiN · 블로킹 산화막', tech='이중 LSC 고유량 소스 · 200 mm 대용량 배기 · 다중 노즐')),
    ('wonik-noa', 'NOA', '원익IPS', METAL, 'wonik_noa', dict(
        method='CVD Ti/TiN · CVD/ALD W · ALD TiN 통합', status=ON_SALE, launched=('2018-02', 'wonik_h'), config='인라인 공정 모듈 6~10개',
        figures='단차 피복·갭필 95% 이상 · ALD TiN 균일도 1% 미만·염소 0.5 at% 미만 · 저불소 W 불소 5.0E17 atoms/cc 미만',
        adoption=NO_FIG, apps='커패시터 · 워드라인 · 플러그 · 금속 콘택 · 메탈 게이트', tech='여러 금속 공정을 한 설비에 통합 · 작은 면적에서 UPEH 극대화')),
    ('wonik-tin', 'Advance ALD TiN', '원익IPS', METAL, 'wonik_tin', dict(
        method='ALD TiN·TiSiN (저저항)', status=ON_SALE, figures=NO_FIG, adoption=NO_FIG, apps='BCAT · BG · 워드라인 · 커패시터',
        tech='중립에 가까운 응력 · 패턴 쓰러짐(zipping) 억제 · 습식 식각 내성')),
    ('wonik-lepida', 'LEPIDA', '원익IPS', METAL, 'wonik_lepida', dict(
        method='Co 캡핑 순환 CVD (영역 선택 성장)', status=ON_SALE, figures=NO_FIG, adoption=NO_FIG, apps='로직(DRAM) 구리 배선 코발트 캡핑',
        tech='고진공 전세정 통합 · 영역 선택 성장(ASG)')),
    ('wonik-levata', 'LEVATA', '원익IPS', FURNACE, 'wonik_levata', dict(
        method='배치 LPCVD Poly-Si (수직로)', status=ON_SALE, config='배치 최대 175장', figures=NO_FIG, adoption=NO_FIG,
        apps='액티브·비트라인 마스크 Poly · 셀 Poly · 콘택 Poly (도핑·비도핑)', lineup='LEVATA (산화·열처리용 모델도 있음)',
        tech='E-BTM 히터 · 저온 ISD로 부품 교체 주기 연장 · 핵심 부품 자동화')),
    ('wonik-prosel', 'ProSel', '원익IPS', EPI, 'wonik_prosel', dict(
        method='미니 배치 선택적 에피 (Si·SiGe)', status=ON_SALE, config='시스템당 10장 동시', figures=NO_FIG, adoption=NO_FIG,
        apps='채널 SiGe · DRAM 스토리지 노드 콘택 · Si/SiGe 다층 · SOI 대체', tech='등온 반응기 · 공·자전 · 인시투 두께·Ge 농도 모니터링')),
    # ---------------- 주성엔지니어링 ----------------
    ('jusung-sdp', 'SDP System', '주성엔지니어링', ALD, 'jus_p', dict(
        method='ALD·CVD (공간 분할 플라즈마)', status=ON_SALE, launched=('2003', 'jus_h'), config='한 챔버에서 5~6장 동시', figures=NO_FIG,
        adoption=NO_FIG, apps='초미세 DRAM · 200단 이상 3D NAND · 10 nm 이하 로직 박막 (300°C 이하 저온)', tech='무손상 플라즈마')),
    ('jusung-guidance', 'Guidance Series', '주성엔지니어링', ALD, 'jus_p', dict(
        method='ALG·ALD·CVD', status=ON_SALE, launched=('2014', 'jus_h'), figures=NO_FIG, adoption=NO_FIG,
        apps='최신 소자 박막 (단차 피복·응력 조절)', tech='시공간 분할 조정으로 다양한 레시피')),
    ('jusung-eureka', 'Eureka', '주성엔지니어링', EPI, 'jus_p', dict(
        method='에피택시', status=ON_SALE, figures=NO_FIG, adoption=NO_FIG, apps='초순수 에피막', tech='증착 속도를 높여 생산 효율 극대화')),
    # ---------------- 유진테크 ----------------
    ('eugene-bluejay', 'BlueJay', '유진테크', FURNACE, 'eug_bluejay', dict(
        method='단일 웨이퍼 열 LPCVD (다중 챔버)', status=ON_SALE, config='최대 800°C · 이중 구역 온도 제어', figures=NO_FIG,
        launched=('2004', 'dart_eugene'),
        adoption=('회사 연혁: 2003-12 Nitride CVD 장비 첫 수출(Hynix America) · 2007-03 삼성전자에 300 mm Nitride CVD 공급 (제품명 미기재)', 'eug_h'),
        apps='Poly·a-Si · SiN · SiBN · SiOCN · SiO2 (3D NAND 채널 Si·ON 적층, DRAM 하드마스크 등)',
        lineup='BlueJay · BlueJay-e(소형, 낮은 CoO)', tech='기존 배치 퍼니스 대비 낮은 열 예산 · 인시투 건식 세정')),
    ('eugene-harrier-l', 'Harrier-L', '유진테크', FURNACE, 'eug_harrier_l', dict(
        method='대형 배치 열·플라즈마 ALD·LPCVD', status=ON_SALE, config='배치 최대 150장 · 7+1 구역 히터', figures=NO_FIG,
        launched=('2021', 'dart_eugene'), adoption=('사업보고서: 3D 소자용 12인치 배치형 열·플라즈마 ALD 설비 2019-07~2021 개발 성공, 판매 중 (과제명 기준)', 'dart_eugene'),
        apps='초박막 a-Si · 저온 고품질 산화막·질화막 · 3D NAND 터널·블로킹·갭필 산화막 · 스페이서', tech='고진공 컨덕턴스 · 인시투 세정')),
    ('eugene-harrier-m', 'Harrier-M', '유진테크', FURNACE, 'eug_harrier_m', dict(
        method='미니 배치 ALD (400~850°C)', status=ON_SALE, config='이중 튜브 · 5+1 구역 히터', figures=NO_FIG,
        launched=('2020', 'dart_eugene'), adoption=('사업보고서: 차세대 3D NAND용 미니 배치 ALD 2017~2020 개발 성공, 판매 중 (과제명 기준)', 'dart_eugene'),
        apps='PMOS TiN · low-k 스페이서 SiOCN · ALD SiO·SiN · 차지 트랩 질화막 · 커패시터 TiN 전극', tech='좁은 간격·넓은 보트 피치의 층류')),
    # ---------------- 테스 ----------------
    ('tes-challenger', 'Challenger', '테스', PECVD, 'tes_p', dict(
        method='PECVD 탄소 하드마스크 (300~650°C)', status=ON_SALE, figures=NO_FIG, launched=('2013', 'dart_tes'),
        adoption=('매출 주력 제품 (Challenger 300HTi·HTx 등)', 'dart_tes'),
        lineup=('HT+(2013)·HTi(2014)·HTx(2015)·HTe·HTA(2018)·SE/SE+(2024) 양산 적용 · Challenger TE(EUV 하부층, 개발 중)', 'dart_tes'),
        apps='라인·콘택·고종횡비 식각용 하드마스크 · 갭필 탄소·탄소 라이너 · EUV 하부층 (DRAM·3D NAND·로직)',
        tech='2구역 히터로 가장자리 조정 · 금속 도핑 탄소(선택비·제거 용이)')),
    ('tes-cygnus', 'CYGNUS', '테스', PECVD, 'tes_p', dict(
        method='PECVD 저온 식각 하드마스크 (ICP 방식 고밀도 ACL)', status=('개발 중 (2023~)', 'dart_tes'), figures=NO_FIG,
        adoption=('국내 첫 ICP 방식 저온 ACL 증착 (사업보고서상 2023~ 진행 중)', 'dart_tes'), apps='DRAM 식각 하드마스크',
        tech='높은 식각 선택비 · 낮은 선폭 거칠기(LWR)')),
    ('tes-keid', 'KEID', '테스', BACK, 'tes_p', dict(
        method='뒷면 PECVD (SiO2·SiN, 300~550°C)', status=ON_SALE, figures='휨 ±500 µm 제어', launched=('2022', 'dart_tes'),
        adoption=('2022 양산 적용 · 국내 최초 휨 제어 뒷면 증착', 'dart_tes'),
        apps='웨이퍼 휨 제어 · 오버레이·뒷면 손상 개선', tech='균일도·저결함·균열 저항')),
    ('tes-saiph', 'SAIPH', '테스', PECVD, 'tes_p', dict(
        method='PECVD low-k', status=ON_SALE, config='트윈·쿼드 챔버', figures='k=2.5~3.0', launched=('2022', 'dart_tes'),
        adoption=('2022 양산 적용 · 전량 수입하던 외산 장비 대체', 'dart_tes'), apps='DRAM·로직 low-k·ULK 산화막',
        tech='균일도·접착력·기계 특성')),
    ('tes-tetra', 'TETRA', '테스', PECVD, 'tes_p', dict(
        method='PECVD 유전막 (200~550°C)', status=('개발 중 (2019~)', 'dart_tes'), figures=NO_FIG,
        adoption=('국내 첫 쿼드 챔버 SiCN 장비, 외산 대체 목표 (사업보고서상 2019~ 진행 중)', 'dart_tes'),
        apps='식각 정지막·본딩 SiCN · 패시베이션 SiN · low-k·ULK · ON 적층 · 하이브리드 본딩 PE-SiCN', tech='여러 공정용 플랫폼')),
    ('tes-meissa', 'MEISSA', '테스', PECVD, 'tes_p', dict(
        method='PECVD (a-Si·SiON·고온 SiN)', status=ON_SALE, figures=NO_FIG, launched=('2021', 'dart_tes'),
        adoption=('2021 양산 적용 · 기존 ACL과 다른 a-Si 하드마스크', 'dart_tes'),
        apps='α-Si · SiON · 고온 SiN (DRAM·3D NAND)', tech='공정 전환 쉬움 · 높은 처리량')),
]

FIELD_KEYS = [c['id'] for c in COLUMNS if c['id'] not in ('name', 'country')]
METHOD_FAMILY = re.compile(r'(?<![A-Za-z])[A-Za-z]*(CVD|PVD|ALD)(?![A-Za-z])', re.IGNORECASE)


def process_families(method):
    """Use the sourced method for the tool. Application groups can mix methods."""
    found = {family.upper() for family in METHOD_FAMILY.findall(method)}
    return [family for family in ('CVD', 'PVD', 'ALD') if family in found]


def amat_rows():
    out = []
    for pid, name, _group, release, fields in amat.PRODUCTS:
        f = {}
        for key, raw in fields.items():
            value, source = raw if isinstance(raw, tuple) else (raw, release)
            f[{'platform': 'config', 'features': 'adoption'}.get(key, key)] = (value, 'amat_' + source)
        f.setdefault('status', (ON_SALE, 'amat_' + release))
        out.append(('amat-' + pid, name, 'Applied Materials', AMAT_GROUP[pid], 'amat_' + release, f))
    return out


def build():
    sources = {sid: dict(title=title, url=url, checked=CHECKED, kind=kind, note=SOURCE_NOTE[kind])
               for sid, (title, url, kind) in SOURCES.items()}
    rows = []
    for pid, name, company, group, page, fields in amat_rows() + PRODUCTS:
        if company not in COMPANIES or group not in GROUPS:
            raise ValueError(f'{pid}: unknown company/group')
        unknown = set(fields) - set(FIELD_KEYS)
        if unknown:
            raise ValueError(f'{pid}: unknown fields {unknown}')
        merged = dict(fields, page=sources[page]['url'])
        for (rid, key), raw in USER_VALUES.items():
            if rid == pid:
                merged[key] = raw
        reviews = {}
        for key, raw in merged.items():
            value, source = raw if isinstance(raw, tuple) else (raw, page)
            if source not in sources:
                raise ValueError(f'{pid}.{key}: unknown source {source}')
            reviews[key] = dict(value=value, source=source, note=KIND_NOTE[sources[source]['kind']])
        reviews['name'] = dict(value=name, source=page, note='제조사 공식 제품명')
        reviews['country'] = dict(value=COMPANIES[company], source=page, note='제조사 본사 국가')
        families = process_families(reviews.get('method', {}).get('value', ''))
        rows.append(dict(id=pid, sheet_row=None, name=name, company=company, group=group, original={}, reviews=reviews,
                         process_families=families,
                         review_note='제조사 공식 자료 기준. 처리량은 제조사가 직접 공개한 경우만 넣고, 가격은 확인된 자료가 생기면 출처와 함께 채웁니다.'))
    companies = [c for c in COMPANIES if any(r['company'] == c for r in rows)]
    return dict(
        id='process_dep_specs', name='증착 장비 · 업체별 비교', table_family='process', official_only=True,
        short_name='증착 장비', manual=True, frequency='irregular', source='각 제조사 공식 제품 페이지·보도자료·연혁',
        source_url='', source_label='출처는 아래 목록',
        basis_label='제조사 공식 자료 기준', updated=CHECKED, fetched=CHECKED,
        update_note='제조사 자료를 확인한 날짜 기준 스냅샷입니다. 새 장비·처리량·가격 자료가 생기면 scripts/build_process_dep_specs.py에 출처와 함께 추가합니다.',
        evidence_text=('모든 값은 각 제조사의 공식 제품 페이지, 보도자료, 회사 연혁에서 확인했습니다. 셀에 마우스를 올리면 그 값이 적힌 자료가 나옵니다. '
                       '처리량(WPH)은 TEL·Piotech처럼 제조사가 직접 밝힌 장비만 채웠고, 가격은 비워 뒀습니다.'),
        columns=COLUMNS, rows=rows, groups=GROUPS, name_key='name', default_group='all', default_view='overview', views=VIEWS,
        sources=sources, company_order=companies, countries={c: COMPANIES[c] for c in companies},
        group_label='증착 분야', item_label='장비', search_placeholder='장비명·막·공정 검색',
        caption='제조사 공식 자료 기준 · 출시는 제조사가 밝힌 출시·발표·첫 출하 시점 (연도만 있으면 연도)',
        evidence_summary=f'{len(companies)}개 업체 · {len(rows)}개 장비 · 모든 값 제조사 공식 자료 확인',
        scroll_hint='셀에 마우스를 올리면 근거 · 맨 오른쪽 상세',
        note=('같은 증착 분야(PECVD·ALD·금속·PVD·갭필·에피·퍼니스 등)에서 업체별 장비를 비교합니다. 위 대결표는 분야별로 각 업체가 내놓은 장비와 '
              '출시 연도를, 아래 표는 장비별 세부 내용을 보여 줍니다. 처리량은 제조사가 직접 밝힌 값만(TEL LEXIA-EX 100 WPH, Piotech PECVD 200~260 WPH) '
              '넣었고 측정 조건이 제각각이라 단순 비교하면 안 됩니다. 비용 우위는 제조사가 밝힌 주장(면적·CO2·소유비용 등)만 옮겼습니다. '
              '"출시"는 제조사가 밝힌 시점이고 기준이 제각각(출시·발표·첫 출하·개발 완료)이라 셀에 마우스를 올려 근거를 확인하세요. '
              'Applied Materials 행은 보도자료의 발표일이라 오래된 제품군은 개량판 날짜입니다. 플라즈마 질화·산화 같은 처리 장비와 '
              '하이브리드 본딩 장비는 넣지 않았습니다. 국내 업체 출시일은 사업보고서(DART) 연구개발 실적의 양산 적용·개발 완료 시점입니다.'))


if __name__ == '__main__':
    OUT.write_text(json.dumps(build(), ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(OUT)
