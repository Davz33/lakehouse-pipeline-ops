from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from fetch_public_shipments import map_flight, spread


def _flight(**changes: str) -> dict[str, str]:
    flight = {
        "Dest": "ATL",
        "Origin": "MCO",
        "Reporting_Airline": "DL",
        "Flight_Number_Reporting_Airline": "1372",
        "FlightDate": "2026-09-09",
        "Cancelled": "0.00",
        "Diverted": "0.00",
        "ArrDel15": "0.00",
        "ArrDelayMinutes": "0.00",
    }
    flight.update(changes)
    return flight


def test_delay_minutes_round_up_to_hours() -> None:
    row = map_flight(_flight(ArrDel15="1.00", ArrDelayMinutes="61.00"))
    assert row == {
        "shipment_id": "DL1372-MCOATL-0909",
        "hub": "ATL",
        "status": "delayed",
        "delay_hours": "2",
        "event_date": "2026-09-09",
    }


def test_status_mapping_and_skips() -> None:
    assert map_flight(_flight())["status"] == "delivered"
    assert map_flight(_flight(Diverted="1.00"))["status"] == "in_transit"
    assert map_flight(_flight(Cancelled="1.00")) is None
    assert map_flight(_flight(Dest="JFK")) is None


def test_spread_keeps_requested_size() -> None:
    rows = [{"shipment_id": str(i)} for i in range(10)]
    assert [r["shipment_id"] for r in spread(rows, 5)] == ["0", "2", "4", "6", "8"]
