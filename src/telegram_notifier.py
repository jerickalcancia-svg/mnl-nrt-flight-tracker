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


def _format_deal_line(idx: int, deal: FlightDeal) -> str:
    stops = "Nonstop" if deal.stops_outbound == 0 else f"{deal.stops_outbound} stop"
    airline = html.escape(deal.airline_label)
    bag_note = html.escape(deal.baggage.note)
    url = html.escape(deal.booking_url, quote=True)
    return (
        f"{idx}. <b>₱{deal.total_php:,}</b> — {deal.depart_date} → {deal.return_date} ({deal.trip_days}d)\n"
        f"   • {airline} ({stops})\n"
        f"   • Fare+Fuel: ₱{deal.base_price_php:,} | Bags: ₱{deal.baggage.total_round_trip_php:,} ({bag_note})\n"
        f"   • <a href=\"{url}\">View on Google Flights</a>"
    )


def format_alert_message(
    cheap_deals: Sequence[FlightDeal],
    seat_sales: Sequence[SeatSaleAlert],
    best_overall: FlightDeal | None = None,
    one_way_deals: Sequence[OneWayDeal] = (),
    max_deals_shown: int = 8,
) -> str:
    """Build an HTML-formatted Telegram message summarizing deals, 1-way fares, and seat sales."""
    lines: list[str] = [
        "<b>✈️ MNL ⇄ NRT Flight Tracker Alert</b>",
        (
            f"<i>{ADULTS} Adults • {BAGGAGE_KG_PER_PAX}kg bag each both ways • "
            "Jan 15–Feb 28, 2027 (8d / 7 nights)</i>"
        ),
        "<i>Includes fuel surcharge &amp; bags • Excludes airport travel tax</i>",
        "",
    ]

    super_deals = [d for d in cheap_deals if d.total_php < SUPER_DEAL_THRESHOLD_PHP]
    regular_deals = [d for d in cheap_deals if d.total_php >= SUPER_DEAL_THRESHOLD_PHP]

    if super_deals:
        lines.append(f"<b>🚨 SUPER DEAL — Under ₱{SUPER_DEAL_THRESHOLD_PHP:,} ({len(super_deals)} found):</b>")
        for idx, deal in enumerate(super_deals[:max_deals_shown], start=1):
            lines.append(_format_deal_line(idx, deal))
        if len(super_deals) > max_deals_shown:
            lines.append(f"<i>…and {len(super_deals) - max_deals_shown} more under ₱{SUPER_DEAL_THRESHOLD_PHP:,}.</i>")
        lines.append("")

    if regular_deals:
        lines.append(
            f"<b>🔥 Under ₱{PRICE_THRESHOLD_PHP:,} Total ({len(regular_deals)} found):</b>"
        )
        for idx, deal in enumerate(regular_deals[:max_deals_shown], start=1):
            lines.append(_format_deal_line(idx, deal))
        if len(regular_deals) > max_deals_shown:
            lines.append(f"<i>…and {len(regular_deals) - max_deals_shown} more under ₱{PRICE_THRESHOLD_PHP:,}.</i>")
        lines.append("")

    if one_way_deals:
        lines.append(f"<b>🎫 Cheap 1-Way Deals — Under ₱{ONE_WAY_THRESHOLD_PHP:,} ({len(one_way_deals)} found):</b>")
        for idx, ow in enumerate(one_way_deals[:max_deals_shown], start=1):
            stops = "Nonstop" if ow.stops == 0 else f"{ow.stops} stop"
            url = html.escape(ow.booking_url, quote=True)
            lines.append(
                f"{idx}. <b>₱{ow.total_php:,}</b> — {ow.from_airport} → {ow.to_airport} on {ow.flight_date}\n"
                f"   • {html.escape(ow.airline_label)} ({stops}) | Base: ₱{ow.base_price_php:,} + Bag: ₱{ow.bag_fee_php:,}\n"
                f"   • <a href=\"{url}\">View 1-Way</a>"
            )
        lines.append("")

    if seat_sales:
        lines.append(f"<b>🏷️ Seat Sale Alerts ({len(seat_sales)}):</b>")
        for sale in seat_sales[:8]:
            airline = html.escape(sale.airline)
            title = html.escape(sale.title)
            url = html.escape(sale.url, quote=True)
            lines.append(f"• <b>{airline}</b>: {title} (<a href=\"{url}\">Link</a>)")
        lines.append("")

    if best_overall and not cheap_deals:
        stops = "Nonstop" if best_overall.stops_outbound == 0 else f"{best_overall.stops_outbound} stop"
        lines.append(
            f"<b>📊 Best Overall Right Now:</b> ₱{best_overall.total_php:,} "
            f"({html.escape(best_overall.airline_label)}, {stops}, "
            f"{best_overall.depart_date} → {best_overall.return_date})"
        )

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
