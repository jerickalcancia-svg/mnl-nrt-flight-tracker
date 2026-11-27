"""Seat sale monitor for Cebu Pacific, Philippine Airlines (PAL), and AirAsia PH."""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass
from typing import Sequence

import requests
from bs4 import BeautifulSoup

from src.flight_search import FlightDeal

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT_SEC = 12
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

PROMO_SOURCES: list[dict[str, str]] = [
    {
        "airline": "Cebu Pacific",
        "url": "https://www.cebupacificair.com/en-PH/pages/seat-sale",
    },
    {
        "airline": "Cebu Pacific",
        "url": "https://www.cebupacificair.com/en-PH/pages/promos",
    },
    {
        "airline": "Philippine Airlines",
        "url": "https://flights.philippineairlines.com/en-ph/seat-sale",
    },
    {
        "airline": "AirAsia PH",
        "url": "https://newsroom.airasia.com/news",
    },
]

SALE_STRONG_RE = re.compile(
    r"\b(seat\s*sale|piso\s*(sale|fare)|super\s*seat\s*fest|ceb\s*pass|"
    r"promo\s*fare|flash\s*sale|big\s*sale|free\s*seats?|low\s*fare|"
    r"all[- ]in\s*(fare|promo)|%\s*off)\b",
    re.IGNORECASE,
)
EXCLUDE_ADVISORY_RE = re.compile(
    r"\b(travel\s*advisory|delay(ed)?|cancel(led|ation)?|reschedul|disrupt|typhoon|weather)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SeatSaleAlert:
    sale_id: str
    airline: str
    title: str
    url: str
    source: str  # "promo_page" or "fare_drop"

    @staticmethod
    def make_id(airline: str, title: str, url: str) -> str:
        digest = hashlib.sha256(f"{airline}|{title}|{url}".encode("utf-8")).hexdigest()[:12]
        return f"{airline.lower().replace(' ', '_')}_{digest}"


def extract_promos_from_html(airline: str, url: str, html: str) -> list[SeatSaleAlert]:
    """Parse HTML for relevant seat sale / promo headlines."""
    soup = BeautifulSoup(html, "html.parser")
    seen_titles: set[str] = set()
    alerts: list[SeatSaleAlert] = []

    for tag in soup.find_all(["h1", "h2", "h3", "a", "title"]):
        text = " ".join(tag.get_text(" ", strip=True).split())
        if len(text) < 12 or len(text) > 180:
            continue
        if EXCLUDE_ADVISORY_RE.search(text):
            continue
        if not SALE_STRONG_RE.search(text):
            continue
        norm = text.lower()
        if norm in seen_titles:
            continue
        seen_titles.add(norm)

        href = tag.get("href") if tag.name == "a" else None
        link = url
        if href and isinstance(href, str):
            if href.startswith("http"):
                link = href
            elif href.startswith("/"):
                base = "/".join(url.split("/")[:3])
                link = f"{base}{href}"

        alerts.append(
            SeatSaleAlert(
                sale_id=SeatSaleAlert.make_id(airline, text, link),
                airline=airline,
                title=text,
                url=link,
                source="promo_page",
            )
        )
        if len(alerts) >= 3:
            break

    return alerts


def check_promo_pages(session: requests.Session | None = None) -> list[SeatSaleAlert]:
    """Fetch official Cebu Pacific, PAL, and AirAsia PH promo pages for active seat sales."""
    sess = session or requests.Session()
    found: list[SeatSaleAlert] = []
    seen_ids: set[str] = set()

    for src in PROMO_SOURCES:
        airline = src["airline"]
        url = src["url"]
        try:
            resp = sess.get(url, headers=HEADERS, timeout=REQUEST_TIMEOUT_SEC)
            if resp.status_code != 200:
                logger.info("Promo page %s returned HTTP %s (skipping)", url, resp.status_code)
                continue
            for alert in extract_promos_from_html(airline, url, resp.text):
                if alert.sale_id not in seen_ids:
                    seen_ids.add(alert.sale_id)
                    found.append(alert)
        except requests.RequestException as exc:
            logger.info("Promo page %s unreachable: %s", url, exc)

    return found


def detect_fare_seat_sales(deals: Sequence[FlightDeal]) -> list[SeatSaleAlert]:
    """Detect promo-level fares for Cebu Pacific, PAL, and AirAsia directly from search results."""
    best_by_airline: dict[str, FlightDeal] = {}
    for deal in deals:
        if not deal.is_fare_seat_sale:
            continue
        key = deal.airline_label
        if key not in best_by_airline or deal.total_php < best_by_airline[key].total_php:
            best_by_airline[key] = deal

    alerts: list[SeatSaleAlert] = []
    for airline_label, deal in best_by_airline.items():
        title = (
            f"Low base fare detected: ₱{deal.base_price_php:,} base / ₱{deal.total_php:,} w/ 20kg bags "
            f"({deal.depart_date} to {deal.return_date}, {deal.trip_days}d)"
        )
        alerts.append(
            SeatSaleAlert(
                sale_id=SeatSaleAlert.make_id(
                    airline_label,
                    f"{deal.depart_date}_{deal.return_date}_{deal.base_price_php}",
                    deal.booking_url,
                ),
                airline=airline_label,
                title=title,
                url=deal.booking_url,
                source="fare_drop",
            )
        )
    return alerts
