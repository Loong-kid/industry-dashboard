"""Publish sourced shipping NAV marks; never substitute accounting book equity."""
import datetime as dt
import math

from fetch_semicon_valuation import ROOT, load, save

MARKS = ROOT / 'manual/shipping-companies/nav.json'
OUT = ROOT / 'data/shipping/valuation'
MAX_AGE_DAYS = 180
METHOD = (
    'P/NAV = 분할 반영 종가 ÷ 확인된 주당 NAV. NAV는 선박 시가·용선 계약 등과 '
    '부채를 반영한 평가 추정치이며 장부 BPS와 다릅니다. 공표 다음 달력일부터 '
    '새 평가액을 적용하고 평가일로부터 최대 180일간 유지하는 참고 계산입니다. '
    '관측 사이 선가·현금·부채·배당·발행주식 수 변화를 일별로 추정하지 않습니다. '
    '180일 경과·자료 미확보·0 이하 NAV는 배수와 밴드를 그리지 않습니다. '
    '고정 밴드 0.5·0.75·1·1.25·1.5배는 비교용으로 저평가 판정 기준이 아닙니다. '
    '주가와 재무 실적은 자동 갱신하며 NAV 원문은 검토 후 별도로 추가합니다.'
)


def validate_marks(rows, company, asof):
    result = []
    for mark in rows:
        date = dt.date.fromisoformat(mark['date'])
        published = dt.date.fromisoformat(mark['published'])
        value = mark['value']
        if (date > published or published.isoformat() > asof
                or isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
                or mark['currency'] != company['currency']
                or mark['scope'] != 'common_equity_market_nav'
                or not mark['basis'] or not mark['source'] or not mark['source_url'].startswith('https://')):
            raise ValueError('Invalid shipping NAV mark: ' + company['id'])
        result.append(dict(mark, available=(published + dt.timedelta(days=1)).isoformat()))
    result.sort(key=lambda row: row['available'])
    if len({row['available'] for row in result}) != len(result):
        raise ValueError('Duplicate NAV availability date: ' + company['id'])
    return result


def at_date(marks, date, splits=()):
    eligible = [row for row in marks if row['available'] <= date]
    if not eligible:
        return None, 'NAV 자료 미확보'
    mark = eligible[-1]
    if (dt.date.fromisoformat(date) - dt.date.fromisoformat(mark['date'])).days > MAX_AGE_DAYS:
        return None, 'NAV 평가일 180일 경과'
    value = mark['value']
    for split_date, factor in splits:
        if mark['date'] < split_date:
            if not math.isfinite(factor) or factor <= 0:
                raise ValueError('Invalid stock split')
            value /= factor
    if value <= 0:
        return None, 'NAV 0 이하'
    return dict(mark, adjusted_value=value), ''


def publish(asof=None):
    asof = asof or dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date().isoformat()
    registry = load(ROOT / 'manual/shipping-companies/companies.json', [])
    manifest = load(MARKS, {})
    if set(manifest) != {company['id'] for company in registry}:
        raise ValueError('NAV registry coverage mismatch')
    index = load(OUT / 'shipping_valuation_index.json', {})
    summaries = {row['id']: row for row in index['companies']}
    staged = []
    for spec in registry:
        doc = load(OUT / (spec['id'] + '.json'), {})
        if doc.get('symbol') != spec['symbol'] or doc.get('currency') != spec['currency']:
            raise ValueError('NAV/price issuer mismatch')
        rows = validate_marks(manifest[spec['id']]['observations'], spec, asof)
        doc['nav'] = dict(observations=rows, max_age_days=MAX_AGE_DAYS,
                          coverage_note=manifest[spec['id']]['note'], reviewed=manifest[spec['id']]['reviewed'])
        doc['methodology'] = METHOD
        price_date, price = doc['prices'][-1]
        mark, reason = at_date(rows, price_date, doc.get('splits', []))
        doc['nav_latest'] = dict(pnav=round(price / mark['adjusted_value'], 6) if mark else None,
                                 navps=mark['adjusted_value'] if mark else None, reason=reason,
                                 date=mark['date'] if mark else None,
                                 last_mark=rows[-1]['date'] if rows else None,
                                 source=mark['source'] if mark else None)
        summaries[spec['id']].update(nav_latest=doc['nav_latest'], nav=doc['nav'])
        staged.append((OUT / (spec['id'] + '.json'), doc))
    index.update(valuation_mode='shipping_nav', nav_methodology=METHOD)
    for path, doc in staged:
        save(path, doc)
    save(OUT / 'shipping_valuation_index.json', index)


if __name__ == '__main__':
    publish()
