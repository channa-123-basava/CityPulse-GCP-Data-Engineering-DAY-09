"""Durable local equivalent of Pub/Sub + Dataflow event consumption.
No live GCP credentials or third-party libraries required for the main processor.
"""
import csv, hashlib, json, math, re, sqlite3, time, shutil
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

TOPICS={"TRIP":"trip-status","GPS":"gps","PAYMENT":"payments"}
WINDOW=300
WATERMARK_DELAY=120
ALLOWED_LATENESS=600
ID_RE=re.compile(r"^[A-Za-z0-9_-]+$")
def now(): return datetime.now(timezone.utc).isoformat().replace("+00:00","Z")
def canonical(value): return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)
def sha(data): return hashlib.sha256(data).hexdigest()
def hash_file(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""): h.update(chunk)
    return h.hexdigest()
def epoch(value):
    if not isinstance(value,str): raise ValueError("timestamp must be a string")
    d=datetime.fromisoformat(value.replace("Z","+00:00"))
    if d.tzinfo is None: raise ValueError("timezone required")
    return d.timestamp()
def utc(t): return datetime.fromtimestamp(t,timezone.utc).isoformat().replace("+00:00","Z")
def load_contracts(path):
    return {kind:json.loads((Path(path)/(kind+".json")).read_text(encoding="utf-8-sig")) for kind in TOPICS}
def validate_schema(value,schema,path=""):
    """Evaluate all JSON Schema keywords used in Member 1's three contracts."""
    errors=[]
    kind=schema.get("type")
    valid={"object":isinstance(value,dict),"string":isinstance(value,str),
           "number":(isinstance(value,int) and not isinstance(value,bool)) or (isinstance(value,float) and math.isfinite(value)),
           "integer":isinstance(value,int) and not isinstance(value,bool)}.get(kind,True)
    if not valid:return [f"TYPE:{path or 'envelope'}"]
    if "enum" in schema and value not in schema["enum"]: errors.append(f"ENUM:{path}")
    if isinstance(value,dict):
        for k in schema.get("required",[]):
            if k not in value: errors.append(f"MISSING:{path+k}")
        for k,sub in schema.get("properties",{}).items():
            if k in value:errors.extend(validate_schema(value[k],sub,path+k+"."))
    if isinstance(value,str):
        if "pattern" in schema and not re.fullmatch(schema["pattern"],value):errors.append(f"IDENTIFIER:{path.rstrip('.')}")
        if schema.get("format")=="date-time":
            try:epoch(value)
            except (ValueError,OverflowError): errors.append(f"TIMESTAMP:{path.rstrip('.')}")
    if kind in ("number","integer"):
        if "minimum" in schema and value<schema["minimum"]:errors.append(f"RANGE:{path.rstrip('.')}")
        if "maximum" in schema and value>schema["maximum"]:errors.append(f"RANGE:{path.rstrip('.')}")
    return errors
def decode(raw,contracts):
    try:
        def no_constants(x):raise ValueError("nonfinite JSON constant")
        e=json.loads(raw,parse_constant=no_constants)
    except (ValueError,UnicodeDecodeError):return None,["MALFORMED_JSON"]
    if not isinstance(e,dict):return None,["INVALID_ENVELOPE"]
    k=e.get("event_type")
    if not isinstance(k,str) or k not in contracts:return e,["UNSUPPORTED_EVENT_TYPE"]
    issues=validate_schema(e,contracts[k])
    if not issues:
        try:
            if epoch(e["publish_time"])<epoch(e["event_time"]): issues.append("PUBLISH_BEFORE_EVENT")
            if k=="PAYMENT":
                if epoch(e["payload"]["payment_time"])!=epoch(e["event_time"]): issues.append("PAYMENT_TIME_MISMATCH")
                if Decimal(str(e["payload"]["amount"]))*100 % 1: issues.append("PAYMENT_PRECISION")
        except (ValueError,OverflowError):issues.append("INVALID_TIMESTAMP")
    return e,issues

SCHEMA="""
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sources(sha TEXT PRIMARY KEY,path TEXT NOT NULL,bytes INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS batches(batch_id TEXT PRIMARY KEY,source_sha TEXT NOT NULL,created TEXT NOT NULL,completed TEXT);
CREATE TABLE IF NOT EXISTS events(event_id TEXT PRIMARY KEY,signature TEXT NOT NULL,event_type TEXT NOT NULL,topic TEXT NOT NULL,event_time REAL NOT NULL,publish_time REAL NOT NULL,processing_time TEXT NOT NULL,trip_id TEXT NOT NULL,zone TEXT NOT NULL,status TEXT,ref TEXT,amount_cents INTEGER NOT NULL,orphan INTEGER NOT NULL,lateness TEXT NOT NULL,watermark REAL,raw_json TEXT NOT NULL,source_sha TEXT NOT NULL,line INTEGER NOT NULL,batch_id TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS payment_ref ON events(ref) WHERE ref IS NOT NULL;
CREATE TABLE IF NOT EXISTS deliveries(batch_id TEXT NOT NULL,line INTEGER NOT NULL,source_sha TEXT NOT NULL,event_id TEXT,topic TEXT,disposition TEXT NOT NULL,reason TEXT,attempts INTEGER NOT NULL,ack_time TEXT NOT NULL,PRIMARY KEY(batch_id,line));
CREATE TABLE IF NOT EXISTS dead_letters(batch_id TEXT NOT NULL,line INTEGER NOT NULL,source_sha TEXT NOT NULL,event_id TEXT,reason TEXT NOT NULL,raw_text TEXT NOT NULL,attempts INTEGER NOT NULL,recovery_event_id TEXT,PRIMARY KEY(batch_id,line));
CREATE TABLE IF NOT EXISTS retry_log(batch_id TEXT NOT NULL,line INTEGER NOT NULL,attempt INTEGER NOT NULL,reason TEXT NOT NULL,PRIMARY KEY(batch_id,line,attempt));
CREATE TABLE IF NOT EXISTS windows(window_start INTEGER NOT NULL,zone TEXT NOT NULL,metric TEXT NOT NULL,online_count INTEGER NOT NULL,backfill_count INTEGER NOT NULL,PRIMARY KEY(window_start,zone,metric));
"""
class Broker:
    def __init__(self,root,contracts,trips,contract_hash):
        self.root=Path(root); self.root.mkdir(parents=True,exist_ok=True)
        self.contracts=contracts; self.trips=trips
        self.db=sqlite3.connect(self.root/"stream_state.sqlite")
        self.db.row_factory=sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript(SCHEMA)
        for key,value in {"contract_hash":contract_hash,"window_seconds":str(WINDOW),"watermark_delay":str(WATERMARK_DELAY),"allowed_lateness":str(ALLOWED_LATENESS)}.items():
            old=self.db.execute("SELECT value FROM settings WHERE key=?",(key,)).fetchone()
            if old and old[0]!=value:raise ValueError("State contract changed; choose a new output root")
            self.db.execute("INSERT OR IGNORE INTO settings VALUES (?,?)",(key,value))
        self.db.commit()
    def close(self):self.db.close()
    def archive(self,source):
        digest=hash_file(source); rawdir=self.root/"raw";rawdir.mkdir(exist_ok=True)
        p=rawdir/(digest+".ndjson")
        if p.exists():
            if hash_file(p)!=digest:raise RuntimeError("Immutable raw archive corrupted")
        else:
            temp=p.with_suffix(".tmp");shutil.copyfile(source,temp)
            if hash_file(temp)!=digest:raise RuntimeError("Source changed during copy")
            temp.replace(p)
        self.db.execute("INSERT OR IGNORE INTO sources VALUES (?,?,?)",(digest,str(p.relative_to(self.root)),p.stat().st_size))
        self.db.commit()
        return digest,p
    def process_file(self,source,batch_id,inject_retry=None,inject_exhausted=None):
        digest,archived=self.archive(source)
        existing=self.db.execute("SELECT source_sha,completed FROM batches WHERE batch_id=?",(batch_id,)).fetchone()
        if existing and existing[0]!=digest:raise ValueError("Batch ID reused with different source")
        if existing and existing[1]:return self.batch_summary(batch_id)
        self.db.execute("INSERT OR IGNORE INTO batches VALUES (?,?,?,NULL)",(batch_id,digest,now()))
        self.db.commit()
        clock=self.db.execute("SELECT value FROM settings WHERE key='publish_clock'").fetchone()
        maxp=float(clock[0]) if clock else None
        # Monotonic simulation clock of committed valid deliveries, including duplicates.
        with archived.open("rb") as f:
            for line,b in enumerate(f,1):
                if self.db.execute("SELECT 1 FROM deliveries WHERE batch_id=? AND line=?",(batch_id,line)).fetchone():continue
                try:
                    raw=b.decode("utf-8").rstrip("\r\n")
                    e,issues=decode(raw,self.contracts)
                except UnicodeDecodeError:
                    raw=b.decode("utf-8",errors="replace").rstrip("\r\n")
                    e,issues=None,["INVALID_UTF8"]
                event_id=e.get("event_id") if isinstance(e,dict) and isinstance(e.get("event_id"),str) else None
                topic=TOPICS.get(e.get("event_type"),"unrouted") if isinstance(e,dict) and isinstance(e.get("event_type"),str) else "unrouted"
                attempts=1; disposition="REJECTED"; reason="|".join(issues)
                if not issues:
                    pub=epoch(e["publish_time"]); et=epoch(e["event_time"])
                    # Use publish clock before processing the current delivery; late records never regress it.
                    maxp=pub if maxp is None else max(maxp,pub)
                    watermark=maxp-WATERMARK_DELAY
                    end=int(et//WINDOW)*WINDOW+WINDOW
                    late="TOO_LATE_BACKFILL" if watermark>=end+ALLOWED_LATENESS else "WITHIN_LATENESS" if watermark>=end else "ON_TIME"
                    payload=e["payload"];kind=e["event_type"];trip=payload["trip_id"];ref=payload.get("transaction_reference") if kind=="PAYMENT" else None
                    status=payload.get("trip_status") if kind=="TRIP" else payload.get("payment_status") if kind=="PAYMENT" else None
                    signature=sha(canonical({k:v for k,v in e.items() if k!="publish_time"}).encode())
                    old=self.db.execute("SELECT signature FROM events WHERE event_id=?",(event_id,)).fetchone()
                    old_ref=self.db.execute("SELECT raw_json FROM events WHERE ref=?",(ref,)).fetchone() if ref else None
                    if old:disposition,reason=("DUPLICATE","EVENT_ID_REPLAY") if old[0]==signature else ("REJECTED","CONFLICTING_EVENT_ID")
                    elif old_ref:
                        prior=json.loads(old_ref[0])
                        disposition,reason=("DUPLICATE","PAYMENT_REFERENCE_REPLAY") if prior["payload"]==payload else ("REJECTED","CONFLICTING_PAYMENT_REFERENCE")
                    else:
                        zone=payload.get("pickup_zone") or self.trips.get(trip,"UNKNOWN")
                        orphan=int(trip not in self.trips)
                        cents=int(Decimal(str(payload["amount"]))*100) if kind=="PAYMENT" else 0
                        vals=(event_id,signature,kind,topic,et,pub,now(),trip,zone,status,ref,cents,orphan,late,watermark,canonical(e),digest,line,batch_id)
                        for a in range(1,4):
                            attempts=a; self.db.execute("SAVEPOINT delivery")
                            try:
                                self.db.execute("INSERT INTO events VALUES ("+",".join("?"*len(vals))+")",vals)
                                if (inject_retry==event_id and a==1) or inject_exhausted==event_id:
                                    raise RuntimeError("INJECTED_TRANSIENT_AFTER_INSERT")
                                metric="GPS_ACTIVITY" if kind=="GPS" else "TRIP_DEMAND" if kind=="TRIP" and status=="BOOKED" else None
                                if metric:
                                    self.db.execute("INSERT INTO windows VALUES (?,?,?,?,?) ON CONFLICT(window_start,zone,metric) DO UPDATE SET online_count=online_count+excluded.online_count,backfill_count=backfill_count+excluded.backfill_count",
                                        (end-WINDOW,zone,metric,int(late!="TOO_LATE_BACKFILL"),1))
                                self.db.execute("RELEASE delivery");disposition,reason="ACCEPTED",None;break
                            except RuntimeError as ex:
                                self.db.execute("ROLLBACK TO delivery");self.db.execute("RELEASE delivery")
                                self.db.execute("INSERT INTO retry_log VALUES (?,?,?,?)",(batch_id,line,a,str(ex)))
                                disposition,reason="REJECTED","RETRY_EXHAUSTED"
                if disposition=="REJECTED":
                    self.db.execute("INSERT INTO dead_letters VALUES (?,?,?,?,?,?,?,NULL)",(batch_id,line,digest,event_id,reason,raw,attempts))
                # ACK is a simulation audit marker committed atomically with the event or DLQ record.
                self.db.execute("INSERT INTO deliveries VALUES (?,?,?,?,?,?,?,?,?)",(batch_id,line,digest,event_id,topic,disposition,reason,attempts,now()))
                if line%2000==0:
                    if maxp is not None:self.db.execute("INSERT OR REPLACE INTO settings VALUES ('publish_clock',?)",(str(maxp),))
                    self.db.commit()
        if maxp is not None:self.db.execute("INSERT OR REPLACE INTO settings VALUES ('publish_clock',?)",(str(maxp),))
        self.db.execute("UPDATE batches SET completed=? WHERE batch_id=?",(now(),batch_id));self.db.commit()
        if hash_file(source)!=digest:raise RuntimeError("Source mutated during processing")
        return self.batch_summary(batch_id)
    def batch_summary(self,batch_id):
        rows=self.db.execute("SELECT disposition,count(*) n FROM deliveries WHERE batch_id=? GROUP BY disposition",(batch_id,)).fetchall()
        counts={r[0]:r[1] for r in rows};retry=self.db.execute("SELECT count(*) FROM retry_log WHERE batch_id=?",(batch_id,)).fetchone()[0]
        return {"batch_id":batch_id,"total":sum(counts.values()),"accepted":counts.get("ACCEPTED",0),"duplicate":counts.get("DUPLICATE",0),"rejected":counts.get("REJECTED",0),"retry_attempts":retry,"acknowledged":sum(counts.values())}
    def totals(self):
        db=self.db
        result={r[0]:r[1] for r in db.execute("SELECT event_type,count(*) FROM events GROUP BY event_type")}
        return {"accepted_total":sum(result.values()),"trip_events":result.get("TRIP",0),"gps_events":result.get("GPS",0),"payment_events":result.get("PAYMENT",0),"payment_cents":db.execute("SELECT coalesce(sum(amount_cents),0) FROM events WHERE event_type='PAYMENT' AND status='SUCCESS'").fetchone()[0],"orphan_payments":db.execute("SELECT count(*) FROM events WHERE event_type='PAYMENT' AND orphan=1").fetchone()[0],"late_backfill_events":db.execute("SELECT count(*) FROM events WHERE lateness='TOO_LATE_BACKFILL'").fetchone()[0],"window_online":db.execute("SELECT coalesce(sum(online_count),0) FROM windows").fetchone()[0],"window_backfilled":db.execute("SELECT coalesce(sum(backfill_count),0) FROM windows").fetchone()[0]}
    def export(self):
        out=self.root/"outputs";out.mkdir(exist_ok=True)
        f=out/"accepted_events.jsonl"; tmp=f.with_suffix(".tmp")
        with tmp.open("w",encoding="utf-8",newline="\n") as w:
            for r in self.db.execute("SELECT * FROM events ORDER BY publish_time,batch_id,line,event_id"):
                e=json.loads(r["raw_json"]);e.update(processing_time=r["processing_time"],topic=r["topic"],lateness_class=r["lateness"],event_date=utc(r["event_time"])[:10],source_sha256=r["source_sha"],source_line=r["line"],batch_id=r["batch_id"],orphan_trip=bool(r["orphan"]),service_zone=r["zone"])
                w.write(canonical(e)+"\n")
        tmp.replace(f)
        for name,query in {
          "event_time_windows.csv":"SELECT window_start,zone,metric,online_count,backfill_count,backfill_count-online_count AS late_correction_count FROM windows ORDER BY window_start,zone,metric",
          "late_events.csv":"SELECT event_id,event_type,trip_id,event_time,publish_time,watermark,lateness FROM events WHERE lateness!='ON_TIME' ORDER BY publish_time,event_id",
          "dead_letter_summary.csv":"SELECT batch_id,line,event_id,reason,attempts,recovery_event_id FROM dead_letters ORDER BY batch_id,line",
          "delivery_summary.csv":"SELECT batch_id,topic,disposition,count(*) AS messages FROM deliveries GROUP BY batch_id,topic,disposition ORDER BY batch_id,topic,disposition",
          "retry_log.csv":"SELECT * FROM retry_log ORDER BY batch_id,line,attempt",
        }.items():
            cursor=self.db.execute(query)
            with (out/name).open("w",encoding="utf-8",newline="") as w:
                cw=csv.writer(w);cw.writerow([c[0] for c in cursor.description])
                for row in cursor:
                    values=list(row)
                    if name=="event_time_windows.csv":values[0]=utc(values[0])
                    if name=="late_events.csv":values[3:6]=[utc(v) if v is not None else "" for v in values[3:6]]
                    cw.writerow(values)
        with (out/"dead_letters.jsonl").open("w",encoding="utf-8",newline="\n") as w:
            for r in self.db.execute("SELECT * FROM dead_letters ORDER BY batch_id,line"):w.write(canonical(dict(r))+"\n")
        return out
def trip_zones(path):
    with Path(path).open(encoding="utf-8-sig",newline="") as f:return {r["trip_id"]:r["pickup_zone"] for r in csv.DictReader(f)}
