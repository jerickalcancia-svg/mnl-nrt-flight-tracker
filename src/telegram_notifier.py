"""Telegram Bot API notifier for MNL-NRT flight & seat sale alerts."""

from __future__ import annotations

import html
import logging
import os
from typing import Sequence

import requests

from src.config import ADULTS, BAGGAGE_KG_PER_PAX, ONE_WAY_THRESHOLD_PHP, PRICE_THRESHOLD_PHP, SUPER_DEAL_THRESHOLD_PHP
from src.flight_search import FlightDeal, OneWayDeal
from src.seat_sale_monitor import SeatSaleAlert

logger = logging.getLogger(__name__)

TELEGRAM_API_TEMPLATE = "https://api.telegram.org/bot{token}/sendMessage"
MAX_MESSAGE_LEN = 3900


def _ceb_round_trip_url(origin: str, dest: str, depart: str, ret: str, adults: int) -> str:
    return (
        f"https://www.cebupacificair.com/en-PH/booking/select-flight"
        f"?o1={origin}&d1={dest}&dd1={depart}&o2={dest}&d2={origin}&dd2={ret}&adt={adults}&chd=0&inf=0"
    )


def _ceb_one_way_url(origin: str, dest: str, flight_date: str, adults: int) -> str:
    return (
        f"https://www.cebupacificair.com/en-PH/booking/select-flight"
        f"?o1={origin}&d1={dest}&dd1={flight_date}&adt={adults}&chd=0&inf=0"
    )


def _cheapflights_round_trip_url(origin: str, dest: str, depart: str, ret: str, adults: int) -> str:
    return (
        f"https://www.cheapflights.com.ph/flight-search/"
        f"{origin}-{dest}/{depart}/{ret}/{adults}adults?fs=stops=0&sort=price_a"
    )


def _cheapflights_one_way_url(origin: str, dest: str, flight_date: str, adults: int) -> str:
    return (
        f"https://www.cheapflights.com.ph/flight-search/"
        f"{origin}-{dest}/{flight_date}/{adults}adults?fs=stops=0&sort=price_a"
    )


def _fmt_date(d) -> str:
    return d.strftime("%b %-d")


def _fmt_date_year(d) -> str:
    return d.strftime("%b %-d, %Y")


def _format_deal_line(idx: int, deal: FlightDeal, include_ceb_link: bool = True) -> str:
    stops = "Nonstop" if deal.stops_outbound == 0 else f"{deal.stops_outbound} stop"
    airline = html.escape(deal.airline_label)
    bag_note = html.escape(deal.baggage.note)
    gf_url = html.escape(deal.booking_url, quote=True)
    cf_url = html.escape(
        _cheapflights_round_trip_url(
            deal.origin, deal.destination, deal.depart_date.isoformat(), deal.return_date.isoformat(), ADULTS
        ),
        quote=True,
    )
    links = f"<a href=\"{gf_url}\">Google Flights</a> | <a href=\"{cf_url}\">Cheapflights</a>"
    names_lower = " ".join(deal.airlines).lower()
    if include_ceb_link:
        if deal.airline_code.upper() == "5J" or "cebu pacific" in names_lower:
            ceb_url = html.escape(
                _ceb_round_trip_url(
                    deal.origin, deal.destination, deal.depart_date.isoformat(), deal.return_date.isoformat(), ADULTS
                ),
                quote=True,
            )
            links = f"<a href=\"{ceb_url}\">Book on Cebu Pacific</a> | {links}"
        elif deal.airline_code.upper() == "PR" or "philippine airlines" in names_lower:
            links = f"<a href=\"https://www.philippineairlines.com/en/ph/home\">Book on PAL</a> | {links}"
    return (
        f"<b>{idx}. ₱{deal.total_php:,}</b>\n"
        f"📍 {deal.origin} ⇄ {deal.destination} • {airline} • {stops}\n"
        f"📅 {_fmt_date(deal.depart_date)} → {_fmt_date_year(deal.return_date)} ({deal.trip_days + 1}d / {deal.trip_days}N)\n"
        f"🧾 Fare+Fuel: ₱{deal.base_price_php:,} + Bags: ₱{deal.baggage.total_round_trip_php:,}\n"
        f"   <i>({bag_note})</i>\n"
        f"🔗 {links}"
    )


def format_alert_message(
    cheap_deals: Sequence[FlightDeal],
    seat_sales: Sequence[SeatSaleAlert],
    best_overall: FlightDeal | None = None,
    one_way_deals: Sequence[OneWayDeal] = (),
    best_one_way: OneWayDeal | None = None,
    max_deals_shown: int = 8,
) -> str:
    """Build an HTML-formatted Telegram message summarizing deals, 1-way fares, and seat sales."""
    lines: list[str] = [
        "<b>✈️ PH (MNL/CRK) ⇄ Narita (NRT) Tracker</b>",
        f"<i>{ADULTS} Adults • Direct flights only • 1×20kg Out + 2×20kg Back • 6–10d (5–9N)</i>",
        "<i>Includes fuel surcharge &amp; bags • Excl. airport travel tax</i>",
        "",
    ]

    super_deals = [d for d in cheap_deals if d.total_php < SUPER_DEAL_THRESHOLD_PHP]
    regular_deals = [d for d in cheap_deals if d.total_php >= SUPER_DEAL_THRESHOLD_PHP]

    if super_deals:
        lines.append(f"<b>🚨 SUPER DEAL — Under ₱{SUPER_DEAL_THRESHOLD_PHP:,} ({len(super_deals)})</b>")
        lines.append("")
        for idx, deal in enumerate(super_deals[:max_deals_shown], start=1):
            lines.append(_format_deal_line(idx, deal, include_ceb_link=True))
            lines.append("")
        if len(super_deals) > max_deals_shown:
            lines.append(f"<i>…and {len(super_deals) - max_deals_shown} more under ₱{SUPER_DEAL_THRESHOLD_PHP:,}.</i>")
            lines.append("")

    if regular_deals:
        lines.append(f"<b>🔥 Under ₱{PRICE_THRESHOLD_PHP:,} Total ({len(regular_deals)})</b>")
        lines.append("")
        for idx, deal in enumerate(regular_deals[:max_deals_shown], start=1):
            lines.append(_format_deal_line(idx, deal, include_ceb_link=True))
            lines.append("")
        if len(regular_deals) > max_deals_shown:
            lines.append(f"<i>…and {len(regular_deals) - max_deals_shown} more under ₱{PRICE_THRESHOLD_PHP:,}.</i>")
            lines.append("")

    if one_way_deals:
        lines.append(f"<b>🎫 Cheap 1-Way — Under ₱{ONE_WAY_THRESHOLD_PHP:,} ({len(one_way_deals)})</b>")
        lines.append("")
        for idx, ow in enumerate(one_way_deals[:max_deals_shown], start=1):
            stops = "Nonstop" if ow.stops == 0 else f"{ow.stops} stop"
            gf_url = html.escape(ow.booking_url, quote=True)
            cf_url = html.escape(
                _cheapflights_one_way_url(ow.from_airport, ow.to_airport, ow.flight_date.isoformat(), ADULTS),
                quote=True,
            )
            links = f"<a href=\"{gf_url}\">Google Flights</a> | <a href=\"{cf_url}\">Cheapflights</a>"
            if ow.airline_code.upper() == "5J" or "cebu pacific" in " ".join(ow.airlines).lower():
                ceb_url = html.escape(
                    _ceb_one_way_url(ow.from_airport, ow.to_airport, ow.flight_date.isoformat(), ADULTS),
                    quote=True,
                )
                links = f"<a href=\"{ceb_url}\">Book on Cebu Pacific</a> | {links}"
            lines.append(
                f"<b>{idx}. ₱{ow.total_php:,}</b>\n"
                f"📍 {ow.from_airport} → {ow.to_airport} • {html.escape(ow.airline_label)} • {stops}\n"
                f"📅 {_fmt_date_year(ow.flight_date)}\n"
                f"🧾 Base: ₱{ow.base_price_php:,} + Bag: ₱{ow.bag_fee_php:,}\n"
                f"🔗 {links}\n"
            )

    if seat_sales:
        lines.append(f"<b>🏷️ Seat Sale Alerts ({len(seat_sales)})</b>")
        for sale in seat_sales[:8]:
            airline = html.escape(sale.airline)
            title = html.escape(sale.title)
            url = html.escape(sale.url, quote=True)
            lines.append(f"• <b>{airline}</b>: {title} (<a href=\"{url}\">Link</a>)")
        lines.append("")

    if not cheap_deals and best_overall:
        stops = "Nonstop" if best_overall.stops_outbound == 0 else f"{best_overall.stops_outbound} stop"
        cf_rt_url = html.escape(
            _cheapflights_round_trip_url(
                best_overall.origin,
                best_overall.destination,
                best_overall.depart_date.isoformat(),
                best_overall.return_date.isoformat(),
                ADULTS,
            ),
            quote=True,
        )
        lines.extend([
            f"<b>📊 No RT under ₱{PRICE_THRESHOLD_PHP:,} yet</b>",
            "",
            "<b>Cheapest Round-Trip:</b>",
            f"💰 <b>₱{best_overall.total_php:,}</b>",
            f"📍 {best_overall.origin} ⇄ {best_overall.destination} • {html.escape(best_overall.airline_label)} • {stops}",
            f"📅 {_fmt_date(best_overall.depart_date)} → {_fmt_date_year(best_overall.return_date)} ({best_overall.trip_days + 1}d / {best_overall.trip_days}N)",
            f"🧾 Fare+Fuel: ₱{best_overall.base_price_php:,} + Bags: ₱{best_overall.baggage.total_round_trip_php:,}",
            f"🔗 <a href=\"{cf_rt_url}\">Compare on Cheapflights</a>",
        ])
    if not one_way_deals and best_one_way and not cheap_deals:
        stops_ow = "Nonstop" if best_one_way.stops == 0 else f"{best_one_way.stops} stop"
        cf_ow_url = html.escape(
            _cheapflights_one_way_url(
                best_one_way.from_airport,
                best_one_way.to_airport,
                best_one_way.flight_date.isoformat(),
                ADULTS,
            ),
            quote=True,
        )
        lines.extend([
            "",
            "<b>Cheapest 1-Way:</b>",
            f"🎫 <b>₱{best_one_way.total_php:,}</b>",
            f"📍 {best_one_way.from_airport} → {best_one_way.to_airport} • {html.escape(best_one_way.airline_label)} • {stops_ow}",
            f"📅 {_fmt_date_year(best_one_way.flight_date)}",
            f"🧾 Base: ₱{best_one_way.base_price_php:,} + Bag: ₱{best_one_way.bag_fee_php:,}",
            f"🔗 <a href=\"{cf_ow_url}\">Compare on Cheapflights</a>",
        ])

    return "\n".join(lines).strip()


def _split_message(text: str, limit: int = MAX_MESSAGE_LEN) -> list[str]:
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0
    for line in text.splitlines(keepends=True):
        if current_len + len(line) > limit and current:
            chunks.append("".join(current).strip())
            current = [line]
            current_len = len(line)
        else:
            current.append(line)
            current_len += len(line)
    if current:
        chunks.append("".join(current).strip())
    return chunks


def send_telegram_message(
    text: str,
    bot_token: str | None = None,
    chat_id: str | None = None,
    dry_run: bool = False,
) -> bool:
    """Send an HTML message via Telegram Bot API to one or more comma-separated chat IDs."""
    token = (bot_token or os.getenv("TELEGRAM_BOT_TOKEN", "")).strip()
    raw_cids = (chat_id or os.getenv("TELEGRAM_CHAT_ID", "")).strip()
    chat_ids = [c.strip() for c in raw_cids.split(",") if c.strip()]

    if dry_run or not token or not chat_ids:
        if not dry_run:
            logger.warning("TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID not set; printing message instead.")
        print(text)
        return False

    endpoint = TELEGRAM_API_TEMPLATE.format(token=token)
    chunks = _split_message(text)
    sent_any = False

    for cid in chat_ids:
        try:
            for chunk in chunks:
                resp = requests.post(
                    endpoint,
                    json={
                        "chat_id": cid,
                        "text": chunk,
                        "parse_mode": "HTML",
                        "disable_web_page_preview": True,
                    },
                    timeout=15,
                )
                resp.raise_for_status()
            sent_any = True
        except requests.RequestException as exc:
            logger.error("Failed to send Telegram message to chat_id=%s: %s", cid, exc)

    return sent_any
