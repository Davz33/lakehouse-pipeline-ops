# Lakehouse loop in C++

Same core path as the Python kit.

Read the fixture CSVs, set aside a bad row, write a partitioned table, merge a late row into an older date, age each partition against the clock, and compare row counts with the contract. The binary also writes `column_null_stats.csv`, `ingest_watermark.json`, `close.json`, quarantine fingerprints, and hub partition byte totals beside the text report. The process exits 1 when any contract break remains.

```mermaid
flowchart LR
  A[shipments.csv] --> B[clean rows]
  B --> C[quarantine]
  B --> D[late arrivals]
  D --> E[repair older dates]
  E --> F[partition table]
  F --> G[freshness]
  G --> H[contract]
  H --> I[close line]
  C --> I
```

## Build and run

```bash
make -C cpp
./cpp/build/lakehouse_loop .
./cpp/build/lakehouse_loop fixtures --counts
```

The first argument is the repo root or the fixtures directory. `--counts` prints the golden tallies. The bench uses that mode.

From the repo root, `pytest tests/test_cpp.py` compiles this binary and checks the golden fixtures.
