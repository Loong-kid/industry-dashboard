"""Exercise GNC navigation, financial periods, DART filters and contract revisions."""
import argparse
from pathlib import Path
from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parents[1]


def verify(base):
    output=ROOT/'tmp/gnc-energy/ui';output.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as p:
        browser=p.chromium.launch(channel='chrome',headless=True)
        for width in (1440,390):
            for theme in ('light','dark'):
                page=browser.new_page(viewport={'width':width,'height':1050},color_scheme=theme)
                errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
                page.goto(base+'#/datacenter/korea',wait_until='networkidle')
                if page.locator('#site-gate').count():
                    page.evaluate("() => {if(window.SITE_GATE)localStorage.setItem('site_gate_pass',window.SITE_GATE.hash)}")
                    page.reload(wait_until='networkidle')
                page.wait_for_function('typeof state!=="undefined" && state.datacenterKoreaView==="market" && !document.querySelector(".page-loading")')
                nav=page.get_by_role('navigation',name='한국 데이터센터 분류',exact=True)
                expect(nav.get_by_role('link',name='시장 현황',exact=True)).to_have_attribute('aria-current','page')
                expect(page.locator('.gnc-energy')).to_have_count(0)
                nav.get_by_role('link',name='지엔씨에너지',exact=True).click()
                page.wait_for_function('state.datacenterKoreaView==="gnc" && !document.querySelector(".page-loading") && document.querySelector(".gnc-energy")')
                expect(page.locator('#page-title')).to_have_text('데이터센터 · 한국 · 지엔씨에너지')
                assert page.evaluate('Object.keys(Chart.instances).length')==4
                assert page.evaluate('currentTarget().workflow')=='update-gnc-energy.yml'
                assert page.locator('#refresh-label').inner_text()=='지엔씨에너지 갱신'
                assert 'undefined' not in page.locator('#content').inner_text()
                assert not page.locator('#content .is-error').count()
                assert not page.evaluate('document.documentElement.scrollWidth>innerWidth')
                page.screenshot(path=str(output/f'financial-{width}-{theme}.png'))
                card=page.locator('.card').filter(has=page.get_by_text('지엔씨에너지 · 매출',exact=True))
                card.get_by_role('button',name='연간',exact=True).click()
                page.wait_for_function('state.cardViews.company_gnc_revenue==="annual"')
                assert page.evaluate('Object.keys(Chart.instances).length')==4
                assert card.locator('canvas').evaluate('(canvas)=>Chart.getChart(canvas).data.labels.some(d=>String(d).includes("2014"))')
                card.get_by_role('button',name='분기',exact=True).click()
                page.wait_for_function('state.cardViews.company_gnc_revenue==="quarter"')
                page.locator('#range-picker [data-range="3y"]').click()
                page.wait_for_function('state.range==="3y" && !document.querySelector(".page-loading")')
                assert page.evaluate('Object.keys(Chart.instances).length')==4
                root=page.get_by_role('region',name='지엔씨에너지 공시 모니터',exact=True)
                doc=page.evaluate('state.docs.get("data/datacenter/gnc_disclosures.json")')
                contracts=root.get_by_role('region',name='지엔씨에너지 공급계약',exact=True)
                csearch=root.get_by_label('계약·상대방 검색',exact=True)
                csearch.fill('안산 AIDC');expect(contracts.locator('tbody>tr')).to_have_count(1)
                assert '씨제이대한통운' in contracts.inner_text()
                csearch.fill('no-contract-matches');assert '조건에 맞는 공시가 없습니다' in contracts.inner_text()
                csearch.fill('국가AI컴퓨팅센터');expect(contracts.locator('tbody>tr')).to_have_count(1)
                contracts.locator('summary').first.click()
                assert '359.61억 원' in contracts.inner_text()
                assert '959.61억 원' in contracts.inner_text()
                csearch.fill('')
                if len(doc['contracts'])>20:root.get_by_role('button',name='계약 더 보기',exact=True).click()
                expect(contracts.locator('tbody>tr')).to_have_count(min(40,len(doc['contracts'])))
                contracts.scroll_into_view_if_needed();page.screenshot(path=str(output/f'contracts-{width}-{theme}.png'))
                filings=root.get_by_role('region',name='지엔씨에너지 DART 공시',exact=True)
                root.get_by_label('공시 분류',exact=True).select_option('전체')
                expect(filings.locator('tbody>tr')).to_have_count(min(30,len(doc['filings'])))
                root.get_by_role('button',name='공시 더 보기',exact=True).click()
                expect(filings.locator('tbody>tr')).to_have_count(min(60,len(doc['filings'])))
                root.get_by_label('공시연도',exact=True).select_option('2026')
                root.get_by_label('정정 공시만',exact=True).check()
                wanted=[r for r in doc['filings'] if r['filed'].startswith('2026') and r['is_correction']]
                expect(filings.locator('tbody>tr')).to_have_count(min(30,len(wanted)))
                root.get_by_role('button',name='공시 필터 초기화',exact=True).click()
                search=root.get_by_label('공시 제목·접수번호 검색',exact=True)
                search.fill('20261127900213');expect(filings.locator('tbody>tr')).to_have_count(1)
                expect(filings.locator('a')).to_have_attribute('href','https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20261127900213')
                search.fill('no-filing-matches');assert '조건에 맞는 공시가 없습니다' in filings.inner_text()
                search.fill('');filings.scroll_into_view_if_needed();page.screenshot(path=str(output/f'filings-{width}-{theme}.png'))
                root.get_by_text('수주잔고 원문·과거 공시 확인',exact=True).click()
                evidence=root.get_by_role('region',name='수주잔고 공시 근거',exact=True)
                expect(evidence.locator('tbody>tr')).to_have_count(len({r['period'] for r in doc['backlog_reports']}))
                assert '7,264억 원' in evidence.inner_text()
                assert not page.evaluate('document.documentElement.scrollWidth>innerWidth')
                page.goto(base+'#/datacenter/us/neocloud',wait_until='networkidle')
                page.wait_for_function('state.subtab==="us" && state.datacenterView==="neocloud" && !document.querySelector(".page-loading")')
                expect(page.locator('.gnc-energy')).to_have_count(0)
                assert 'CoreWeave' in page.locator('#content').inner_text()
                page.goto(base+'#/datacenter/korea/unknown',wait_until='networkidle')
                page.wait_for_function('state.datacenterKoreaView==="market" && !document.querySelector(".page-loading")')
                expect(page.locator('.gnc-energy')).to_have_count(0)
                assert not page.evaluate('document.documentElement.scrollWidth>innerWidth')
                assert not errors,errors
                page.close();print('PASS',width,theme,'Korea/US navigation, quarterly/annual financials, backlog, contract revisions, DART search/year/category filters and pagination',flush=True)
        browser.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--url',default='http://127.0.0.1:8819/')
    verify(parser.parse_args().url)
