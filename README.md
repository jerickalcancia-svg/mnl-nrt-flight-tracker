# MNL ⇄ NRT Flight & Seat Sale Tracker

Automated GitHub Actions workflow (runs every 30 minutes) that tracks round-trip **Manila (MNL) to Tokyo Narita (NRT)** flights for **2 adults** with **20kg checked baggage each both ways**, for **8-day trips (7 nights, inclusive of flight days) between Jan 15 and Feb 28, 2027**.

## Alert Triggers

Sends a Telegram notification when either:
1. **Final round-trip cost < ₱35,000** for 2 adults (includes fare + fuel surcharge + 20kg checked baggage each both ways; excludes Philippine travel tax paid at the airport) — with **< ₱30,000** highlighted as a **🚨 SUPER DEAL**, or
2. A **Cebu Pacific / Philippine Airlines (PAL) / AirAsia PH seat sale** is detected (via official promo pages or promo-level base fares).

## 20kg Checked Baggage Fee Model (2 Adults, Round-Trip)

Google Flights base fares for low-cost carriers exclude checked baggage. The tracker adds per-person, per-way 20kg baggage fees (× 2 adults × 2 ways = 4 bag-legs):

| Airline | Code | 20kg Fee / Pax / Way | Total Added (2 Adults RT) |
| --- | --- | --- | --- |
| Cebu Pacific | `5J` | ₱2,000 | ₱8,000 |
| AirAsia PH | `Z2` | ₱2,100 | ₱8,400 |
| Jetstar Japan | `GK` | ₱2,400 | ₱9,600 |
| ZIPAIR | `ZG` | ₱2,500 | ₱10,000 |
| Philippine Airlines | `PR` | ₱0 (2×23kg included) | ₱0 |
| Full-service (ANA, JAL, etc.) | `NH`, `JL` | ₱0 (included) | ₱0 |

## Setup

1. Create a Telegram bot via [@BotFather](https://t.me/BotFather) and get your `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.
2. In this GitHub repository, go to **Settings → Secrets and variables → Actions** and add:
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
3. Trigger a manual test run anytime from **Actions → MNL-NRT Flight Tracker → Run workflow**.

## Local Testing

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m src.main --dry-run --max-searches 5 --verbose
```
