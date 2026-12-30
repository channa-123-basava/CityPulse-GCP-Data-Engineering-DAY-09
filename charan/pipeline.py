"""Local CityPulse recovery model. One SQLite file per synthetic drill."""
import json
import sqlite3
from datetime import datetime


def epoch(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("timezone required")
    return int(dt.timestamp())


class Warehouse:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.sql = self.db.execute
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS fares(trip TEXT PRIMARY KEY, cents INTEGER);
        CREATE TABLE IF NOT EXISTS raw(body TEXT, outcome TEXT);
        CREATE TABLE IF NOT EXISTS refined(
          id TEXT PRIMARY KEY, trip TEXT, kind TEXT, ts INTEGER, status TEXT,
          payment TEXT, cents INTEGER, pending INTEGER);
        CREATE TABLE IF NOT EXISTS gps_window(start INTEGER PRIMARY KEY, points INTEGER);
        CREATE TABLE IF NOT EXISTS trusted(trips INTEGER, payments INTEGER, cents INTEGER);
        CREATE VIEW IF NOT EXISTS latest AS
          SELECT *, row_number() OVER(PARTITION BY trip ORDER BY ts DESC,id DESC) AS rn
          FROM refined WHERE kind='TRIP';
        """)

    def ingest(self, body):
        with self.db:
            try:
                event = json.loads(body)
                p = event['payload']
                key, trip, kind = event['event_id'], p['trip_id'], event['event_type']
                if not all(isinstance(x, str) and x.strip() for x in (key, trip, kind)):
                    raise ValueError('invalid identifier')
                ts = epoch(event['event_time'])
                delay = epoch(event['publish_time']) - ts
                if kind == 'GPS':
                    if not (-90 <= p['latitude'] <= 90 and -180 <= p['longitude'] <= 180):
                        raise ValueError('invalid coordinates')
                elif kind == 'PAYMENT':
                    if not p['payment_id'] or type(p['cents']) != int or p['cents'] <= 0:
                        raise ValueError('invalid payment')
                elif kind != 'TRIP' or p['status'] not in (
                        'BOOKED','DRIVER_ASSIGNED','ARRIVED','STARTED','COMPLETED','CANCELLED'):
                    raise ValueError('invalid lifecycle event')
                late = int(kind == 'GPS' and delay > 600)
                inserted = self.sql('INSERT OR IGNORE INTO refined VALUES(?,?,?,?,?,?,?,?)',
                                    (key, trip, kind, ts, p.get('status'), p.get('payment_id'),
                                     p.get('cents'), late)).rowcount
                result = ('late' if late else 'accepted') if inserted else 'duplicate'
            except json.JSONDecodeError:
                result = 'reject: malformed JSON'
            except (ValueError, KeyError, TypeError, AttributeError, sqlite3.ProgrammingError) as exc:
                result = 'reject: ' + str(exc)
            self.sql('INSERT INTO raw VALUES(?,?)', (body, result))
        return result

    def windows(self, backfill=False):
        with self.db:
            if backfill:
                self.sql('UPDATE refined SET pending=0 WHERE pending=1')
            self.sql('DELETE FROM gps_window')
            self.sql("""INSERT INTO gps_window SELECT ts-ts%300,count(*) FROM refined
                        WHERE kind='GPS' AND pending=0 GROUP BY 1""")

    def publish(self, crash=False):
        if crash:
            raise RuntimeError('after refined commit')
        with self.db:
            self.sql('BEGIN IMMEDIATE')
            if self.sql("""SELECT payment FROM refined WHERE kind='PAYMENT'
                           GROUP BY payment HAVING count(*)>1""").fetchone():
                return 'duplicate payment'
            if self.sql("""SELECT 1 FROM refined p LEFT JOIN latest t
                           ON p.trip=t.trip AND t.rn=1 AND t.status='COMPLETED'
                           WHERE p.kind='PAYMENT' AND t.id IS NULL""").fetchone():
                return 'orphan payment'
            if self.sql("""SELECT t.trip FROM latest t LEFT JOIN fares f ON t.trip=f.trip
                           LEFT JOIN refined p ON t.trip=p.trip AND p.kind='PAYMENT'
                           WHERE t.rn=1 AND t.status='COMPLETED' GROUP BY t.trip,f.cents
                           HAVING f.cents IS NULL OR coalesce(sum(p.cents),0)<>f.cents""").fetchone():
                return 'fare mismatch'
            self.sql('DELETE FROM trusted')
            self.sql("""INSERT INTO trusted SELECT
                        (SELECT count(*) FROM latest WHERE rn=1 AND status='COMPLETED'),
                        count(*),coalesce(sum(cents),0) FROM refined WHERE kind='PAYMENT'""")
        return 'published'
