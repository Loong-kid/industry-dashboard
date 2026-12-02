"""Validate and publish manually reviewed Newzoo annual observations."""
import datetime as dt
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANUAL = ROOT / 'manual/games/market-annual.json'
OUT = ROOT / 'data/games/market-annual.json'


def validate(doc):
    verified = dt.date.fromisoformat(doc['verified_at'])
    if doc['unit'] != 'USD billion' or doc['id'] != 'market-annual':
        raise ValueError('Market identity/unit mismatch')
    for source in doc['sources'].values():
        if not source['url'].startswith('https://') or not source['edition']:
            raise ValueError('Missing source evidence')
        for field in ('published', 'updated'):
            if field not in source:
                continue
            text = source[field]
            date = dt.date.fromisoformat(text + '-01' if len(text) == 7 else text)
            if date > verified:
                raise ValueError('Unverified future source')
    for name in ('rows', 'archive'):
        rows = doc[name]
        if not rows or [r['year'] for r in rows] != sorted({r['year'] for r in rows}):
            raise ValueError('Unordered/duplicate annual observations')
        for row in rows:
            source = doc['sources'][row['source_id']]
            if row['status'] not in ('estimate', 'forecast') or not source.get('published'):
                raise ValueError('Unknown observation status/date')
            if row['status'] == 'estimate' and row['year'] >= int(source['published'][:4]):
                raise ValueError('Incomplete year labeled historical estimate')
            for field in ('total', 'mobile', 'pc', 'console'):
                if field in row and (isinstance(row[field], bool) or not isinstance(row[field], (int, float))
                                     or not math.isfinite(row[field]) or row[field] <= 0):
                    raise ValueError('Invalid market amount')
            if all(field in row for field in ('mobile', 'pc', 'console')):
                if abs(sum(row[field] for field in ('mobile', 'pc', 'console')) - row['total']) > .21:
                    raise ValueError('Platform totals do not reconcile within rounding')
    return doc


def publish():
    doc = validate(json.loads(MANUAL.read_text(encoding='utf8')))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUT.with_suffix('.tmp')
    temporary.write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':'), allow_nan=False) + '\n', encoding='utf8')
    temporary.replace(OUT)
    print('Published reviewed annual market data:', len(doc['rows']), 'annual rows; verified', doc['verified_at'])


if __name__ == '__main__':
    publish()
