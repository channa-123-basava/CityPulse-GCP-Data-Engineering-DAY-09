"""Verify team reports from a checkout of main. No warehouse writes."""
import csv
import json
import sys
from pathlib import Path

root = Path(sys.argv[1] if len(sys.argv) > 1 else '../..')


def read(name):
    with (root / name).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def check(label, observed, expected):
    if observed != expected:
        raise SystemExit(f'FAIL {label}: {observed} != {expected}')
    print(f'PASS {label} = {observed}')


score = {r['metric']: r['value'] for r in read(
    'member4_analytics_quality/outputs/monitoring/operational_scorecard.csv')}
batch = score['member1_latest_batch_id']
landing = json.loads((root / 'Member_1_Storage_Security' / 'reports' / batch / 'trips.json').read_text())
check('landing status', landing['state'], 'VALIDATED')
check('trips accounted for', landing['accepted'] + landing['rejected'], landing['received'])

runs = read('Member_2_Streaming/reports/reference_run/replay_report.csv')
check('deliveries', len(runs), 3)
for i, row in enumerate(runs):
    check(row['batch_id'], sum(int(row[k]) for k in ('accepted','duplicate','rejected')),
          int(row['total']))
    if i:
        for field in ('accepted_total','payment_cents','trip_events','payment_events'):
            check(f'replay {i} {field}', row[field], runs[0][field])
        check('new accepted events', row['accepted'], '0')
check('Member 2 to 4 unique events', runs[-1]['accepted_total'], score['member2_stream_accepted_unique'])
check('late events', runs[-1]['late_backfill_events'], score['late_arriving_stream_events_gt_10m'])

raw = {r['metric']: int(r['value']) for r in read('results/raw_validation/raw_data_quality_report.csv')}
ref = {r['table_name']: int(r['total_records']) for r in read('results/refined_validation/refined_table_counts.csv')}
check('GPS accounting', ref['gps_events'] + ref['gps_events_duplicate'] + ref['gps_events_rejected'],
      raw['raw_gps_events'])
check('payment accounting', ref['payments'] + ref['payments_orphaned'], raw['raw_payments'])
check('lifecycle coverage', ref['trip_lifecycle'], raw['raw_trips'])
tests = read('results/failure_tests/failure_test_results.csv')
check('Member 3 drills', sum(t['status']=='PASS' for t in tests), len(tests))
check('reported drills', score['member3_failure_tests_recorded'], f'{len(tests)}/{len(tests)}')
passed, total = map(int, score['analytics_queries_passed'].split('/'))
check('analytics coverage', passed == total and passed >= 8, True)
for key in ('duplicate_payments','orphan_payments'):
    check(key, int(score[key]), 1)
check('trusted revenue gate', score['trusted_mart_publication_status'], 'BLOCKED')
