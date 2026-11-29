"""Archive GNC Energy original DART statements, business sections and contracts.

API credentials remain in the environment, never in archived sources or logs.
"""
import argparse,datetime as dt,os,re,time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from collect_ring_sources import api,collect as collect_accounts
from dart_extractor import fetch_document_html
from fetch_cpu_companies import load,save

ROOT=Path(__file__).resolve().parents[1]
CACHE=ROOT/'.cache/gnc-energy'
META=ROOT/'manual/gnc-energy/company.json'
STATE=ROOT/'data/datacenter/gnc_source_state.json'
CORP='00626464';TICKER='119850'


def periodic(title):
    return bool(re.search(r'(?:사업|분기|반기)보고서\s*\(\d{4}\.\d{2}\)',title))


def contract(title):
    return '단일판매' in title or '공급계약' in title


def business_section(session,entry):
    receipt=entry['rcept_no'];path=CACHE/'business'/(receipt+'.html')
    if path.exists():return path.read_text(encoding='utf-8'),None
    response=session.get('https://dart.fss.or.kr/dsaf001/main.do',params={'rcpNo':receipt},timeout=(10,45))
    response.raise_for_status();response.encoding='utf-8'
    candidates=[]
    for match in re.finditer(r'node\d+\[\'text\'\] = "([^"]+)";(.*?)(?=node\d+\[\'text\'\]|treeData.push|node\d+\[\'children\'\])',response.text,re.S):
        compact=re.sub(r'\s+','',match[1])
        priority=0 if '매출및수주' in compact else 1 if '사업의내용' in compact else None
        if priority is None:continue
        params=dict(re.findall(r'node\d+\[\'(rcpNo|dcmNo|eleId|offset|length|dtd)\'\] = "([^"]*)"',match[2]))
        if len(params)==6 and params['rcpNo']==receipt:candidates.append((priority,params))
    if not candidates:raise ValueError('DART business section unavailable')
    params=min(candidates,key=lambda c:c[0])[1]
    response=session.get('https://dart.fss.or.kr/report/viewer.do',params=params,timeout=(10,45))
    response.raise_for_status();response.encoding='utf-8'
    raw=response.text
    if not BeautifulSoup(raw,'html.parser').find('table'):raise ValueError('DART business section has no tables')
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(raw,encoding='utf-8')
    return raw,response.url


def collect(full=False):
    key=os.environ.get('DART_API_KEY')
    if not key:raise ValueError('DART_API_KEY not configured')
    CACHE.mkdir(parents=True,exist_ok=True)
    financial_status=collect_accounts(full,cache=CACHE/'accounts',metadata=META)
    asof=dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date().isoformat()
    prior=load(STATE,{})
    start='20140101' if full or not prior else str(int(asof[:4])-2)+'0101'
    session=requests.Session();entries=[];page=1
    while True:
        payload=api(session,'list.json',key,corp_code=CORP,bgn_de=start,end_de=asof.replace('-',''),last_reprt_at='N',page_count=100,page_no=page,sort='date',sort_mth='asc').json()
        if payload.get('status')=='013':break
        if payload.get('status')!='000':raise ValueError('GNC DART disclosure list unavailable')
        for entry in payload['list']:
            if entry.get('corp_code')!=CORP or entry.get('stock_code')!=TICKER:raise ValueError('GNC issuer mismatch')
            entries.append(entry)
        if page>=int(payload.get('total_page',1)):break
        page+=1;time.sleep(.15)
    if not entries:raise ValueError('GNC disclosure list unexpectedly empty')
    save(CACHE/'list.json',dict(checked=asof,entries=entries))
    known=set(prior.get('processed_receipts',[]))
    candidates=[e for e in entries if e['rcept_no'] not in known and (periodic(e['report_nm']) or contract(e['report_nm']))]
    def original(entry):
        receipt=entry['rcept_no'];own=requests.Session()
        try:
            if periodic(entry['report_nm']):
                raw,url=business_section(own,entry)
                return dict(entry=entry,path='business/'+receipt+'.html',kind='business',viewer_url=url),None
            path=CACHE/'contracts'/(receipt+'.html')
            if not path.exists():
                raw=fetch_document_html(own,key,receipt)
                path.parent.mkdir(parents=True,exist_ok=True);path.write_text(raw,encoding='utf-8')
            return dict(entry=entry,path='contracts/'+receipt+'.html',kind='contract'),None
        except Exception as error:
            return None,dict(receipt=receipt,error=type(error).__name__)
    reports=[];errors=[]
    with ThreadPoolExecutor(max_workers=3) as pool:
        for result,error in pool.map(original,candidates):
            if error:errors.append(error)
            else:reports.append(result)
    status=dict(checked=asof,list_ok=True,ok=not errors,account_status=financial_status,reports=reports,errors=errors)
    save(CACHE/'status.json',status)
    print('GNC sources:',len(entries),'filing metadata;',len(reports),'new business/contract originals;',len(errors),'review items',flush=True)
    return status


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--full-history',action='store_true')
    collect(p.parse_args().full_history)
