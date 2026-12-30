"""Isolated reproducible failure/recovery scenario using copies of team events."""
import argparse,json,csv
from pathlib import Path
from streaming import Broker,load_contracts,trip_zones,hash_file,sha,canonical
from run_member2 import write_json
def immutable_write(path,content):
    if path.exists() and path.read_text(encoding="utf-8")!=content: raise ValueError("Existing drill fixture differs")
    if not path.exists():path.write_text(content,encoding="utf-8")
def main():
    p=argparse.ArgumentParser();p.add_argument("--member1-root",default="Member_1_Storage_Security");p.add_argument("--output-root",required=True);a=p.parse_args()
    root=Path(a.member1_root).resolve();out=Path(a.output_root).resolve()
    if root==out or root in out.parents:raise ValueError("Output must be separate")
    out.mkdir(parents=True,exist_ok=True)
    source=root/"incoming"/"stream_events.json";before=hash_file(source)
    wanted={"G0","G5","G6","G8","EP0","S1-0","S1-1","S1-2","S1-3","S1-4"}
    with source.open(encoding="utf-8") as f: picked=[r for line in f if (r:=json.loads(line))["event_id"] in wanted]
    assert set(e["event_id"] for e in picked)==wanted
    fixture=out/"drill_input.jsonl"
    immutable_write(fixture,"".join(canonical(e)+"\n" for e in picked)+'{broken-json\n')
    contracts=load_contracts(root/"contracts")
    broker=Broker(out/"broker",contracts,trip_zones(root/"incoming"/"trips.csv"),sha(canonical(contracts).encode()))
    try:
        first=broker.process_file(fixture,"drill-1",inject_retry="G8",inject_exhausted="G6")
        db=broker.db
        assert first["retry_attempts"]==4,first
        recovered=db.execute("SELECT completed FROM batches WHERE batch_id='drill-recovery'").fetchone()
        if not recovered or not recovered[0]:
            assert db.execute("SELECT count(*) FROM events WHERE event_id='G6'").fetchone()[0]==0
        assert db.execute("SELECT count(*) FROM events WHERE event_id='G8'").fetchone()[0]==1
        # The accepted event-time history preserves the older status, but latest state is still COMPLETED.
        order=list(db.execute("SELECT event_id,status FROM events WHERE trip_id='T1' AND event_type='TRIP' ORDER BY event_time,event_id"))
        assert order[-1][1]=="COMPLETED"
        arrival=list(db.execute("SELECT event_id,status FROM events WHERE trip_id='T1' AND event_type='TRIP' ORDER BY publish_time,event_id"))
        assert arrival[-1][1]=="DRIVER_ASSIGNED"
        assert db.execute("SELECT lateness FROM events WHERE event_id='G5'").fetchone()[0]=="TOO_LATE_BACKFILL"
        assert db.execute("SELECT count(*) FROM dead_letters WHERE reason='MALFORMED_JSON'").fetchone()[0]==1
        assert db.execute("SELECT count(*) FROM dead_letters WHERE event_id='G0' AND reason LIKE '%RANGE:payload.latitude%'").fetchone()[0]==1
        assert db.execute("SELECT count(*) FROM dead_letters WHERE event_id='G6' AND reason='RETRY_EXHAUSTED' AND attempts=3").fetchone()[0]==1
        retry=list(db.execute("SELECT * FROM retry_log WHERE batch_id='drill-1' ORDER BY line,attempt"))
        assert len(retry)==4
        # Explicit correction for synthetic demo only; no original row is edited.
        corrected=[]
        for key in ("G0","G6"):
            e=next(e for e in picked if e["event_id"]==key)
            e=json.loads(canonical(e))
            if key=="G0":e["payload"]["latitude"]=12.9
            corrected.append(e)
        recovery=out/"approved_replay.jsonl";immutable_write(recovery,"".join(canonical(e)+"\n" for e in corrected))
        second=broker.process_file(recovery,"drill-recovery")
        assert second["accepted"]==2
        for key in ("G0","G6"):
            assert db.execute("SELECT count(*) FROM events WHERE event_id=?",(key,)).fetchone()[0]==1
            db.execute("UPDATE dead_letters SET recovery_event_id=? WHERE batch_id='drill-1' AND event_id=?",(key,key))
        db.commit()
        final=broker.process_file(recovery,"drill-replay")
        assert final["accepted"]==0 and final["duplicate"]==2
        assert hash_file(source)==before
        broker.export()
        result={"original_source_unchanged":True,"first":first,"recovery":second,"replay":final,"tests":{
            "duplicate_replay":"PASS","out_of_order_T1":"PASS","late_G5":"PASS","malformed_json":"PASS","invalid_coordinate_G0":"PASS","transient_retry_rollback":"PASS","retry_exhaustion_DLQ":"PASS","controlled_DLQ_recovery":"PASS"},
            "T1_publish_order":[dict(r) for r in arrival],"T1_event_time_order":[dict(r) for r in order],"totals":broker.totals(),
            "correction_note":"Synthetic G0 latitude changed to 12.9 in separate approved fixture; G6 unchanged retried after clearing injected outage."}
        write_json(out/"failure_drill_report.json",result)
        print("FAILURE DRILLS PASS",json.dumps(result),flush=True)
    finally:broker.close()
if __name__=="__main__":main()
