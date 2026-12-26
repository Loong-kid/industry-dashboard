# -*- coding: utf-8 -*-
"""끝난 3상 + 승인 + 매출을 약별 한 줄(past.json)과 펼침 자료(past/*.json)로 만든다."""
import csv
import io
import json
import re
import zlib
from collections import Counter, defaultdict
from pathlib import Path

import bio_past
import bio_sales
from bio_names import drugs_of
from bio_past import norm

ROOT = Path(__file__).resolve().parent.parent
MANUAL = ROOT / 'manual' / 'bio'
ECB = 'https://data-api.ecb.europa.eu/service/data/EXR/A.USD+JPY+DKK+GBP+CHF.EUR.SP00.A?format=csvdata&startPeriod=2008'
SHARDS = 32
YEAR = '20{}'


def rates(get):
    """{통화: {연도: 1단위당 달러}} — 유럽중앙은행 연평균 환율."""
    eur = defaultdict(dict)
    for r in csv.DictReader(io.StringIO(get(ECB).decode('utf-8'))):
        eur[r['CURRENCY']][int(r['TIME_PERIOD'])] = float(r['OBS_VALUE'])
    out = {'USD': defaultdict(lambda: 1.0), 'EUR': dict(eur['USD'])}
    for cur in ('JPY', 'DKK', 'GBP', 'CHF'):
        out[cur] = {y: eur['USD'][y] / v for y, v in eur[cur].items() if y in eur['USD']}
    return out


def sales_by_entity(entities, records, manual, fx, log=print):
    """{약: {회사: {'cur', 'y': {연도: 달러}, 'us': {연도: 달러}, 'b': {상표: {연도: 달러}}, 'ytd'}}}"""
    out = defaultdict(dict)
    lost = Counter()

    def put(keys, company, cur, years, us, ytd, src, label):
        entity, mixed = entities.of_member(keys)
        if not entity:
            lost[f'{company}:{"|".join(keys)}'] = max(years.values(), default=0)
            return
        c = out[entity].setdefault(company, {'cur': cur, 'y': Counter(), 'us': Counter(), 'b': {}, 'src': src, 'named': set()})
        if src == 'manual' or all(k in entities.brand for k in keys):
            c['named'].add(label)
        # 한 회사가 같은 약을 상표와 성분명으로 두 번 적는 해가 있다
        years = {y: v for y, v in years.items() if v < 5e7 or not any(abs(old.get(y, 0) - v * (fx[cur].get(y) or 0 if cur != 'USD' else 1)) < 1e4 for b, old in c['b'].items() if b != label)}
        for y, v in years.items():
            rate = fx[cur][y] if cur == 'USD' else fx[cur].get(y)
            if rate:
                c['y'][y] += v * rate
                c['b'].setdefault(label, {})[y] = v * rate
                if us.get(y):
                    c['us'][y] += us[y] * rate
        if mixed:
            c['mix'] = 1
        if ytd:
            have = c.get('ytd')
            c['ytd'] = [a + b if a is not None and b is not None else None for a, b in zip(have[:2], ytd[:2])] + ytd[2:] if have else ytd

    for rec in records.values():
        cur = rec.get('cur', 'USD')
        span = rec.get('ytd', {})
        for key, years in rec['b'].items():
            keys = key.split('|')
            now = span.get('v', {}).get(key)
            label = ' · '.join(dict.fromkeys(entities.brand[k][2] if k in entities.brand else k.title() for k in keys))
            put(keys, rec['n'], cur, {int(y): v[0] for y, v in years.items()}, {int(y): v[1] for y, v in years.items() if v[1]},
                [now[0], now[1], span['end']] if now and cur == 'USD' else None, 'SEC', label)
    for co in manual['companies']:
        for brand, years in co['brands'].items():
            names = [p.strip() for p in re.split(r'[/,]', brand)]
            keys = [norm(n) for n in names if norm(n) in entities.brand] or [norm(n) for n in names]
            put(keys, co['name'], co['cur'], {int(y): v * co['unit'] for y, v in years.items()}, {}, None, 'manual', brand)
    if lost:
        log('  매출은 있는데 승인 목록에 없는 이름:', [(k, round(v / 1e6)) for k, v in lost.most_common(25)])
    return out


def headline(companies):
    """대표 매출: 해마다 가장 크게 보고한 회사의 값. 같은 약을 나눠 파는 회사끼리는 겹칠 수 있어 더하지 않는다.
    보고 회사가 바뀌면서 값이 두 배 넘게 뛰거나 꺾이면(인수 첫해 일부, 한 지역만 보고) 이어 보지 않는다.
    반환: ({연도: 달러}, 마지막 보고 회사, 잘라 낸 연도)"""
    series, who = {}, {}
    for y in sorted({y for c in companies.values() for y, v in c['y'].items() if v >= 1e4}):
        name = max((n for n in companies if companies[n]['y'].get(y)), key=lambda n: companies[n]['y'][y])
        series[y], who[y] = companies[name]['y'][y], name
    cut = []
    for y in list(series):  # 인수한 해: 새 주인의 몇 달 치만 있는 값
        if y - 1 in series and y + 1 in series and who[y] != who[y - 1] and who[y] == who[y + 1] and series[y] < .5 * series[y - 1] and series[y] < .55 * series[y + 1]:
            cut.append(y)
            del series[y]
    if not series:
        return {}, None, cut
    years = sorted(series)
    top = years.index(max(years, key=series.get))
    lo = hi = top
    fits = lambda a, b: who[a] == who[b] or max(series[a], series[b]) <= 2.2 * min(series[a], series[b])
    while lo > 0 and fits(years[lo - 1], years[lo]):
        lo -= 1
    while hi < len(years) - 1 and fits(years[hi], years[hi + 1]):
        hi += 1
    cut += years[:lo] + years[hi + 1:]
    kept = years[lo:hi + 1]
    return {y: series[y] for y in kept}, who[kept[-1]], sorted(cut)


def million(v):
    return round(v / 1e6, 1) if v < 1e8 else round(v / 1e6)


def build(out_dir, ended, live_rows, aliases, table, helpers, get, verdicts, today, cache=None, log=print):
    """ended: 끝난 기업 3상 원자료. live_rows: 진행 중 3상 줄. helpers: fetch_bio 의 도우미 함수 묶음."""
    (cder, generic), cber, ema = bio_past.fda_products(get), bio_past.purple_products(get), bio_past.ema_products(get)
    if len(cder) < 4000 or len(cber) < 150 or len(ema) < 800 or len(generic) < 500:
        raise RuntimeError(f'승인 목록이 너무 적다: {len(cder)} {len(cber)} {len(ema)} {len(generic)}')
    names = json.loads((MANUAL / 'past_names.json').read_text(encoding='utf-8'))
    entities = bio_past.Entities(cder + cber + ema, aliases, generic, names)
    ids = {c['ko']: c['id'] for c in json.loads((MANUAL / 'companies.json').read_text(encoding='utf-8'))['companies']}
    records, misses, failed = bio_sales.update(entities, cache and Path(cache) / 'sec')
    if failed:
        log('  공시를 못 읽은 회사:', failed[:8])
    fx = rates(get)
    manual = json.loads((MANUAL / 'sales_manual.json').read_text(encoding='utf-8'))
    sales = sales_by_entity(entities, records, manual, fx, log)
    medicare = bio_past.medicare(get, bio_past.medicare_urls(get))
    med_by = defaultdict(Counter)
    for b, years in medicare.items():
        hit = entities.brand.get(b)
        if hit:
            for y, v in years.items():
                med_by[hit[0]][y] += v

    trials = defaultdict(dict)
    for s in ended:
        p = s['protocolSection']
        found = drugs_of(p.get('armsInterventionsModule', {}), aliases)
        for name in entities.of_trial(found[0]):
            trials[name][p['identificationModule']['nctId']] = (s, found)
    live = Counter()
    for r in live_rows:
        for name in entities.of_trial(r.get('d', [])):
            live[name] += 1

    rows, detail, unchecked = [], defaultdict(list), Counter()
    for name in sorted(set(trials) | set(sales)):
        e = entities.items.get(name)
        if e and not e['novel'] and name not in sales:
            continue
        fda = bio_past.approval(e, 'FDA') if e else None
        ema = bio_past.approval(e, 'EMA') if e else None
        mine = trials.get(name, {})
        counts, packed = Counter(), []
        for nct, (s, found) in mine.items():
            v = verdicts.get(nct, {})
            r = helpers.early_row(s, found)
            counts[v.get('v', '')] += 1
            counts['T'] += r['s'] in 'TSW'
            r.pop('sp', None)
            arms = helpers.arms_of(p := s['protocolSection'])
            if arms:
                r['arms'] = arms
            elif re.search(r'placebo|sham', p['identificationModule'].get('officialTitle', '') + p['identificationModule'].get('briefTitle', ''), re.I):
                r['arms'] = 'P'
            if found[2]:
                r['bb'] = found[2][:3]
            packed.append(dict(r, **v))
        kind = bio_past.outcome_of(fda, ema, counts)
        if name in names['wrong'] and not e:
            kind = 'missed'
        first = min([a[0] for a in (fda, ema) if a], default='')
        if e and first < '1995' and name not in sales:
            continue
        if not e and (kind == 'unknown' or name not in entities.new):
            if kind != 'unknown':
                unchecked[name] = len(mine)
            continue
        packed.sort(key=lambda r: (bool(r.get('v')), r.get('n') or 0), reverse=True)
        sponsors = Counter(helpers.company_of(s['protocolSection']['sponsorCollaboratorsModule']['leadSponsor']['name'], table) for s, _ in mine.values())
        areas = Counter(helpers.area_of(s) for s, _ in mine.values())
        conditions = Counter(c for s, _ in mine.values() for c in s['protocolSection'].get('conditionsModule', {}).get('conditions', [])[:2])
        starts = sorted(d for s, _ in mine.values() if (d := helpers.day(s['protocolSection']['statusModule'].get('startDateStruct'))))
        ends = sorted(d for s, _ in mine.values() if (d := helpers.day(s['protocolSection']['statusModule'].get('primaryCompletionDateStruct'))))
        (cid, cname) = sponsors.most_common(1)[0][0] if sponsors else ('', '')
        cname = next((ko for rx, ko in names['sponsor_ko'].items() if re.search(rx, cname, re.I)), cname)
        shard = f'{zlib.crc32(name.encode()) % SHARDS:02d}'
        row = {'k': name, 'b': (fda or ema or ['', ''])[1], 'o': kind, 'fda': fda, 'ema': ema, 'c': cid, 'cn': cname, 'a': areas.most_common(1)[0][0] if areas else '',
               'cd': [c for c, _ in conditions.most_common(3)], 'n': {k or '-': v for k, v in counts.items() if v}, 'nt': len(mine), 'st': starts[0] if starts else '',
               'pe': ends[-1] if ends else '', 'live': live.get(name, 0), 'sh': shard}
        if not e:
            row['ew'], row['bad'] = names['elsewhere'].get(name), names['wrong'].get(name)
        info = {'k': name, 'trials': packed[:16]}
        companies = sales.get(name, {})
        if companies:
            series, lead, cut = headline(companies)
            if series:
                top = max(series, key=series.get)
                row['s'] = {'y': {str(y): million(v) for y, v in series.items()}, 'co': lead, 'pk': [top, million(series[top])], 'ls': [max(series), million(series[max(series)])]}
                if cut:
                    row['s']['cut'] = cut
                # 화면 이름은 지금 가장 많이 팔리는 상표. 성분명으로만 적힌 항목은 승인 상표를 그대로 쓴다.
                now, sold = max(series), companies[lead]['b']
                best = sorted((b for b in companies[lead]['named'] if sold.get(b)), key=lambda b: (-sold[b].get(now, 0), -max(sold[b].values())))
                if best:
                    row['b'] = best[0] if any(ch.isupper() for ch in best[0][1:]) or ' ' in best[0] else best[0].title()
                    with_it = [b for b in best[1:4] if sold[b].get(now, 0) >= .05 * series[now]]
                    if with_it:
                        row['s']['with'] = with_it
                ytd = companies[lead].get('ytd')
                if ytd and ytd[0]:
                    row['s']['ytd'] = [million(ytd[0]), million(ytd[1]) if ytd[1] else None, ytd[2]]
                row['c'], row['cn'] = ids.get(lead, ''), lead
                info['sales'] = [{'n': n, 'cur': c['cur'], 'src': c['src'], 'y': {str(y): million(v) for y, v in sorted(c['y'].items())}, 'us': {str(y): million(v) for y, v in sorted(c['us'].items())},
                                  'b': {b: {str(y): million(v) for y, v in sorted(ys.items())} for b, ys in sorted(c['b'].items(), key=lambda kv: -max(kv[1].values(), default=0))[:8]}, 'mix': c.get('mix', 0)}
                                 for n, c in sorted(companies.items(), key=lambda kv: -max(kv[1]['y'].values(), default=0))[:5] if c['y']]
        if name in names['sales_note'] and 's' in row:
            row['note'] = names['sales_note'][name]
        if med_by.get(name):
            row['m'] = {str(y): million(v) for y, v in sorted(med_by[name].items()) if v >= 1e5}
        if e:
            own = {norm(a[1]) for a in (fda, ema) if a} | {norm(b) for b in [row['b'], *row.get('s', {}).get('with', [])]}
            info['prod'] = sorted({(p['date'], p['brand'], p['src'], int(p['on'])) for p in e['products'] if p['novel'] or norm(p['brand']) in own})[:14]
            shown = {norm(p[1]) for p in info['prod']}
            info['also'] = sorted({p['brand'] for p in e['products'] if norm(p['brand']) not in shown | {norm(name)}}, key=str.lower)[:20]
            row['gen'] = int(e['generic'])
        rows.append({k: v for k, v in row.items() if v not in ('', None, [], {}, 0)})
        detail[shard].append(info)
    rows.sort(key=lambda r: r['k'])
    if len(rows) < 800 or sum('s' in r for r in rows) < 200:
        raise RuntimeError(f'지난 3상 약이 {len(rows)}개뿐 — 응답 이상으로 보고 기존 자료를 보존')
    folder = out_dir / 'past'
    folder.mkdir(exist_ok=True)
    years = sorted({int(y) for r in rows if 's' in r for y in r['s']['y']})
    ended_n = len({s['protocolSection']['identificationModule']['nctId'] for s in ended})
    head = {'fetched': today, 'counts': {'trials': ended_n, 'judged': sum(1 for v in verdicts.values() if v.get('v')), 'drugs': len(rows), 'sales': sum('s' in r for r in rows), 'unchecked': len(unchecked),
                                         **Counter(r['o'] for r in rows)}, 'years': [years[0], years[-1]],
            'sources': [{'n': c['name'], 's': c['source'], 'u': c['url']} for c in manual['companies']], 'failed': [f.split(':')[0] for f in failed]}
    helpers.dump_lines(out_dir / 'past.json', head, 'drugs', rows)
    for shard, recs in detail.items():
        helpers.dump_lines(folder / f'{shard}.json', {'id': shard}, 'drugs', recs)
    log('  확인 안 한 이름(화면에는 안 나옴):', unchecked.most_common(300))
    log('  지난 3상:', head['counts'])
    return head['counts'], misses
