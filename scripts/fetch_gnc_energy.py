"""Publish GNC financials, reported backlog and a DART disclosure monitor."""
import argparse,copy,datetime as dt,json
from pathlib import Path

from collect_gnc_energy_sources import CACHE,META,STATE,collect as collect_sources
from fetch_cpu_companies import load,save
from fetch_cosmetics import offline,views
from fetch_korea_equipment import normalize
from gnc_energy import category,filed,group_contracts,parse_backlog,parse_contract,url

ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'data/datacenter'
FINANCIAL=OUT/'gnc_financial_state.json'


def source_state(old,asof):
    status=load(CACHE/'status.json',{})
    entries=load(CACHE/'list.json',{});filings={r['rcept_no']:r for r in old.get('filings',[])}
    filings.update({r['rcept_no']:r for r in entries.get('entries',[]) if filed(r['rcept_no'])<=asof})
    reports={r['receipt']:r for r in old.get('business_reports',[])}
    contracts={r['receipt']:r for r in old.get('contracts',[])}
    processed=set(old.get('processed_receipts',[]));errors={e['receipt']:e for e in old.get('errors',[]) if e.get('receipt')}
    for error in status.get('errors',[]):errors[error['receipt']]=error
    for item in status.get('reports',[]):
        entry=item['entry'];receipt=entry['rcept_no']
        if filed(receipt)>asof:continue
        try:
            raw=(CACHE/item['path']).read_text(encoding='utf-8')
            if item['kind']=='business':reports[receipt]=parse_backlog(raw,entry,item.get('viewer_url'))
            else:
                row=parse_contract(raw,entry)
                row['related_receipts']=sorted(set(row['related_receipts'])|set(item.get('related_receipts',[])))
                row['relation_basis']='DART 본문·정정 공시 목록 및 원문 관련공시 링크'
                contracts[receipt]=row
            processed.add(receipt);errors.pop(receipt,None)
        except Exception as error:errors[receipt]=dict(receipt=receipt,error=type(error).__name__)
    if not filings or not reports or not contracts:raise ValueError('No verified GNC disclosure foundation')
    if not any(r['value_krw'] is not None for r in reports.values()):raise ValueError('No confirmed GNC backlog')
    return dict(checked=status.get('checked',old.get('checked')),fetched=status.get('checked',old.get('fetched')) if not errors and status.get('list_ok',False) else old.get('fetched'),
                list_ok=status.get('list_ok',False),filings=sorted(filings.values(),key=lambda r:r['rcept_no']),
                business_reports=sorted(reports.values(),key=lambda r:r['receipt']),contracts=sorted(contracts.values(),key=lambda r:r['receipt']),processed_receipts=sorted(processed),errors=list(errors.values()))


def financial_documents(meta,state):
    spec=meta['companies']['gnc'];co=state['companies']['gnc'];result={}
    for metric,name in [('revenue','매출'),('profit','영업이익'),('capex','CAPEX')]:
        vv=views(co,metric,spec);default='quarter' if 'quarter' in vv else 'annual';identifier='company_gnc_'+metric
        doc=dict(id=identifier,name='지엔씨에너지 · '+name,unit='KRW 백만',company_kpi=True,compact_tooltip=True,compact_ticks=True,span_gaps=False,table_limit=120,
                 source='DART · 지엔씨에너지 정기보고서',fetched=co['fetched'],description=spec['scope']+'. '+spec['note'],
                 basis_details=[dict(label='기업·사업 범위',value=spec['scope']+'. '+spec['note']),
                     dict(label='재무 기준',value='연결 우선. 연결 미공시 기간의 별도 재무는 각 시점의 표·원문에 표시합니다. 서로 다른 기준의 누적 금액은 차감하지 않습니다.'),
                     dict(label='분기와 연간',value='실제 3개월·완결 회계연도를 구분합니다. 4분기는 연간−9개월, 현금흐름은 동일 연도·동일 기준 누적−직전 누적으로 계산합니다. 미확인 분기는 공백입니다.'),
                     dict(label='CAPEX',value='유형자산 취득 현금지출입니다. 무형자산·투자부동산·금융자산·M&A·비현금 리스는 제외합니다. 고객사의 데이터센터 투자액이나 수주액과 다릅니다.'),
                     dict(label='공시 기준일',value=co['checked']+' · '+('원문 확인 완료' if co['ok'] else '조회 실패 · 마지막 성공 이력 유지'))],
                 collection_status=dict(ok=co['ok'],checked=co['checked'],message='DART 원문 확인 완료' if co['ok'] else '조회 실패 · 마지막 성공 이력 유지'),series_views=vv,default_view=default)
        doc.update(copy.deepcopy(vv[default]));doc.pop('label',None);result[identifier]=doc
    return result


def backlog_document(state):
    selected={}
    for report in sorted(state['business_reports'],key=lambda r:r['receipt']):selected[report['period']]=report
    rows=sorted(selected.values(),key=lambda r:r['period']);valid=[r for r in rows if r['value_krw'] is not None]
    refs={r['period']:dict(url=r['viewer_url'],label=r['title'],supporting_sources=[dict(url=r['url'],label='DART 정기보고서')]) for r in valid}
    return dict(id='gnc_backlog',name='지엔씨에너지 · 발전기 수주잔고',unit='억 원',frequency='quarterly',quarter_labels=True,compact_ticks=True,span_gaps=False,zero_baseline=True,wide_card=True,table_limit=120,
                updated=valid[-1]['period'],fetched=state['fetched'],source='DART · 매출 및 수주상황',source_url=valid[-1]['url'],
                series={'수주잔고':[[r['period'],r['value_krw']/1e8 if r['value_krw'] is not None else None] for r in rows]},default_series=['수주잔고'],point_sources=refs,
                point_notes={r['period']:[r['basis'],r['excerpt'],'공시 원금액: '+str(r['value_krw'])+'원 · '+r['method']] for r in valid},
                description='분기말 발전기 사업 수주잔고의 공시 잔액입니다. 최신 보고서는 별도 기준이며 데이터센터 외 프로젝트도 포함합니다. 분기 신규수주나 계약 공시 금액의 합계가 아닙니다.',
                basis_details=[dict(label='기말 잔액',value='정기보고서 매출 및 수주상황의 현재 수주잔고를 그대로 추출합니다. 누적값 차감이나 공시 계약금액 합산을 하지 않습니다.'),
                    dict(label='사업·재무 범위',value='발전기 사업의 수주 공시입니다. 최신 보고서는 별도 기준을 명시합니다. 과거 보고서의 연결/별도 미기재는 미기재로 표시하며 전사 연결 매출과 같은 범위라고 가정하지 않습니다.'),
                    dict(label='과거와 정정',value='각 결산일에 제출된 최신 정기보고서를 선택합니다. 과거 미확인 금액은 공백으로 남기며 단위·문구·접수번호를 공개 수집 기록에 보존합니다.')],
                collection_status=dict(ok=state.get('list_ok',False) and not state['errors'],checked=state['checked'],message='DART 원문 확인 완료' if state.get('list_ok',False) and not state['errors'] else '일부 원문 확인 필요 · 마지막 성공 이력 유지'))


def watch_document(state,asof):
    filings=[]
    for entry in reversed(state['filings']):
        receipt=entry['rcept_no'];title=entry['report_nm'].strip()
        filings.append(dict(receipt=receipt,filed=filed(receipt),title=title,url=url(receipt),category=category(title),is_correction='정정' in title,remark=entry.get('rm','')))
    return dict(id='gnc_disclosures',name='지엔씨에너지 DART 공시',asof=asof,checked=state['checked'],fetched=state['fetched'],
                source='DART · 지엔씨에너지',source_url='https://dart.fss.or.kr/dsab002/main.do?autoSearch=true&textCrpNm=119850',
                filings=filings,contracts=group_contracts(state['contracts'],asof),backlog_reports=state['business_reports'],
                collection_status=dict(ok=state.get('list_ok',False) and not state['errors'],checked=state['checked'],errors=state['errors']))


def run(refresh=False,full=False,from_state=False):
    asof=dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date().isoformat()
    meta=load(META,{});prior=load(STATE,{});old_financial=load(FINANCIAL,dict(companies={}))
    if from_state:
        state=copy.deepcopy(prior);financial=copy.deepcopy(old_financial)
    else:
        if refresh:
            try:collect_sources(full)
            except Exception:
                if not prior or not old_financial.get('companies'):raise
                status=load(CACHE/'status.json',{})
                status.update(checked=asof,list_ok=False,ok=False,reports=[],errors=[dict(receipt='',error='Original source collection unavailable')],account_status={'gnc':dict(ok=False)})
                save(CACHE/'status.json',status)
        status=load(CACHE/'status.json',{})
        financial=offline(meta,old_financial,asof,status.get('account_status'),cache=CACHE/'accounts',normalize_report=normalize)
        # Rebuilding cached originals is not a new successful source check.
        checked=status.get('account_status',{}).get('gnc',{}).get('checked')
        if financial['companies']['gnc']['ok'] and checked:
            financial['companies']['gnc'].update(fetched=checked,checked=checked)
            financial.update(fetched=checked,checked=checked)
        state=source_state(prior,asof)
    if not state or not financial.get('companies'):raise ValueError('Missing GNC source state')
    docs=financial_documents(meta,financial);docs['gnc_backlog']=backlog_document(state);docs['gnc_disclosures']=watch_document(state,asof)
    # Build everything before publication. Source failure keeps prior facts and
    # exposes the failed check instead of inventing a fresh success timestamp.
    save(STATE,state);save(FINANCIAL,financial)
    for identifier,doc in docs.items():save(OUT/(identifier+'.json'),doc)
    print('GNC:',len(financial['companies']['gnc']['rows']),'quarters;',len(state['business_reports']),'business reports;',len(state['filings']),'filings;',len(docs['gnc_disclosures']['contracts']),'contract histories;',len(state['errors']),'review items',flush=True)
    return docs


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--refresh',action='store_true');p.add_argument('--full-history',action='store_true');p.add_argument('--from-state',action='store_true');a=p.parse_args();run(a.refresh,a.full_history,a.from_state)
