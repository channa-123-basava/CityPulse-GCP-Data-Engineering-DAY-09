import csv
import json
import tempfile
import unittest
from pathlib import Path
from pipeline import Warehouse


def event(key, kind='TRIP', minute=2, sent=None, trip='T1', **fields):
    def stamp(m):
        return f'2026-12-01T10:{m:02d}:00Z'
    return json.dumps(dict(event_id=key, event_type=kind, event_time=stamp(minute),
                           publish_time=stamp(sent if sent is not None else minute),
                           schema_version=1, payload=dict(trip_id=trip, **fields)))


def batch(trip='T1'):
    return [event(trip+'a', minute=0, trip=trip, status='BOOKED'),
            event(trip+'b', minute=1, trip=trip, status='STARTED'),
            event(trip+'c', trip=trip, status='COMPLETED'),
            event(trip+'d', 'PAYMENT', trip=trip, payment_id='P'+trip, cents=12500)]


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/'test.db'
        self.w = Warehouse(self.path)
        self.addCleanup(lambda: self.w.db.close())
        with open(Path(__file__).with_name('fares.csv')) as f:
            self.w.db.executemany('INSERT INTO fares VALUES(?,?)',
                                  ((r['trip_id'], int(r['cents'])) for r in csv.DictReader(f)))
        self.w.db.commit()
        self.send(batch())
        self.assertEqual(self.w.publish(), 'published')
        self.check('SELECT * FROM trusted', [(1, 1, 12500)])

    def send(self, messages):
        return [self.w.ingest(x) for x in messages]

    def check(self, query, expected):
        actual = self.w.sql(query).fetchall()
        self.assertEqual(actual, expected)
        print(self._testMethodName, query, '=>', actual, flush=True)

    def test_three_deliveries(self):
        self.assertEqual(self.send(batch()*2), ['duplicate']*8)
        self.assertEqual(self.w.publish(), 'published')
        self.check('SELECT outcome,count(*) FROM raw GROUP BY outcome ORDER BY 1',
                   [('accepted', 4), ('duplicate', 8)])
        self.check('SELECT * FROM trusted', [(1, 1, 12500)])

    def test_stale(self):
        self.assertEqual(self.w.ingest(event('z', minute=1, sent=8, status='STARTED')), 'accepted')
        self.check('SELECT status FROM latest WHERE rn=1', [('COMPLETED',)])

    def test_late(self):
        for key, sent, result in [('g1',12,'accepted'), ('g2',13,'late')]:
            self.assertEqual(self.w.ingest(event(key,'GPS',sent=sent,latitude=12,longitude=77)),result)
        self.w.windows()
        query = "SELECT datetime(start,'unixepoch'),points FROM gps_window"
        self.check(query, [('2026-12-01 10:00:00',1)])
        for _ in range(2):
            self.w.windows(backfill=True)
            self.check(query, [('2026-12-01 10:00:00',2)])

    def test_poison(self):
        self.send(['{',event('bad','GPS',latitude=99,longitude=77),
                   event('ok','GPS',latitude=12,longitude=77)])
        self.check('SELECT outcome FROM raw WHERE rowid>4 ORDER BY rowid',
                   [('reject: malformed JSON',),('reject: invalid coordinates',),('accepted',)])
        self.check("SELECT id FROM refined WHERE kind='GPS'", [('ok',)])

    def test_restart(self):
        self.send(batch('T2'))
        with self.assertRaisesRegex(RuntimeError,'after refined'):
            self.w.publish(crash=True)
        self.w.db.close()
        self.w = Warehouse(self.path)
        self.check('SELECT count(*) FROM refined', [(8,)])
        self.check('SELECT * FROM trusted', [(1,1,12500)])
        self.assertEqual(self.send(batch('T2')), ['duplicate']*4)
        self.assertEqual(self.w.publish(), 'published')
        self.check('SELECT * FROM trusted', [(2,2,25000)])

    def blocked(self, reason, trip, payment):
        self.send(batch('T2'))
        self.w.ingest(event('extra','PAYMENT',trip=trip,payment_id=payment,cents=100))
        result = self.w.publish()
        self.assertEqual(result, reason)
        print('Blocked by', result, flush=True)
        self.check('SELECT * FROM trusted', [(1,1,12500)])

    def test_orphan(self):
        self.blocked('orphan payment','unknown','P3')

    def test_duplicate_business_key(self):
        self.blocked('duplicate payment','T1','PT1')

    def test_overpayment(self):
        self.blocked('fare mismatch','T1','P3')


if __name__ == '__main__':
    unittest.main(verbosity=2)
