"""Configuration constants for the MNL-NRT flight tracker."""

from __future__ import annotations

import os
from datetime import date

ORIGIN = "MNL"
DESTINATION = "NRT"

WINDOW_START = date(2027, 1, 15)
WINDOW_END = date(2027, 2, 28)

# 7 nights = 8 calendar days inclusive of departure and return flight days
MIN_TRIP_DAYS = 7
MAX_TRIP_DAYS = 7

ADULTS = 2
BAGGAGE_KG_PER_PAX = 20
CURRENCY = "PHP"

# Alert when total round-trip cost for 2 adults (including fuel surcharge + 20kg checked bag
# each both ways, excluding airport travel tax) is strictly below this threshold in PHP.
PRICE_THRESHOLD_PHP = int(os.getenv("PRICE_THRESHOLD_PHP", "35000"))
# Highlight deals much cheaper than 30k-35k as a Super Deal.
SUPER_DEAL_THRESHOLD_PHP = int(os.getenv("SUPER_DEAL_THRESHOLD_PHP", "30000"))
# Cheap 1-way alert threshold for 2 adults (including 20kg bag each, excluding travel tax)
ONE_WAY_THRESHOLD_PHP = int(os.getenv("ONE_WAY_THRESHOLD_PHP", "17500"))

# Focus on Cebu Pacific (5J) by default; set AIRLINE_FILTER="" to scan all airlines.
_raw_airlines = os.getenv("AIRLINE_FILTER", "5J").strip()
AIRLINE_FILTER: list[str] | None = [a.strip().upper() for a in _raw_airlines.split(",") if a.strip()] or None

# Promo / seat-sale fare detection thresholds (base fare for 2 adults RT before baggage)
LCC_SEAT_SALE_BASE_PHP = int(os.getenv("LCC_SEAT_SALE_BASE_PHP", "14000"))
PAL_SEAT_SALE_BASE_PHP = int(os.getenv("PAL_SEAT_SALE_BASE_PHP", "24000"))

# Search behavior
DATE_STRIDE = max(1, int(os.getenv("DATE_STRIDE", "1")))
MAX_SEARCHES = int(os.getenv("MAX_SEARCHES", "0"))  # 0 = unlimited (all combinations)
REQUEST_DELAY_SEC = float(os.getenv("REQUEST_DELAY_SEC", "0.6"))

# Alert deduplication
ALERT_COOLDOWN_HOURS = int(os.getenv("ALERT_COOLDOWN_HOURS", "24"))
PRICE_DROP_RE_ALERT_PHP = int(os.getenv("PRICE_DROP_RE_ALERT_PHP", "500"))
STATE_FILE = os.getenv("STATE_FILE", "state/last_alerts.json")
