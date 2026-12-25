# lakehouse-pipeline-ops

A small ingest loop on shipment CSVs built from public flight arrival data. Files land, bad rows are set aside, clean rows go into a partitioned table, late rows repair older dates, and the run ends with one close line.

This is a local table layout on disk. It is not a vendor lakehouse product.

![Lakehouse operator report with contract breaks, quarantine, and hub rollups](docs/operator-report.png)

![Live Shiny ingest console with reactive hub charts and a filtered table](docs/screenshots/workbench.png)

Live demo: <https://lakehouse-pipeline-ops-workbench.telezueri.workers.dev> — Cloudflare-hosted Shiny ingest console (Cloudflare Containers; wakes on the first request after idle).

## Data

The rows come from the US Bureau of Transportation Statistics on-time performance file for September 2026. Each flight arriving at ATL, CLT, DEN, DFW, LAX, or ORD stands in for one shipment into that hub. The demo keeps 60 flights per hub per day for 18 to 20 September, 1,080 rows in all. A few bad rows are added by hand so the quarantine has work to do. These are passenger flights used as a stand-in, not parcel records. The mapping and licence notes are in `fixtures/SOURCES.md`.

```
python scripts/fetch_public_shipments.py
```

The script downloads the month (about 27 MB), rewrites the demo fixtures, and writes 140,082 rows under `fixtures/bench/data/` for the bench.

## Workflow

1. Land `fixtures/shipments.csv` with `fixtures/hubs.csv` and `fixtures/schema.json`.
2. Quarantine a row that fails a required field or a type check. `quarantine.csv` names the source file, line, column, and reason. Unknown hubs and duplicate ids go there too.
3. Write cleaned rows under `.demo-output/shipments/event_date=.../hub=.../`.
4. Read `fixtures/late_arrivals.csv`. A row whose event date is older than the newest landed date is merged into that partition and counted as a repair. It is not added to the delay list.
5. Age each partition against `fixtures/clock.json` (`as_of` 2026-09-21 12:00, stale after 48 hours). Stale partitions are listed in `freshness.csv`.
6. Compare partition row counts with `fixtures/partition_contract.csv`. Mismatches land in `contract_breaks.csv`. The fixture expects two breaks on purpose: ORD on 2026-09-20 is one row short, and ATL on 2026-09-17 never arrived.
7. Compare landed CSV headers with `fixtures/schema.json`. A missing required column or an unexpected extra column is written to `schema_drift.csv` and named in the operator report.
8. Summarize blank fields on landed rows in `column_null_stats.csv` and list non-zero null rates in the report.
9. Roll cleaned rows up by hub into `hub_rollup.csv`: cleaned rows, delayed rows, partition count, and summed on-disk partition bytes.
10. Write `ingest_watermark.json` (fixture clock, max event date, landed/cleaned/partition counts) and `close.json` with the same close fields plus an `ok` flag when contracts pass.
11. Each quarantine row gets a stable `fingerprint` in `quarantine.csv` for dedup tracking across replays.
12. Print the operator report, save it as `.demo-output/report.txt` and `.demo-output/report.html`, and finish with a close line. The process exits 1 when any contract breaks.

## Reports

The operator report is the ingest close. It opens with the contract breaks a human still has to repair, then the KPI strip, then the tables. Delayed rows stay on the page in a scroll box; the CSV holds the same list.

The workbench is the live ingest console. Pick a hub and switch tables; the scope strip, chart deck, and table update together. The HTML report is the desk view of the same run.

## Run

From the repo root:

```
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,app]"
python -m lakehouse_pipeline_ops
python -m lakehouse_pipeline_ops app
pytest
```

`app` opens the ingest console: pick a hub and switch among hub rollup, quarantine, freshness, contract breaks, and delayed rows. R: `Rscript r/analyze.R` after the ingest run.

The module exits 1 on this fixture because the contract breaks. That is the close check, not a crash. Open `.demo-output/report.html` for the desk view of the same run.

Golden counts: 1086 landed, 6 quarantined, 1080 cleaned, 318 delayed, 2 repaired, 18 partitions, 12 stale, 2 contract breaks. The static HTML desk lists the delayed rows in a scroll box; the CSV files hold the same rows. The ingest console can switch among hub rollup, quarantine, freshness, contract breaks, and delayed rows.

## Three engines

| Engine | Where |
| --- | --- |
| Python | `src/lakehouse_pipeline_ops/` |
| C++ | `cpp/` |
| Rattle | `rattle/` |

```
make -C cpp
./cpp/build/lakehouse_loop . --counts
rustc -C opt-level=3 -o rattle/lakehouse_loop/lakehouse_loop rattle/lakehouse_loop/src/main.rs
./rattle/lakehouse_loop/lakehouse_loop . --counts
python -m lakehouse_pipeline_ops bench
```

`python -m lakehouse_pipeline_ops bench` times Python, C++, and the Rattle host binary on the same input and prints which was faster. It uses the public sample left by the fetch script. Without that sample, or with `--n`, it generates rows (8,000 by default). The bench data is not committed.

On this laptop, 24 December 2026, 140,082 public rows including two late repairs, mean of 5 runs:

| Engine | Mean wall time |
| --- | --- |
| Python | 715.4 ms |
| C++ | 433.1 ms |
| Rattle (rustc of dialect source) | 843.0 ms |

Faster host engine on that run: C++.

See `cpp/README.md` and `rattle/README.md`.

Source: US Department of Transportation, Bureau of Transportation Statistics. No customer data.

## Cloudflare Containers

The hosted workbench runs on Cloudflare Containers (one `basic` instance, sleeps after 10 minutes idle). To redeploy from the repo root:

```bash
cd cloudflare
npm install
npx wrangler deploy
```

`wrangler.jsonc` builds the image from the repo root with `.dockerignore`, pins the public host in `src/index.ts`, and proxies WebSockets to Shiny.

For a Terraform-managed copy (separate Worker named `<repo>-workbench-tf`), see `cloudflare/terraform/README.md`. The script there builds and pushes the same Dockerfile, applies the Worker, Version and deployment with the Cloudflare Terraform provider, and registers the Durable Object container application through the API.
