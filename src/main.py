"""CLI entrypoint for the MNL-NRT flight price & seat sale tracker."""

from __future__ import annotations

import argparse
import logging
from datetime import datetime, timezone

from src.config import DATE_STRIDE, MAX_SEARCHES, PRICE_THRESHOLD_PHP
from src.flight_search import generate_date_pairs, scan_date_pairs
from src.seat_sale_monitor import check_promo_pages, detect_fare_seat_sales
from src.state import AlertState
from src.telegram_notifier import format_alert_message, send_telegram_message

logger = logging.getLogger(__name__)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Track MNL-NRT round-trip flights & seat sales.")
    parser.add_argument("--dry-run", action="store_true", help="Do not send Telegram messages or persist state.")
    parser.add_argument("--max-searches", type=int, default=MAX_SEARCHES, help="Max Google Flights queries (0 = all).")
    parser.add_argument("--stride", type=int, default=DATE_STRIDE, help="Day stride across departure dates.")
    parser.add_argument("--no-dedup", action="store_true", help="Ignore alert cooldowns and alert on all matches.")
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    pairs = generate_date_pairs(stride=args.stride)
    logger.info("Scanning %d date combinations (stride=%d, max_searches=%d)...", len(pairs), args.stride, args.max_searches)

    deals, executed = scan_date_pairs(pairs, max_searches=args.max_searches)
    logger.info("Executed %d queries, collected %d priced itineraries.", executed, len(deals))

    best_overall = deals[0] if deals else None
    if best_overall:
        logger.info(
            "Best overall: ₱%s total (base ₱%s + bags ₱%s) on %s (%s -> %s, %dd)",
            f"{best_overall.total_php:,}",
            f"{best_overall.base_price_php:,}",
            f"{best_overall.baggage.total_round_trip_php:,}",
            best_overall.airline_label,
            best_overall.depart_date,
            best_overall.return_date,
            best_overall.trip_days,
        )

    under_threshold = [d for d in deals if d.total_php < PRICE_THRESHOLD_PHP]
    logger.info("Found %d itineraries strictly under ₱%s total.", len(under_threshold), f"{PRICE_THRESHOLD_PHP:,}")

    promo_sales = check_promo_pages()
    fare_sales = detect_fare_seat_sales(deals)
    all_sales = promo_sales + fare_sales
    logger.info("Detected %d seat sale alerts (%d promo page, %d fare drop).", len(all_sales), len(promo_sales), len(fare_sales))

    state = AlertState.load()
    now = datetime.now(timezone.utc)

    if args.no_dedup:
        deals_to_alert = under_threshold
        sales_to_alert = all_sales
    else:
        deals_to_alert = [d for d in under_threshold if state.should_alert_deal(d, now=now)]
        sales_to_alert = [s for s in all_sales if state.should_alert_sale(s, now=now)]

    if not deals_to_alert and not sales_to_alert:
        logger.info("No new alerts to send (threshold: < ₱%s total or active seat sale).", f"{PRICE_THRESHOLD_PHP:,}")
        return 0

    message = format_alert_message(deals_to_alert, sales_to_alert, best_overall=best_overall)
    sent = send_telegram_message(message, dry_run=args.dry_run)

    if not args.dry_run and sent:
        for d in deals_to_alert:
            state.mark_deal_alerted(d, now=now)
        for s in sales_to_alert:
            state.mark_sale_alerted(s, now=now)
        state.save()
        logger.info("Alert sent to Telegram and state saved.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
