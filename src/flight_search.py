"""Google Flights search and fare evaluation for MNL <-> NRT."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Iterable

from fast_flights import FlightQuery, FlightsNotFound, Passengers, create_query, get_flights

from src.baggage import BaggageEstimate, estimate_baggage_fee
from src.config import (
    ADULTS,
    CURRENCY,
    DATE_STRIDE,
    DESTINATION,
    LCC_SEAT_SALE_BASE_PHP,
    MAX_SEARCHES,
    MAX_TRIP_DAYS,
    MIN_TRIP_DAYS,
    ORIGIN,
    PAL_SEAT_SALE_BASE_PHP,
    REQUEST_DELAY_SEC,
    WINDOW_END,
    WINDOW_START,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FlightDeal:
    depart_date: date
    return_date: date
    trip_days: int
    airline_code: str
    airlines: tuple[str, ...]
    base_price_php: int
    baggage: BaggageEstimate
    total_php: int
    stops_outbound: int
    duration_outbound_min: int
    booking_url: str

    @property
    def airline_label(self) -> str:
        names = ", ".join(self.airlines) if self.airlines else self.airline_code
        return f"{names} ({self.airline_code})" if self.airline_code and self.airline_code not in names else names

    @property
    def is_fare_seat_sale(self) -> bool:
        code = self.airline_code.upper()
        names_lower = " ".join(self.airlines).lower()
        if code in {"5J", "Z2", "AK", "FD", "D7"} or "cebu pacific" in names_lower or "airasia" in names_lower:
            return self.base_price_php <= LCC_SEAT_SALE_BASE_PHP
        if code == "PR" or "philippine airlines" in names_lower:
            return self.base_price_php <= PAL_SEAT_SALE_BASE_PHP
        return False


def generate_date_pairs(
    start_date: date = WINDOW_START,
    end_date: date = WINDOW_END,
    min_days: int = MIN_TRIP_DAYS,
    max_days: int = MAX_TRIP_DAYS,
    stride: int = DATE_STRIDE,
) -> list[tuple[date, date]]:
    """Generate (depart, return) date pairs within [start_date, end_date] for min..max trip days."""
    pairs: list[tuple[date, date]] = []
    current = start_date
    while current <= end_date:
        for days in range(min_days, max_days + 1):
            ret = current + timedelta(days=days)
            if ret <= end_date:
                pairs.append((current, ret))
        current += timedelta(days=max(1, stride))
    return pairs


def search_flights_for_dates(depart: date, ret: date, retries: int = 1) -> list[FlightDeal]:
    """Query Google Flights for a single round-trip date pair and return priced FlightDeals."""
    query = create_query(
        flights=[
            FlightQuery(date=depart.isoformat(), from_airport=ORIGIN, to_airport=DESTINATION),
            FlightQuery(date=ret.isoformat(), from_airport=DESTINATION, to_airport=ORIGIN),
        ],
        trip="round-trip",
        passengers=Passengers(adults=ADULTS),
        currency=CURRENCY,
    )
    booking_url = query.url()
    trip_days = (ret - depart).days

    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            results = get_flights(query)
            deals: list[FlightDeal] = []
            for item in results:
                if not item.price or item.price <= 0:
                    continue
                airlines = tuple(item.airlines or [])
                code = (item.type or "").strip().upper()
                bag = estimate_baggage_fee(code, list(airlines), adults=ADULTS)
                total = int(item.price) + bag.total_round_trip_php
                segments = list(item.flights or [])
                stops_outbound = max(0, len(segments) - 1) if segments else 0
                duration_out = sum(s.duration or 0 for s in segments)
                deals.append(
                    FlightDeal(
                        depart_date=depart,
                        return_date=ret,
                        trip_days=trip_days,
                        airline_code=code,
                        airlines=airlines,
                        base_price_php=int(item.price),
                        baggage=bag,
                        total_php=total,
                        stops_outbound=stops_outbound,
                        duration_outbound_min=duration_out,
                        booking_url=booking_url,
                    )
                )
            return deals
        except FlightsNotFound:
            logger.debug("No flights found for %s -> %s", depart, ret)
            return []
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))

    logger.warning("Failed to fetch %s -> %s: %s", depart, ret, last_exc)
    return []


def scan_date_pairs(
    pairs: Iterable[tuple[date, date]],
    max_searches: int = MAX_SEARCHES,
    delay_sec: float = REQUEST_DELAY_SEC,
) -> tuple[list[FlightDeal], int]:
    """Scan date pairs and return (all_deals_sorted, queries_executed)."""
    all_deals: list[FlightDeal] = []
    executed = 0

    for depart, ret in pairs:
        if max_searches > 0 and executed >= max_searches:
            break
        deals = search_flights_for_dates(depart, ret)
        all_deals.extend(deals)
        executed += 1
        if delay_sec > 0:
            time.sleep(delay_sec)

    all_deals.sort(key=lambda d: (d.total_php, d.depart_date, d.trip_days))
    return all_deals, executed
