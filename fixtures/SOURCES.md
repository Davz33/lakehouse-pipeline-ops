# Fixture sources

## Upstream

- Dataset: Airline On-Time Performance (Reporting Carrier, 1987 to present), September 2026
- Publisher: US Department of Transportation, Bureau of Transportation Statistics (BTS)
- File: https://transtats.bts.gov/PREZIP/On_Time_Reporting_Carrier_On_Time_Performance_1987_present_2026_9.zip
- File date (server `Last-Modified`): 19 November 2026
- Retrieved: 24 December 2026
- SHA-256: `df860a15cf6fa004db86f9449bd17650492b10f0e3854a55acfcb517186f87b0`

## Licence

The file carries no licence tag of its own. It is compiled and published by a US federal agency, and works of the US government are not subject to copyright in the United States (17 U.S.C. 105, https://www.law.cornell.edu/uscode/text/17/105). The underlying reports are filed by the airlines under DOT reporting rules. See also https://www.usa.gov/government-copyright. Credit BTS as the source and do not suggest that DOT endorses this project.

## Mapping

These are passenger flights standing in for shipments. No parcel or freight record is involved.

| Column | Source |
| --- | --- |
| `shipment_id` | carrier, flight number, origin, destination, month and day |
| `hub` | `Dest`, limited to ATL, CLT, DEN, DFW, LAX, ORD |
| `status` | `delayed` when `ArrDel15` is 1, `in_transit` when `Diverted` is 1, else `delivered` |
| `delay_hours` | `ArrDelayMinutes` rounded up to whole hours for delayed rows, else 0 |
| `event_date` | `FlightDate` |

Cancelled flights are left out because the schema has no status for them.

## Demo subset

60 evenly spaced flights per hub per day for 18, 19, and 20 September: 1,080 rows.

The following are made up to exercise the loop and are not BTS data:

- Five bad rows at the end of `shipments.csv` (`BAD-*` ids and one blank id) and `BAD-LATE` in `late_arrivals.csv`.
- Two real rows from 18 September (ATL and ORD) are moved into `late_arrivals.csv` to act as late arrivals.
- `partition_contract.csv` expects one more ORD row on 20 September than exists, and an ATL partition on 17 September that is never landed.
- `clock.json` is set to 21 September 12:00.

## Bench sample

All 30 days at the six hubs, 140,082 rows, written to `fixtures/bench/data/fixtures/` by `scripts/fetch_public_shipments.py`. Not committed.
