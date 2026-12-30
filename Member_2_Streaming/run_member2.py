import argparse,csv,json,sys,time
from pathlib import Path
from streaming import Broker,load_contracts,trip_zones,hash_file,sha,canonical
def write_json(path,obj):
    p=Path(path);tmp=p.with_suffix(".tmp");tmp.write_text(json.dumps(obj,indent=2)+"\n",encoding="utf-8");tmp.replace(p)
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--member1-root",default="Member_1_Storage_Security")
    ap.add_argument("--output-root",required=True)
    ap.add_argument("--replays",type=int,default=3,help="Total deliveries of shared batch, including first delivery")
    a=ap.parse_args()
    if a.replays<1:ap.error("replays must be positive")
    root=Path(a.member1_root).resolve();out=Path(a.output_root).resolve()
    if root==out or root in out.parents:ap.error("Output must not be inside Member 1 input")
    source=root/"incoming"/"stream_events.json"
    files=[source,root/"incoming"/"trips.csv",*[root/"contracts"/(k+".json") for k in ("GPS","TRIP","PAYMENT")]]
    before={str(p.relative_to(root)):hash_file(p) for p in files}
    contracts=load_contracts(root/"contracts")
    broker=Broker(out,contracts,trip_zones(root/"incoming"/"trips.csv"),sha(canonical({k:v for k,v in before.items() if k!="incoming/stream_events.json"}).encode()))
    try:
        runs=[];initial=None
        for i in range(1,a.replays+1):
            t=time.perf_counter()
            batch=broker.process_file(source,f"baseline-{i}")
            totals=broker.totals()
            if initial is None:initial=totals
            if i>1:
                # Completed batches are returned from durable ledger. Both totals and replay dispositions must agree.
                assert totals==initial,"Replay inflated business data"
                assert batch["accepted"]==0,"Replay inserted new business records"
            print("DELIVERY:",json.dumps(batch),"BUSINESS:",json.dumps(totals),flush=True)
            runs.append({**batch,**totals,"elapsed_seconds":round(time.perf_counter()-t,3)})
        outputs=broker.export()
        with (outputs/"replay_report.csv").open("w",encoding="utf-8",newline="") as f:
            w=csv.DictWriter(f,fieldnames=list(runs[0]));w.writeheader();w.writerows(runs)
        assert before=={str(p.relative_to(root)):hash_file(p) for p in files},"Source changed"
        t1=list(broker.db.execute("SELECT event_id,status,source_sha,line FROM events WHERE trip_id='T1' AND event_type='TRIP' ORDER BY event_time,event_id"))
        # Observed order and final event-time state are both evidence; authoritative lifecycle is Member 3.
        late=broker.db.execute("SELECT event_id,lateness FROM events WHERE event_id='G5'").fetchone()
        check={"input_sha256":before,"input_unchanged":True,"delivery_count":a.replays,"totals":broker.totals(),"replay_stable":all(r["accepted"]==0 for r in runs[1:]),"T1_event_time_order":[dict(r) for r in t1],"G5":dict(late) if late else None}
        write_json(outputs/"verification.json",check)
        print("PIPELINE PASS:",json.dumps(check["totals"]),flush=True)
        print("RAW INPUT UNCHANGED; outputs:",outputs,flush=True)
    finally:broker.close()
if __name__=="__main__":main()
