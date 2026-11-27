"""20kg checked baggage fee model for MNL-NRT airlines (in PHP)."""

from __future__ import annotations

from dataclasses import dataclass

from src.config import ADULTS

# Fees below are per adult, per way (one direction) for 20kg checked baggage on MNL <-> NRT.
# Round-trip for 2 adults = 4 bag-legs (2 adults * 2 ways).
AIRLINE_BAG_FEE_PER_PAX_WAY_PHP: dict[str, int] = {
    # Low-cost carriers (Google Flights base fare excludes checked baggage)
    "5J": 2_000,   # Cebu Pacific: PHP 2,000 per 20kg prepaid short-haul intl each way
    "Z2": 2_100,   # Philippines AirAsia: ~PHP 2,100 per 20kg each way
    "AK": 2_100,   # AirAsia
    "FD": 2_100,   # Thai AirAsia
    "D7": 2_100,   # AirAsia X
    "GK": 2_400,   # Jetstar Japan: ~PHP 2,400 per 20kg each way
    "JQ": 2_400,   # Jetstar Airways
    "3K": 2_400,   # Jetstar Asia
    "ZG": 2_500,   # ZIPAIR Tokyo: ~PHP 2,500 per 20kg each way
    # Full-service carriers (checked baggage included in standard Economy fare)
    "PR": 0,       # Philippine Airlines: 2x23kg Free Baggage Allowance on MNL-NRT
    "NH": 0,       # ANA
    "JL": 0,       # Japan Airlines
    "KE": 0,       # Korean Air
    "OZ": 0,       # Asiana Airlines
    "BR": 0,       # EVA Air
    "CI": 0,       # China Airlines
    "CX": 0,       # Cathay Pacific
    "SQ": 0,       # Singapore Airlines
    "VN": 0,       # Vietnam Airlines
}

# Fallback name matching when IATA code is missing or 'multi'
AIRLINE_NAME_FEES_PHP: list[tuple[str, int, str]] = [
    ("cebu pacific", 2_000, "Cebu Pacific (5J)"),
    ("airasia", 2_100, "AirAsia PH (Z2)"),
    ("jetstar", 2_400, "Jetstar Japan (GK)"),
    ("zipair", 2_500, "ZIPAIR (ZG)"),
    ("philippine airlines", 0, "Philippine Airlines (PR)"),
    ("ana", 0, "ANA (NH)"),
    ("all nippon", 0, "ANA (NH)"),
    ("japan airlines", 0, "Japan Airlines (JL)"),
    ("jal", 0, "Japan Airlines (JL)"),
    ("korean air", 0, "Korean Air (KE)"),
    ("asiana", 0, "Asiana Airlines (OZ)"),
    ("eva air", 0, "EVA Air (BR)"),
    ("china airlines", 0, "China Airlines (CI)"),
    ("cathay pacific", 0, "Cathay Pacific (CX)"),
    ("singapore airlines", 0, "Singapore Airlines (SQ)"),
]

DEFAULT_UNKNOWN_LCC_FEE_PER_PAX_WAY_PHP = 2_200


@dataclass(frozen=True)
class BaggageEstimate:
    per_pax_per_way_php: int
    total_round_trip_php: int
    included_in_base: bool
    note: str


def estimate_baggage_fee(
    airline_code: str,
    airline_names: list[str] | None = None,
    adults: int = ADULTS,
) -> BaggageEstimate:
    """Estimate total 20kg checked baggage fee for `adults` round-trip (2 ways)."""
    code = (airline_code or "").strip().upper()
    names = [n.strip().lower() for n in (airline_names or []) if n]
    ways = 2

    if code in AIRLINE_BAG_FEE_PER_PAX_WAY_PHP:
        per_way = AIRLINE_BAG_FEE_PER_PAX_WAY_PHP[code]
        total = per_way * adults * ways
        if per_way == 0:
            return BaggageEstimate(
                per_pax_per_way_php=0,
                total_round_trip_php=0,
                included_in_base=True,
                note="20kg+ checked bag included",
            )
        return BaggageEstimate(
            per_pax_per_way_php=per_way,
            total_round_trip_php=total,
            included_in_base=False,
            note=f"+₱{per_way:,}/pax/way × {adults} adults × 2 ways",
        )

    # Try matching by airline name (handles mixed/multi-carrier itineraries)
    matched_fees: list[int] = []
    for name in names:
        for substr, fee, _label in AIRLINE_NAME_FEES_PHP:
            if substr in name:
                matched_fees.append(fee)
                break

    if matched_fees:
        # Use max fee conservatively if mixed carriers
        per_way = max(matched_fees)
        total = per_way * adults * ways
        if per_way == 0:
            return BaggageEstimate(
                per_pax_per_way_php=0,
                total_round_trip_php=0,
                included_in_base=True,
                note="20kg+ checked bag included",
            )
        return BaggageEstimate(
            per_pax_per_way_php=per_way,
            total_round_trip_php=total,
            included_in_base=False,
            note=f"+₱{per_way:,}/pax/way × {adults} adults × 2 ways",
        )

    # Unknown carrier fallback
    per_way = DEFAULT_UNKNOWN_LCC_FEE_PER_PAX_WAY_PHP
    total = per_way * adults * ways
    return BaggageEstimate(
        per_pax_per_way_php=per_way,
        total_round_trip_php=total,
        included_in_base=False,
        note=f"+₱{per_way:,}/pax/way est. × {adults} adults × 2 ways",
    )
