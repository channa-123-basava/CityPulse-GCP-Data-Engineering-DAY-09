"""Collect and validate actual generated reports without copying bulky source/state."""
import argparse, csv, json, shutil, hashlib, sys
from pathlib import Path

def load(path):
    return json.loads(path.read_text(encoding="utf-8"))
def rows(path):
    with path.open(encoding="utf-8",newline="") as f:
        return list(csv.DictReader(f))
def require(ok, what):
    if not ok: raise ValueError("Evidence check failed: "+what)
def digest(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""):h.update(block)
    return h.hexdigest()
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--output-root",required=True)
    a=p.parse_args()
    root=Path(a.output_root).resolve()
    base=root/"baseline"/"outputs"
    drill=root/"drills"
    out=Path(__file__).resolve().parents[1]/"reports"/"windows_execution"
    verify=load(base/"verification.json")
    replay=rows(base/"replay_report.csv")
    beam=load(base/"beam_validation.json")
    failure=load(drill/"failure_drill_report.json")
    require(verify["input_unchanged"] and verify["replay_stable"],"raw input and replay")
    require(len(replay)==3,"three deliveries")
    require([int(r["accepted"]) for r in replay]==[192497,0,0],"replay acceptance")
    require(all(int(r["total"])==int(r["acknowledged"])==int(r["accepted"])+int(r["duplicate"])+int(r["rejected"])==192502 for r in replay),"delivery arithmetic")
    windows=rows(base/"event_time_windows.csv")
    require(len(windows)==3025 and sum(int(r["backfill_count"]) for r in windows)==74997,"window totals")
    require(beam["comparison"]=="PASS" and beam["windows"]==len(windows) and beam["event_count"]==74997,"Beam match")
    require(len(failure["tests"])==8 and all(x=="PASS" for x in failure["tests"].values()) and failure["replay"]["accepted"]==0 and failure["original_source_unchanged"],"failure drills")
    accepted=base/"accepted_events.jsonl"
    with accepted.open("rb") as f: count=sum(1 for _ in f)
    require(count==verify["totals"]["accepted_total"]==192497,"handoff payload row count")
    items={}
    for name in ("verification.json","replay_report.csv","beam_validation.json","event_time_windows.csv","late_events.csv","dead_letter_summary.csv","delivery_summary.csv","retry_log.csv","beam_windows.jsonl"):
        items[Path("baseline")/name]=base/name
    items[Path("drills/failure_drill_report.json")]=drill/"failure_drill_report.json"
    for name in ("dead_letter_summary.csv","delivery_summary.csv","retry_log.csv","late_events.csv"):
        items[Path("drills")/name]=drill/"broker"/"outputs"/name
    for rel, source in items.items():
        require(source.is_file(),str(source))
    for rel, source in items.items():
        dest=out/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,dest)
        print("COPIED",rel)
    manifest={"status":"PASS","accepted_events_rows":count,"accepted_events_sha256":digest(accepted),
              "accepted_events_relative_path":"baseline/outputs/accepted_events.jsonl",
              "source_sha256":verify["input_sha256"],
              "report_sha256":{rel.as_posix():digest(out/rel) for rel in items}}
    (out/"handoff_manifest.json").write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8")
    print("EVIDENCE COLLECTION PASS: 3 deliveries, 8 drills, 3025 windows, 74997 metric events")
    print("HANDOFF:",accepted,"SHA-256:",manifest["accepted_events_sha256"])
    print("REPORTS:",out)
if __name__=="__main__":main()
