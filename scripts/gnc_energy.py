"""GNC Energy disclosure interpretation, with auditable amounts and revisions."""
import calendar,datetime as dt,re
from collections import defaultdict
from bs4 import BeautifulSoup
from dart_extractor import parse_all_fields,parse_supply_contract

CORP='00626464';TICKER='119850'
UNITS={'원':1,'천원':1000,'백만원':1000000,'억원':100000000,'억':100000000}


def compact(value):return re.sub(r'\s+','',value or '')
def url(receipt):return 'https://dart.fss.or.kr/dsaf001/main.do?rcpNo='+receipt
def filed(receipt):return receipt[:4]+'-'+receipt[4:6]+'-'+receipt[6:8]


def date(value):
    match=re.search(r'(20\d{2})\D+(\d{1,2})\D+(\d{1,2})',value or '')
    if not match:return None
    try:return dt.date(*map(int,match.groups())).isoformat()
    except ValueError:return None


def numeric(value):
    value=compact(value).replace(',','')
    return float(value) if re.fullmatch(r'\d+(?:\.\d+)?',value) else None


def category(title):
    if '단일판매' in title or '공급계약' in title:return '공급계약'
    if re.search(r'(사업|분기|반기)보고서\s*\(',title):return '정기보고서'
    if any(s in title for s in ('배당','자기주식','유상증자','무상증자','전환사채','신주인수권','전환청구','주식소각','주식분할')):return '자본·주주환원'
    if any(s in title for s in ('신규시설','시설투자','타법인','영업양수','합병','분할','주요사항보고')):return '투자·사업'
    if any(s in title for s in ('실적','손익','공정공시','기업설명회')):return '실적·IR'
    if any(s in title for s in ('보유상황','소유상황','주식등의대량')):return '지분·임원'
    return '기타'


def grid(table):
    result=[];pending={}
    for tr in table.find_all('tr'):
        row=[];col=0
        for cell in tr.find_all(['td','th'],recursive=False):
            while col in pending:
                value,left=pending[col];row.append(value)
                if left==1:del pending[col]
                else:pending[col]=(value,left-1)
                col+=1
            value=cell.get_text(' ',strip=True)
            for _ in range(int(cell.get('colspan',1))):
                row.append(value)
                if int(cell.get('rowspan',1))>1:pending[col]=(value,int(cell['rowspan'])-1)
                col+=1
        while col in pending:
            value,left=pending[col];row.append(value)
            if left==1:del pending[col]
            else:pending[col]=(value,left-1)
            col+=1
        if row:result.append(row)
    return result


def parse_backlog(raw,entry,viewer_url=None):
    receipt=entry['rcept_no'];title=entry['report_nm']
    match=re.search(r'\((\d{4})\.(\d{2})\)',title)
    if not match:raise ValueError('Unknown GNC reporting period')
    year,month=map(int,match.groups())
    if month not in (3,6,9,12):raise ValueError('Non-calendar GNC fiscal period')
    period=f'{year}-{month:02d}-{calendar.monthrange(year,month)[1]}'
    soup=BeautifulSoup(raw,'html.parser');text=soup.get_text(' ',strip=True)
    found=list(re.finditer(r'수주\s*잔(?:고|액)\s*(?:는|은|가|:|：)?\s*(?:총\s*)?([\d,]+(?:\.\d+)?)\s*(백만원|천원|억원|억\s*원|원)',text))
    record=dict(receipt=receipt,filed=filed(receipt),period=period,title=title,url=url(receipt),viewer_url=viewer_url or url(receipt),basis='사업부 공시 · 연결/별도 미기재',value_krw=None)
    if found:
        # A current-date narrative is an explicit balance, not an order intake.
        amounts={round(float(m[1].replace(',',''))*UNITS[compact(m[2])]) for m in found}
        if len(amounts)!=1:raise ValueError('Ambiguous narrative GNC backlog')
        hit=found[-1];excerpt=text[max(0,hit.start()-220):hit.end()+100]
        record.update(value_krw=amounts.pop(),unit=compact(hit[2]),raw_value=hit[1],excerpt=excerpt,method='reported balance narrative')
        if '별도' in excerpt:record['basis']='별도'
        return record
    matches=[]
    for table in soup.find_all('table'):
        if not re.search(r'수주\s*잔(?:고|액)',table.get_text(' ',strip=True)):continue
        rows=grid(table)
        columns={i for row in rows[:6] for i,cell in enumerate(row) if re.search(r'수주잔(?:고|액)',compact(cell))}
        if not columns:continue
        money=[i for i in columns if any(i<len(row) and '금액' in compact(row[i]) for row in rows[:6])]
        if money:columns=set(money)
        if len(columns)!=1:continue
        column=columns.pop()
        totals=[r for r in rows if any(compact(c) in ('합계','총계','계') for c in r[:column]) and len(r)>column and numeric(r[column]) is not None]
        if len(totals)!=1:continue
        marker=table.find_previous(string=re.compile(r'단\s*위\s*[:：]'))
        unit_text=marker.parent.get_text(' ',strip=True) if marker else ''
        units=[u for u in ('억원','백만원','천원','원') if u in compact(unit_text)]
        unit=units[0] if units else None
        if unit is None:continue
        value=numeric(totals[0][column]);matches.append(dict(value_krw=round(value*UNITS[unit]),unit=unit,raw_value=totals[0][column],source_table=rows,unit_text=unit_text,method='reported table balance total'))
    if len(matches)>1 and len({r['value_krw'] for r in matches})>1:raise ValueError('Ambiguous GNC backlog tables')
    if matches:
        record.update(matches[0]);record['excerpt']='정기보고서 매출 및 수주상황의 수주잔고 금액 합계. '+matches[0]['unit_text']
    else:
        record.update(method='not confirmed',excerpt='수주잔고의 금액·단위·합계를 원문에서 확정하지 못해 공백으로 남깁니다.')
    return record


def parse_contract(raw,entry):
    if entry.get('corp_code')!=CORP or entry.get('stock_code')!=TICKER:raise ValueError('GNC contract issuer mismatch')
    receipt=entry['rcept_no'];soup=BeautifulSoup(raw,'html.parser')
    for cell in soup.find_all(['tu','te']):cell.name='td'
    normalized=str(soup);core=parse_supply_contract(normalized);fields=parse_all_fields(normalized)
    if not core.get('contract_name'):raise ValueError('GNC contract terms unavailable')
    related=set(re.findall(r'(?i)(?:rcpNo|acptNo|rcept_no|acfno)[\s\"\']*[=:][\s\"\']*(20\d{12})',raw))-{receipt}
    for link in soup.select('a[href]'):related.update(re.findall(r'20\d{12}',link['href']))
    related.discard(receipt)
    amount_fields=[v for k,v in fields.items() if '계약금액' in compact(k) and '(원)' in compact(k)]
    value=amount_fields[-1] if amount_fields else core.get('contract_amount','')
    amount=numeric(value)
    reason=core.get('correction_reason','')
    return dict(receipt=receipt,filed=filed(receipt),title=entry['report_nm'],url=url(receipt),description=core['contract_name'],counterparty=core.get('contract_party') or '원문 미기재',
                amount_krw=round(amount) if amount is not None else None,start=date(core.get('contract_start')),end=date(core.get('contract_end')),deal_date=date(core.get('deal_date')),
                is_correction='정정' in entry['report_nm'],cancelled='해지' in entry['report_nm'],correction_reason=reason,related_receipts=sorted(related),fields=fields)


def group_contracts(disclosures,asof):
    rows={r['receipt']:r for r in disclosures if r['filed']<=asof};parents={k:k for k in rows}
    def root(k):
        while parents[k]!=k:parents[k]=parents[parents[k]];k=parents[k]
        return k
    for k,row in rows.items():
        for previous in row['related_receipts']:
            if previous not in rows and previous[8:10]=='00':previous=previous[:8]+'90'+previous[10:]
            if previous in rows:
                a,b=root(k),root(previous)
                if a!=b:parents[max(a,b)]=min(a,b)
    groups=defaultdict(list)
    for k,row in rows.items():groups[root(k)].append(row)
    result=[]
    for key,history in groups.items():
        history.sort(key=lambda r:r['receipt']);latest=history[-1]
        elapsed=latest['end'] and latest['end']<asof
        status='해지 공시' if latest['cancelled'] else '종료일 경과 · 후속 확인' if elapsed else '계약기간 내' if latest['end'] else '종료일 미기재'
        result.append(dict(id=key,latest=latest,history=history,status=status,unlinked_correction=history[0]['is_correction']))
    return sorted(result,key=lambda r:r['latest']['receipt'],reverse=True)
