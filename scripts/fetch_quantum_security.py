"""Refresh financial and share-price cards for listed quantum-security issuers."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import datetime as dt

import requests

from fetch_cpu_companies import save
from fetch_quantum import MANUAL, OUT, document, load
from quantum_security_dart import collect_domestic
from quantum_security_prices import collect_price
from quantum_security_sec import build_rows, refresh
from quantum_sources import METRICS
from shipbuilding_equipment_sources import accounts


def collect(asof, *, offline=False, full_history=False):
    companies = load(MANUAL/'security_companies.json',{})
    state = load(OUT/'security_state.json',{'domestic':{},'foreign':{}})
    domestic = state['domestic']
    foreign = state['foreign']
    with ThreadPoolExecutor(max_workers=5) as pool, requests.Session() as session:
        session.headers['User-Agent'] = 'industry-dashboard personal research wkorotk@gmail.com'
        prices = {}
        if not offline:
            prices = {k:pool.submit(collect_price,k,m,asof,load(OUT/f'price_quantum_{k}.json',{}))
                      for k,m in companies.items()}
            updates = pool.submit(collect_domestic,companies,{k:v['reports'] for k,v in domestic.items()},asof,full_history=full_history)
            for key, meta in companies.items():
                if not meta.get('cik'):
                    continue
                old = foreign.get(key,{})
                statements, accessions, errors = refresh(session,key,meta,old,asof)
                foreign[key] = dict(old, statements=statements, accessions=accessions, errors=errors, checked=asof)
            for key,(reports, errors) in updates.result().items():
                domestic[key] = dict(reports=reports, errors=errors, checked=asof)
        docs = {}
        for key, meta in companies.items():
            if key != 'ionq':
                korean = meta['currency']=='KRW'
                entry = (domestic if korean else foreign).get(key,{})
                rows = accounts(entry.get('reports',[]),asof) if korean else build_rows(entry.get('statements',[]),meta)
                if not rows or not all(any(metric in row for row in rows) for metric in METRICS):
                    raise ValueError(f'{key}: no complete financial series')
                errors = entry.get('errors',[])
                checked = entry.get('checked',asof)
                opts = dict(meta, display_currency=meta['currency'],
                            comparability_note='상장사 전체 실적이며 각 기업의 공시 통화와 회계 기준을 따릅니다.',
                            financial_source='DART · 정기 공시' if korean else 'SEC · 공식 연결 공시')
                cohort = dict(rows=rows, checked=checked, fetched=checked,
                              status='partial' if errors else 'ok', source_errors=errors)
                for metric in METRICS:
                    doc = document(key,metric,opts,cohort,{})
                    doc.pop('description',None)
                    docs[doc['id']] = doc
                print(key,len(rows),'financial periods',len(errors),'source messages',flush=True)
            doc = prices[key].result() if not offline else load(OUT/f'price_quantum_{key}.json',{})
            if not doc.get('series'):
                raise ValueError(f'{key}: no valid share-price history')
            docs[doc['id']] = doc
        for key, doc in docs.items():
            save(OUT/f'{key}.json',doc)
        if not offline:
            save(OUT/'security_state.json',state)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--offline',action='store_true',help='Rebuild the charts from the committed, verified histories')
    parser.add_argument('--full-history',action='store_true',help='Recheck all available Korean reporting periods')
    args = parser.parse_args()
    asof = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date().isoformat()
    collect(asof,offline=args.offline,full_history=args.full_history)
