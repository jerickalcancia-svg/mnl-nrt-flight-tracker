"""Persistent alert deduplication state."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.config import ALERT_COOLDOWN_HOURS, PRICE_DROP_RE_ALERT_PHP, STATE_FILE, SUPER_DEAL_THRESHOLD_PHP
from src.flight_search import FlightDeal, OneWayDeal
from src.seat_sale_monitor import SeatSaleAlert


@dataclass
class AlertState:
    flights: dict[str, dict] = field(default_factory=dict)
    one_way: dict[str, dict] = field(default_factory=dict)
    seat_sales: dict[str, str] = field(default_factory=dict)

    @classmethod
    def load(cls, path: str | Path = STATE_FILE) -> "AlertState":
        p = Path(path)
        if not p.exists():
            return cls()
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            return cls(
                flights=data.get("flights", {}),
                one_way=data.get("one_way", {}),
                seat_sales=data.get("seat_sales", {}),
            )
        except (json.JSONDecodeError, OSError):
            return cls()

    def save(self, path: str | Path = STATE_FILE) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = {"flights": self.flights, "one_way": self.one_way, "seat_sales": self.seat_sales}
        p.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")

    @staticmethod
    def _deal_key(deal: FlightDeal) -> str:
        return (
            f"{deal.airline_code or deal.airline_label}|"
            f"{deal.origin}->{deal.destination}|"
            f"{deal.depart_date.isoformat()}|{deal.return_date.isoformat()}"
        )

    @staticmethod
    def _one_way_key(deal: OneWayDeal) -> str:
        return f"{deal.airline_code or deal.airline_label}|{deal.from_airport}->{deal.to_airport}|{deal.flight_date.isoformat()}"

    def should_alert_deal(self, deal: FlightDeal, now: datetime | None = None) -> bool:
        now = now or datetime.now(timezone.utc)
        key = self._deal_key(deal)
        prev = self.flights.get(key)
        if not prev:
            return True

        prev_price = int(prev.get("total_php", 0))
        if deal.total_php <= prev_price - PRICE_DROP_RE_ALERT_PHP:
            return True
        if prev_price >= SUPER_DEAL_THRESHOLD_PHP and deal.total_php < SUPER_DEAL_THRESHOLD_PHP:
            return True

        last_ts_str = prev.get("alerted_at")
        if not last_ts_str:
            return True
        try:
            last_ts = datetime.fromisoformat(last_ts_str)
            if last_ts.tzinfo is None:
                last_ts = last_ts.replace(tzinfo=timezone.utc)
            return (now - last_ts) >= timedelta(hours=ALERT_COOLDOWN_HOURS)
        except ValueError:
            return True

    def mark_deal_alerted(self, deal: FlightDeal, now: datetime | None = None) -> None:
        now = now or datetime.now(timezone.utc)
        key = self._deal_key(deal)
        self.flights[key] = {
            "total_php": deal.total_php,
            "alerted_at": now.isoformat(),
        }

    def should_alert_one_way(self, deal: OneWayDeal, now: datetime | None = None) -> bool:
        now = now or datetime.now(timezone.utc)
        key = self._one_way_key(deal)
        prev = self.one_way.get(key)
        if not prev:
            return True
        prev_price = int(prev.get("total_php", 0))
        if deal.total_php <= prev_price - PRICE_DROP_RE_ALERT_PHP:
            return True
        last_ts_str = prev.get("alerted_at")
        if not last_ts_str:
            return True
        try:
            last_ts = datetime.fromisoformat(last_ts_str)
            if last_ts.tzinfo is None:
                last_ts = last_ts.replace(tzinfo=timezone.utc)
            return (now - last_ts) >= timedelta(hours=ALERT_COOLDOWN_HOURS)
        except ValueError:
            return True

    def mark_one_way_alerted(self, deal: OneWayDeal, now: datetime | None = None) -> None:
        now = now or datetime.now(timezone.utc)
        key = self._one_way_key(deal)
        self.one_way[key] = {
            "total_php": deal.total_php,
            "alerted_at": now.isoformat(),
        }

    def should_alert_sale(self, sale: SeatSaleAlert, now: datetime | None = None) -> bool:
        now = now or datetime.now(timezone.utc)
        last_ts_str = self.seat_sales.get(sale.sale_id)
        if not last_ts_str:
            return True
        try:
            last_ts = datetime.fromisoformat(last_ts_str)
            if last_ts.tzinfo is None:
                last_ts = last_ts.replace(tzinfo=timezone.utc)
            return (now - last_ts) >= timedelta(hours=ALERT_COOLDOWN_HOURS)
        except ValueError:
            return True

    def mark_sale_alerted(self, sale: SeatSaleAlert, now: datetime | None = None) -> None:
        now = now or datetime.now(timezone.utc)
        self.seat_sales[sale.sale_id] = now.isoformat()
