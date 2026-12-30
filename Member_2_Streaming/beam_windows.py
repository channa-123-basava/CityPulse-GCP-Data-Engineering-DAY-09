"""Actual Apache Beam bounded event-time backfill; compare with local streaming windows.
The durable simulator, not Beam DirectRunner, models delivery-time watermark/late arrivals.
"""
import argparse,csv,json
from pathlib import Path
import apache_beam as beam
from apache_beam.options.pipeline_options import PipelineOptions
from apache_beam.transforms.window import FixedWindows,TimestampedValue
from streaming import epoch,utc,WINDOW,ALLOWED_LATENESS

def metric_event(line):
    e=json.loads(line)
    kind=e["event_type"]
    metric="GPS_ACTIVITY" if kind=="GPS" else "TRIP_DEMAND" if kind=="TRIP" and e["payload"]["trip_status"]=="BOOKED" else None
    if metric:
        yield TimestampedValue(((e["service_zone"],metric),1),epoch(e["event_time"]))

class FormatWindow(beam.DoFn):
    def process(self,element,window=beam.DoFn.WindowParam):
        (zone,metric),count=element
        yield json.dumps({"window_start":utc(window.start.micros/1e6),"zone":zone,"metric":metric,"count":count},sort_keys=True)

def main():
    p=argparse.ArgumentParser();p.add_argument("--output-root",required=True);a=p.parse_args()
    out=Path(a.output_root).resolve()/"outputs";input_file=out/"accepted_events.jsonl";result=out/"beam_windows.jsonl"
    options=PipelineOptions(["--runner=DirectRunner","--direct_num_workers=1","--direct_running_mode=in_memory"])
    # Offline replay/backfill over already deduplicated accepted events, including too-late events.
    # Default event-time watermark trigger; allowed lateness declared (not a live-watermark test).
    with beam.Pipeline(options=options) as pipeline:
        (pipeline | "Read accepted stream" >> beam.io.ReadFromText(str(input_file))
         | "Assign event-time timestamps" >> beam.FlatMap(metric_event)
         | "Five-minute windows" >> beam.WindowInto(FixedWindows(WINDOW),allowed_lateness=ALLOWED_LATENESS)
         | "Aggregate by zone and metric" >> beam.CombinePerKey(sum)
         | "Format window output" >> beam.ParDo(FormatWindow())
         | "Write backfill results" >> beam.io.WriteToText(str(result),shard_name_template=""))
    expected={}
    with (out/"event_time_windows.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):expected[(r["window_start"],r["zone"],r["metric"])]=int(r["backfill_count"])
    actual={}
    with result.open(encoding="utf-8") as f:
        for line in f:
            r=json.loads(line);key=(r["window_start"],r["zone"],r["metric"])
            if key in actual:raise AssertionError("Duplicate window output")
            actual[key]=r["count"]
    assert expected==actual,"Beam vs local backfill windows differ"
    report={"runner":"Apache Beam DirectRunner","window_seconds":WINDOW,"allowed_lateness_seconds":ALLOWED_LATENESS,"comparison":"PASS","windows":len(actual),"event_count":sum(actual.values()),"scope":"Bounded backfill; simulated arrival watermark handled by durable broker"}
    (out/"beam_validation.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print("BEAM WINDOW VALIDATION PASS",json.dumps(report),flush=True)
if __name__=="__main__":main()
