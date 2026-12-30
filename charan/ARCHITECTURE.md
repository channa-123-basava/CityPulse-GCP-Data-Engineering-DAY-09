# CityPulse | Testing and recovery architecture

**Day 09 · Member 5 · Charan**  
Python and SQLite simulate the recovery workflow locally. Separate checks read the team's published reports. BigQuery costs are estimates.

## How a delivery reaches trusted revenue

```mermaid
flowchart TD
    E["Synthetic trip, GPS and payment events"] --> V["Parse and validate each delivery"]
    V --> A["Raw log with body and outcome"]
    V -->|Valid| D{"New event ID?"}
    A -->|Rejected| Q["Review reason and correct payload"]
    Q -->|Resubmit| V
    D -->|No| S["Skip repeated delivery"]
    D -->|Yes| R[("Committed SQLite refined events")]
    R -->|GPS| L{"Delay over 10 minutes?"}
    L -->|Yes| B["Hold for controlled backfill"]
    L -->|No| W["Count GPS points in 5-minute windows"]
    B -->|Rebuild from unique events| W
    R -->|Trip| T["Select latest status by event time and ID"]
    R -->|Payment| P["Check payment IDs and trip references"]
    T --> G{"Payments valid and completed fares matched?"}
    P --> G
    F["Expected fares from fares.csv"] --> G
    G -->|Yes| M[("Replace trusted totals atomically")]
    G -->|No| H["Block publication and keep previous totals"]
    classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
    classDef stop fill:#ffe4e6,stroke:#be123c,color:#881337
    classDef store fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    class M,W good
    class H,Q stop
    class R,A store
```

**Recovery checkpoint.** [pipeline.py](pipeline.py) commits refined events before publishing the mart. The restart test interrupts processing at that boundary, reopens SQLite and replays the same event IDs. The previous snapshot remains available until reconciliation succeeds.

| Restart test | Completed trips | Payments | Revenue in minor units |
|---|---:|---:|---:|
| Before interruption | 1 | 1 | 12,500 |
| After reopening, before retry | 1 | 1 | 12,500 |
| After replay and publication | 2 | 2 | 25,000 |

## How team results are verified

```mermaid
flowchart TD
    A["Member 1 · Landing report"] --> V["verify_team.py"]
    B["Member 2 · Replay report"] --> V
    C["Member 3 · Warehouse counts and tests"] --> V
    D["Member 4 · Operational scorecard"] --> V
    V --> I["Check batch IDs, replay totals and row counts"]
    V --> J["Check analytics results and publication status"]
    I --> O["team_evidence.txt"]
    J --> O
```

All 27 report checks passed. One check confirms that Member 4 blocked revenue publication after detecting one duplicate and one orphan payment. The warehouse and streaming runs use separate datasets.

## Evidence and cost analysis

| Scope | Implementation | Result |
|---|---|---|
| Six failure scenarios and CSV checks | [Recovery tests](test_recovery.py) and [contract tests](test_contract.py) | [10 tests passed](evidence.txt) |
| Synthetic volume check | [integration.py](integration.py) | [25,000 trips and 50,000 GPS points](scale.json) |
| Cross-team verification | [verify_team.py](verify_team.py) | [27 checks passed](team_evidence.txt) |
| BigQuery scan model | [SQL](cost.sql) and [Python estimates](cost.py) | [Estimated bytes](estimates.jsonl) |

At 10 million payments per day and 34 projected bytes per row, a 30-day scan reads an estimated 10.2 GB. A one-day partition reads 340 MB when only that day is needed. The 85 MB clustering scenario assumes a quarter of the partition is read. No BigQuery jobs were run.
