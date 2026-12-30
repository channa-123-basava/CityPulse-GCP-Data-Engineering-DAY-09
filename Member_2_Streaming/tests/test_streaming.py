import sys, unittest, tempfile, json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from streaming import Broker,decode,epoch,canonical,sha,WINDOW,load_contracts

def e(event_id="G1",event_time="2026-12-21T00:00:00Z",publish_time="2026-12-21T00:00:00Z",**updates):
    x={"event_id":event_id,"event_type":"GPS","event_time":event_time,"publish_time":publish_time,"schema_version":"1.0","payload":{"trip_id":"T1","vehicle_id":"V1","device_id":"D1","latitude":12.9,"longitude":77.5,"speed_kmph":12,"heading":30}}
    x["payload"].update(updates)
    return x
def payment(event_id="EP1",amount=100):
    return {"event_id":event_id,"event_type":"PAYMENT","event_time":"2026-12-21T00:00:00Z","publish_time":"2026-12-21T00:00:00Z","schema_version":"1.0","payload":{"trip_id":"T1","payment_id":"P1","payment_time":"2026-12-21T00:00:00Z","amount":amount,"payment_status":"SUCCESS","payment_method":"CARD","transaction_reference":"REF1"}}
class StreamingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        # Use the actual team contract at test time; path relative to project root.
        self.contracts=load_contracts(Path(__file__).resolve().parents[2]/"Member_1_Storage_Security"/"contracts")
        self.b=Broker(self.root/"state",self.contracts,{"T1":"Central"},sha(canonical(self.contracts).encode()))
    def tearDown(self):
        self.b.close();self.tmp.cleanup()
    def file(self,name,events):
        p=self.root/name;p.write_text("".join((canonical(x) if isinstance(x,dict) else x)+"\n" for x in events),encoding="utf-8");return p
    def test_schemas_and_poison(self):
        for x in (e(latitude=91),e(speed_kmph=-1),e(longitude=-181),e(heading=360),"{broken"):
            _,issues=decode(canonical(x) if isinstance(x,dict) else x,self.contracts)
            self.assertTrue(issues)
        self.assertTrue(decode(canonical(e()),self.contracts)[1]==[])
    def test_three_deliveries(self):
        p=self.file("batch",[e(),e(),e("G2")])
        first=self.b.process_file(p,"a");second=self.b.process_file(p,"b");third=self.b.process_file(p,"c")
        self.assertEqual((first["accepted"],first["duplicate"],second["accepted"],third["accepted"]),(2,1,0,0))
        self.assertEqual(self.b.totals()["gps_events"],2)
    def test_conflicting_id(self):
        p=self.file("batch",[e(),e(latitude=10)])
        r=self.b.process_file(p,"a");self.assertEqual((r["accepted"],r["rejected"]),(1,1))
    def test_payment_reference(self):
        p=self.file("batch",[payment(),payment("EP2"),payment("EP3",101)])
        r=self.b.process_file(p,"a");self.assertEqual((r["accepted"],r["duplicate"],r["rejected"]),(1,1,1))
        self.assertEqual(self.b.totals()["payment_cents"],10000)
    def test_late_window(self):
        p=self.file("batch",[e("G1","2026-12-21T00:30:00Z","2026-12-21T00:30:00Z"),e("G2","2026-12-21T00:01:00Z","2026-12-21T00:31:00Z")])
        self.b.process_file(p,"a");t=self.b.totals()
        self.assertEqual((t["window_online"],t["window_backfilled"],t["late_backfill_events"]),(1,2,1))
    def test_retry_and_exhaustion(self):
        p=self.file("batch",[e("G1"),e("G2")]);r=self.b.process_file(p,"a",inject_retry="G1",inject_exhausted="G2")
        self.assertEqual((r["accepted"],r["rejected"],r["retry_attempts"]),(1,1,4))
        r=self.b.process_file(self.file("recover",[e("G2")]),"b")
        self.assertEqual(r["accepted"],1);self.assertEqual(self.b.totals()["gps_events"],2)
    def test_restart_and_immutable_batch(self):
        p=self.file("batch",[e()]);self.b.process_file(p,"a");self.b.close()
        self.b=Broker(self.root/"state",self.contracts,{"T1":"Central"},sha(canonical(self.contracts).encode()))
        self.assertEqual(self.b.process_file(p,"a")["accepted"],1)
        self.assertEqual(self.b.process_file(p,"b")["accepted"],0)
        with self.assertRaises(ValueError):self.b.process_file(self.file("other",[e("G2")]),"a")
    def test_orphan_payment_retained_for_reconciliation(self):
        x=payment();x["payload"]["trip_id"]="UNKNOWN"
        self.b.process_file(self.file("batch",[x]),"a")
        self.assertEqual(self.b.totals()["orphan_payments"],1)
if __name__=="__main__":unittest.main(verbosity=2)
