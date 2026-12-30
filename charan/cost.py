"""Scenario estimates of logical bytes, before billing rules."""
import json

daily_rows = 10_000_000
# TIMESTAMP, NUMERIC, eight ASCII characters plus STRING overhead
daily = daily_rows * (8 + 16 + 10)
broad = daily * 30
for layout, scan in [('30 days', broad), ('daily partition', daily),
                     ('daily + trip clustering, hypothetical 25% blocks read', daily//4)]:
    print(json.dumps(dict(layout=layout, estimated_bytes=scan,
                          reduction_percent=round(100*(1-scan/broad),2))))
