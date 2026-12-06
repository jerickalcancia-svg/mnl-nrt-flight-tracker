"""Unit tests for the MNL-NRT flight tracker."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from src.baggage import estimate_baggage_fee
from src.flight_search import FlightDeal, generate_date_pairs, generate_route_pairs
from src.seat_sale_monitor import SeatSaleAlert, detect_fare_seat_sales, extract_promos_from_html
from src.state import AlertState
from src.telegram_notifier import format_alert_message


def test_generate_route_pairs() -> None:
    from src.config import MAX_STOPS

    assert MAX_STOPS == 0
    routes = generate_route_pairs()
    assert routes == [
        ("MNL", "NRT"),
        ("CRK", "NRT"),
    ]


def test_baggage_fees_for_target_airlines() -> None:
    from src.baggage import estimate_one_way_baggage_fee

    ceb = estimate_baggage_fee("5J", ["Cebu Pacific"], adults=2)
    assert ceb.total_round_trip_php == 6_000  # 1x20kg out (2k) + 2x20kg back (4k)
    assert not ceb.included_in_base
    assert estimate_one_way_baggage_fee("5J", ["Cebu Pacific"], is_return=False) == 2_000
    assert estimate_one_way_baggage_fee("5J", ["Cebu Pacific"], is_return=True) == 4_000

    airasia = estimate_baggage_fee("Z2", ["Philippines AirAsia"], adults=2)
    assert airasia.total_round_trip_php == 6_300  # 2100 * 3 bags

    jetstar = estimate_baggage_fee("GK", ["Jetstar"], adults=2)
    assert jetstar.total_round_trip_php == 7_200  # 2400 * 3 bags

    pal = estimate_baggage_fee("PR", ["Philippine Airlines"], adults=2)
    assert pal.total_round_trip_php == 0
    assert pal.included_in_base


def test_baggage_name_fallback() -> None:
    ceb = estimate_baggage_fee("", ["Cebu Pacific"], adults=2)
    assert ceb.total_round_trip_php == 6_000


def test_generate_date_pairs_window_and_durations() -> None:
    pairs = generate_date_pairs()
    assert len(pairs) > 0
    for dep, ret in pairs:
        assert date(2027, 1, 15) <= dep <= date(2027, 2, 28)
        assert date(2027, 1, 15) <= ret <= date(2027, 2, 28)
        assert 5 <= (ret - dep).days <= 9  # 6–10 calendar days inclusive of flight days


def test_seat_sale_html_extraction_and_fare_detection() -> None:
    html = """
    <html><body>
      <h2>Cebu Pacific Piso Sale to Japan &amp; Tokyo Narita!</h2>
      <a href="/en-PH/promos/japan-sale">Fly to Narita from PHP 88 base fare</a>
      <a href="/about">About Us</a>
    </body></html>
    """
    promos = extract_promos_from_html("Cebu Pacific", "https://www.cebupacificair.com/en-PH/pages/seat-sale", html)
    assert len(promos) >= 1
    assert any("Piso Sale" in p.title or "Narita" in p.title for p in promos)

    deal = FlightDeal(
        depart_date=date(2027, 1, 20),
        return_date=date(2027, 1, 29),
        trip_days=9,
        airline_code="5J",
        airlines=("Cebu Pacific",),
        base_price_php=11_500,
        baggage=estimate_baggage_fee("5J", ["Cebu Pacific"]),
        total_php=19_500,
        stops_outbound=0,
        duration_outbound_min=265,
        booking_url="https://www.google.com/travel/flights",
    )
    assert deal.is_fare_seat_sale
    fare_sales = detect_fare_seat_sales([deal])
    assert len(fare_sales) == 1
    assert "19,500" in fare_sales[0].title


def test_alert_state_dedup_and_price_drop(tmp_path) -> None:
    state_file = tmp_path / "state.json"
    state = AlertState()
    deal = FlightDeal(
        depart_date=date(2027, 2, 1),
        return_date=date(2027, 2, 10),
        trip_days=9,
        airline_code="5J",
        airlines=("Cebu Pacific",),
        base_price_php=20_000,
        baggage=estimate_baggage_fee("5J", ["Cebu Pacific"]),
        total_php=28_000,
        stops_outbound=0,
        duration_outbound_min=265,
        booking_url="https://www.google.com/travel/flights",
    )
    now = datetime(2027, 1, 1, 0, 0, tzinfo=timezone.utc)
    assert state.should_alert_deal(deal, now=now)
    state.mark_deal_alerted(deal, now=now)

    # Same price 6 hours later -> should not alert
    assert not state.should_alert_deal(deal, now=now + timedelta(hours=6))

    # Price drops by 600 PHP -> should re-alert
    cheaper = FlightDeal(**{**deal.__dict__, "total_php": 27_400})
    assert state.should_alert_deal(cheaper, now=now + timedelta(hours=6))

    # After 24h cooldown -> should alert again
    assert state.should_alert_deal(deal, now=now + timedelta(hours=25))

    sale = SeatSaleAlert(
        sale_id="ceb_123",
        airline="Cebu Pacific",
        title="Piso Sale",
        url="https://www.cebupacificair.com",
        source="promo_page",
    )
    assert state.should_alert_sale(sale, now=now)
    state.mark_sale_alerted(sale, now=now)
    assert not state.should_alert_sale(sale, now=now + timedelta(hours=6))

    state.save(state_file)
    reloaded = AlertState.load(state_file)
    assert not reloaded.should_alert_sale(sale, now=now + timedelta(hours=6))


def test_telegram_message_formatting() -> None:
    super_deal = FlightDeal(
        depart_date=date(2027, 1, 20),
        return_date=date(2027, 1, 27),
        trip_days=7,
        airline_code="5J",
        airlines=("Cebu Pacific",),
        base_price_php=20_000,
        baggage=estimate_baggage_fee("5J", ["Cebu Pacific"]),
        total_php=28_000,
        stops_outbound=0,
        duration_outbound_min=265,
        booking_url="https://www.google.com/travel/flights?a=1&b=2",
    )
    regular_deal = FlightDeal(
        depart_date=date(2027, 2, 1),
        return_date=date(2027, 2, 8),
        trip_days=7,
        airline_code="Z2",
        airlines=("Philippines AirAsia",),
        base_price_php=25_000,
        baggage=estimate_baggage_fee("Z2", ["Philippines AirAsia"]),
        total_php=33_400,
        stops_outbound=0,
        duration_outbound_min=270,
        booking_url="https://www.google.com/travel/flights?c=3",
    )
    msg = format_alert_message([super_deal, regular_deal], [])
    assert "SUPER DEAL" in msg
    assert "₱28,000" in msg
    assert "Under ₱35,000" in msg
    assert "₱33,400" in msg
    assert "Excl. airport travel tax" in msg
    assert "Cebu Pacific (5J)" in msg
    assert "Book on Cebu Pacific" in msg
    assert "cheapflights.com.ph/flight-search/MNL-NRT/2027-01-20/2027-01-27/2adults" in msg
    assert "Jan 20 → Jan 27, 2027" in msg
    assert "a=1&amp;b=2" in msg

    # When nothing is in budget, show cheapest overall WITHOUT Cebu Pacific booking link
    expensive = FlightDeal(**{**super_deal.__dict__, "total_php": 42_000, "base_price_php": 34_000})
    fallback_msg = format_alert_message([], [], best_overall=expensive)
    assert "Cheapest Round-Trip" in fallback_msg
    assert "₱42,000" in fallback_msg
    assert "Compare on Cheapflights" in fallback_msg
    assert "Book on Cebu Pacific" not in fallback_msg


def test_telegram_multiple_chat_ids(monkeypatch) -> None:
    from src import telegram_notifier

    sent_calls: list[dict] = []

    class DummyResp:
        def raise_for_status(self) -> None:
            return None

    def fake_post(url, json, timeout):
        sent_calls.append({"url": url, "json": json})
        return DummyResp()

    monkeypatch.setattr(telegram_notifier.requests, "post", fake_post)
    ok = telegram_notifier.send_telegram_message(
        "Hello!",
        bot_token="123:ABC",
        chat_id="1075729984, 9988776655",
    )
    assert ok is True
    assert [c["json"]["chat_id"] for c in sent_calls] == ["1075729984", "9988776655"]
