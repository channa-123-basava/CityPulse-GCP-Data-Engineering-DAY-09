from run import *
import unittest
class TestLanding(unittest.TestCase):
    def test_manifest(self):
        folder=sorted(p for p in Path('reports').iterdir() if p.is_dir())[-1]
        files=list(folder.glob('*.json'))
        self.assertEqual(len(files),7)
        for file in files:
            m=json.loads(file.read_text())
            p=Path(m['path'])
            self.assertEqual(sha(p),m['sha256'])
            self.assertEqual(sha(Path('incoming')/p.name),sha(p))
            with gzip.open(str(p).replace('raw','curated')+'.gz','rt') as f:
                self.assertEqual(sum(1 for _ in f)-(p.suffix=='.csv'),m['accepted'])
            q=Path(str(p.parent).replace('raw','quarantine'))/'rejects.jsonl'
            self.assertEqual(Counter(json.loads(x)['reason'] for x in q.read_text().splitlines()),m['reasons'])
            self.assertEqual(m['received'],m['accepted']+m['rejected'])
    def test_stream_fixture(self):
        m=json.loads(sorted(Path('reports').glob('*/stream_events.json'))[-1].read_text())
        self.assertEqual([m[k] for k in ('received','rejected','replays','delay_gt_10min')],[192502,3,2,51])
    def test_contracts(self):
        with open('incoming/gps_events.json') as f:
            data=[json.loads(next(f)) for i in range(4)]
        self.assertEqual([reason(d,True) for d in data],['RANGE_latitude','RANGE_longitude','RANGE_speed_kmph',None])
        for field in ['event_id','event_time','schema_version','latitude']:
            self.assertTrue(reason(dict(data[-1],**{field:'!'}),True))
        self.assertTrue(reason({'event_type':'OTHER'}))
    def test_analytics_query_allowed(self): authorize('analytics','approved_mart.query')
    def test_analytics_raw_write_denied(self):
        with self.assertRaises(PermissionError): authorize('analytics','raw.create')
    def test_processing_cannot_replace_raw(self):
        with self.assertRaises(PermissionError): authorize('processing','raw.replace')
    def test_ingestion_cannot_publish(self):
        with self.assertRaises(PermissionError): authorize('ingestion','mart.publish')
    def test_payment_fixtures(self):
        with open('incoming/payments.csv') as f: rows=list(csv.DictReader(f))
        ids=Counter(r['trip_id'] for r in rows)
        self.assertEqual((ids['T0'],ids['T2'],ids['T99999']),(2,0,1))
        self.assertEqual([r['amount'] for r in rows if r['trip_id'] in ('T3','T4')],['53','118'])
