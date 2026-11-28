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


# Outbound (PH -> JP): 1 pc x 20kg total
# Return   (JP -> PH): 2 pcs x 20kg total (+optional upgrade of 1 bag to 30-32kg for pasalubong)
OUTBOUND_BAGS = 1
RETURN_BAGS = 2
CEB_UPGRADE_TO_32KG_PHP = 3_300  # CEB +12kg (3 x 4kg @ PHP 1,100)


def estimate_baggage_fee(
    airline_code: str,
    airline_names: list[str] | None = None,
    adults: int = ADULTS,
) -> BaggageEstimate:
    """Estimate round-trip baggage: 1x20kg outbound + 2x20kg return (pasalubong-ready)."""
    code = (airline_code or "").strip().upper()
    names = [n.strip().lower() for n in (airline_names or []) if n]
    total_bags = OUTBOUND_BAGS + RETURN_BAGS  # 3 bags total (1 out, 2 back)

    if code in AIRLINE_BAG_FEE_PER_PAX_WAY_PHP:
        per_bag = AIRLINE_BAG_FEE_PER_PAX_WAY_PHP[code]
        total = per_bag * total_bags
        if per_bag == 0:
            return BaggageEstimate(
                per_pax_per_way_php=0,
                total_round_trip_php=0,
                included_in_base=True,
                note="2×23kg/pax included (covers outbound + pasalubong return)",
            )
        extra_note = f"; +₱{CEB_UPGRADE_TO_32KG_PHP:,} if 1 bag→32kg" if code == "5J" else ""
        return BaggageEstimate(
            per_pax_per_way_php=per_bag,
            total_round_trip_php=total,
            included_in_base=False,
            note=f"1×20kg out + 2×20kg back @ ₱{per_bag:,}/bag{extra_note}",
        )

    # Try matching by airline name (handles mixed/multi-carrier itineraries)
    matched_fees: list[int] = []
    for name in names:
        for substr, fee, _label in AIRLINE_NAME_FEES_PHP:
            if substr in name:
                matched_fees.append(fee)
                break

    if matched_fees:
        per_bag = max(matched_fees)
        total = per_bag * total_bags
        if per_bag == 0:
            return BaggageEstimate(
                per_pax_per_way_php=0,
                total_round_trip_php=0,
                included_in_base=True,
                note="2×23kg/pax included",
            )
        return BaggageEstimate(
            per_pax_per_way_php=per_bag,
            total_round_trip_php=total,
            included_in_base=False,
            note=f"1×20kg out + 2×20kg back @ ₱{per_bag:,}/bag",
        )

    per_bag = DEFAULT_UNKNOWN_LCC_FEE_PER_PAX_WAY_PHP
    total = per_bag * total_bags
    return BaggageEstimate(
        per_pax_per_way_php=per_bag,
        total_round_trip_php=total,
        included_in_base=False,
        note=f"1×20kg out + 2×20kg back est. @ ₱{per_bag:,}/bag",
    )


def estimate_one_way_baggage_fee(
    airline_code: str,
    airline_names: list[str] | None = None,
    is_return: bool = False,
) -> int:
    """Estimate 1-way baggage fee: 1x20kg outbound (PH->JP) or 2x20kg return (JP->PH)."""
    est = estimate_baggage_fee(airline_code, airline_names)
    if est.included_in_base:
        return 0
    bags = RETURN_BAGS if is_return else OUTBOUND_BAGS
    return est.per_pax_per_way_php * bags
