# Lakehouse loop in Rattle

The same ingest path lives here as a Rattle program (`lakehouse_loop/src/main.rt`). Land the CSVs, quarantine a bad row, repair an older partition, flag stale dates, and close on the contract. The host binary mirrors the Python sidecars: null-rate stats, ingest watermark, `close.json`, quarantine fingerprints, and partition-byte rollups.

[Rattle](https://github.com/anthropics/rattle) is a Rust-like language. The compiler targets **x86-64 Linux**. Unproved builds make no safety guarantees. The dialect is Rust, so `main.rs` is the host build of the same program.

`rattle` is not on PATH on this laptop.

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

The sample fixtures leave two contract breaks on purpose, so the program exits 1 after the close line.

## Run

```bash
# Linux x86-64 with rattle-run
rattle-run rattle/lakehouse_loop -- .

# This laptop: rustc of the dialect source
rustc -C opt-level=3 -o rattle/lakehouse_loop/lakehouse_loop rattle/lakehouse_loop/src/main.rs
./rattle/lakehouse_loop/lakehouse_loop . --counts
```

`pytest tests/test_rattle.py` builds the host binary and checks the golden fixtures.

`python -m lakehouse_pipeline_ops bench` times Python, C++, and this host binary on the same generated CSVs.
