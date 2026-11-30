"""Refresh native Korean results from the OpenDART account API."""
from concurrent.futures import ThreadPoolExecutor
import io
import os
import xml.etree.ElementTree as ET
import zipfile

import requests

from fetch_shipbuilding_equipment import api
from shipbuilding_equipment_sources import end, report


REPORTS = {1: '11013', 2: '11012', 3: '11014', 4: '11011'}


def registry(session, key, companies):
    bundle = api(session,'corpCode.xml',key).content
    with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
        root = ET.fromstring(archive.read('CORPCODE.xml'))
    wanted = {m['ticker'] for m in companies.values()}
    result = {}
    for entry in root.findall('list'):
        ticker = entry.findtext('stock_code','').strip()
        if ticker in wanted:
            if ticker in result:
                raise ValueError('Ambiguous OpenDART issuer ticker '+ticker)
            result[ticker] = entry.findtext('corp_code')
    return result


def collect_issuer(issuer, key, first, previous, asof, full_history):
    available = {(r['year'],r['quarter']):r for r in previous}
    errors = []
    last_year = int(asof[:4])
    first_year = first if full_history else max(first,last_year-1)
    with requests.Session() as session:
        for year in range(first_year, last_year+1):
            for quarter, code in REPORTS.items():
                if end(year,quarter)>asof:
                    continue
                for fs in ('CFS','OFS'):
                    try:
                        payload = api(session,'fnlttSinglAcntAll.json',key,corp_code=issuer,bsns_year=year,
                                      reprt_code=code,fs_div=fs).json()
                        if payload.get('status')=='013':
                            continue
                        if payload.get('status')!='000':
                            raise ValueError('OpenDART '+str(payload.get('status')))
                        item = report(payload['list'],year,quarter,issuer,fs)
                        if any(f['filed']>asof for f in item['fields'].values()):
                            break
                        if available.get((year,quarter),{}).get('fs_div')=='CFS' and fs=='OFS':
                            break
                        available[year,quarter] = item
                        break
                    except (ValueError,KeyError) as error:
                        errors.append(f'{year} Q{quarter} · {error}')
                        break
    return [available[k] for k in sorted(available)], errors


def collect_domestic(companies, previous, asof, *, full_history=False):
    selected = {k:m for k,m in companies.items() if m['currency']=='KRW'}
    key = os.getenv('DART_API_KEY')
    if not key:
        return {k:(previous.get(k,[]),['OpenDART 연결 환경 미설정 · 기존 자료 유지']) for k in selected}
    with requests.Session() as session:
        try:
            ids = registry(session,key,selected)
        except (ValueError,KeyError,ET.ParseError,zipfile.BadZipFile):
            return {k:(previous.get(k,[]),['OpenDART 종목 코드 조회 실패 · 기존 자료 유지']) for k in selected}
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = {k:pool.submit(collect_issuer,ids[m['ticker']],key,m.get('first_year',2018),
                             previous.get(k,[]),asof,full_history or not previous.get(k)) for k,m in selected.items() if m['ticker'] in ids}
        return {k:jobs[k].result() if k in jobs else (previous.get(k,[]),['OpenDART 종목 확인 필요'])
                for k in selected}
