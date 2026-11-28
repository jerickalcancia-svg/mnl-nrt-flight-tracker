"""CLI entrypoint for the MNL-NRT flight price & seat sale tracker."""

from __future__ import annotations

import argparse
import logging
from datetime import datetime, timezone

from src.config import DATE_STRIDE, MAX_SEARCHES, ONE_WAY_THRESHOLD_PHP, PRICE_THRESHOLD_PHP
from src.flight_search import generate_date_pairs, generate_single_dates, scan_date_pairs, scan_one_way_dates
from src.seat_sale_monitor import check_promo_pages, detect_fare_seat_sales
from src.state import AlertState
from src.telegram_notifier import format_alert_message, send_telegram_message

logger = logging.getLogger(__name__)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Track MNL-NRT round-trip & 1-way flights & seat sales.")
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
    logger.info("Scanning %d round-trip combinations (stride=%d, max_searches=%d)...", len(pairs), args.stride, args.max_searches)

    deals, executed = scan_date_pairs(pairs, max_searches=args.max_searches)
    logger.info("Executed %d RT queries, collected %d priced itineraries.", executed, len(deals))

    single_dates = generate_single_dates(stride=args.stride)
    one_way_deals, ow_executed = scan_one_way_dates(single_dates, max_searches=args.max_searches)
    logger.info("Executed %d 1-way queries, collected %d priced 1-way options.", ow_executed, len(one_way_deals))

    best_overall = deals[0] if deals else None
    best_one_way = one_way_deals[0] if one_way_deals else None
    if best_overall:
        logger.info(
            "Best RT overall: ₱%s total (base ₱%s + bags ₱%s) on %s (%s -> %s, %dd)",
            f"{best_overall.total_php:,}",
            f"{best_overall.base_price_php:,}",
            f"{best_overall.baggage.total_round_trip_php:,}",
            best_overall.airline_label,
            best_overall.depart_date,
            best_overall.return_date,
            best_overall.trip_days,
        )

    under_threshold = [d for d in deals if d.total_php < PRICE_THRESHOLD_PHP]
    cheap_one_way = [ow for ow in one_way_deals if ow.total_php < ONE_WAY_THRESHOLD_PHP]
    logger.info(
        "Found %d RT under ₱%s and %d 1-way under ₱%s.",
        len(under_threshold),
        f"{PRICE_THRESHOLD_PHP:,}",
        len(cheap_one_way),
        f"{ONE_WAY_THRESHOLD_PHP:,}",
    )

    promo_sales = check_promo_pages()
    fare_sales = detect_fare_seat_sales(deals)
    all_sales = promo_sales + fare_sales
    logger.info("Detected %d seat sale alerts (%d promo page, %d fare drop).", len(all_sales), len(promo_sales), len(fare_sales))

    state = AlertState.load()
    now = datetime.now(timezone.utc)

    if args.no_dedup:
        deals_to_alert = under_threshold
        ow_to_alert = cheap_one_way
        sales_to_alert = all_sales
    else:
        deals_to_alert = [d for d in under_threshold if state.should_alert_deal(d, now=now)]
        ow_to_alert = [ow for ow in cheap_one_way if state.should_alert_one_way(ow, now=now)]
        sales_to_alert = [s for s in all_sales if state.should_alert_sale(s, now=now)]

    if not deals_to_alert and not ow_to_alert and not sales_to_alert:
        if not best_overall and not best_one_way:
            logger.info("No flights or alerts to send.")
            return 0
        # Send cheapest-right-now update (deduplicated via best_overall if present)
        if not args.no_dedup and best_overall and not state.should_alert_deal(best_overall, now=now):
            logger.info("Cheapest overall already reported recently; skipping duplicate.")
            return 0

    message = format_alert_message(
        deals_to_alert,
        sales_to_alert,
        best_overall=best_overall,
        one_way_deals=ow_to_alert,
        best_one_way=best_one_way,
    )
    sent = send_telegram_message(message, dry_run=args.dry_run)

    if not args.dry_run and sent:
        for d in deals_to_alert:
            state.mark_deal_alerted(d, now=now)
        for ow in ow_to_alert:
            state.mark_one_way_alerted(ow, now=now)
        for s in sales_to_alert:
            state.mark_sale_alerted(s, now=now)
        if not deals_to_alert and best_overall:
            state.mark_deal_alerted(best_overall, now=now)
        state.save()
        logger.info("Alert sent to Telegram and state saved.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
