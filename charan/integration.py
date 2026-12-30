"""Check the team's Data CSV exports or run a synthetic scale check."""
import csv
import json
import sys
from decimal import Decimal
from pathlib import Path


def rows(folder, name):
    with (folder / (name+'.csv')).open(encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            yield {k.strip().lower(): (v or '').strip() for k,v in row.items()}


def validate(trips, gps, payments, lifecycle):
    report = {}
    errors = {}
    known = set()
    total = Decimal(0)
    for name, source, key in [('trips', trips, 'trip_id'), ('gps_events', gps, 'event_id'),
                              ('payments', payments, 'payment_id'), ('trip_events', lifecycle, 'event_id')]:
        seen = set()
        count = 0
        for count, row in enumerate(source, 1):
            def issue(reason):
                label = name + '.' + reason
                errors[label] = errors.get(label,0)+1
            if not row[key] or row[key] in seen:
                issue('missing_or_duplicate_key')
            seen.add(row[key])
            if name != 'trips' and row['trip_id'] not in known:
                issue('orphan')
            if name == 'payments':
                amount = Decimal(row['amount'])
                if not amount.is_finite() or amount < 0:
                    issue('invalid_amount')
                else:
                    total += amount
            if name == 'gps_events' and not (-90 <= float(row['latitude']) <= 90
                                             and -180 <= float(row['longitude']) <= 180):
                issue('coordinates')
        if name == 'trips':
            known = seen
        if not count:
            issue('empty')
        report[name] = count
    return dict(rows=report, source_payment_amount=str(total), violations=errors)


def synthetic(n):
    return validate((dict(trip_id=str(i)) for i in range(n)),
                    (dict(event_id=str(i),trip_id=str(i//2),latitude=12,longitude=77)
                     for i in range(2*n)),
                    (dict(payment_id=str(i),trip_id=str(i),amount='125.00') for i in range(n)),
                    (dict(event_id=str(i),trip_id=str(i//3)) for i in range(3*n)))


if __name__ == '__main__':
    if sys.argv[1:] == ['--synthetic']:
        result = synthetic(25000)
        result['source'] = 'synthetic key and volume check'
    else:
        folder = Path(sys.argv[1] if len(sys.argv)>1 else '../../Data')
        result = validate(*(rows(folder, name) for name in
                            ('trips','gps_events','payments','trip_events')))
        result['source'] = str(folder)
    print(json.dumps(result,indent=2))
    sys.exit(bool(result['violations']))
