#!/usr/bin/env python3
"""Read-only Polymarket monitoring: NEVER places orders or connects a wallet."""
import datetime as dt
import json
import os
from pathlib import Path
import urllib.parse
import urllib.request
import urllib.error

BASE = "https://gamma-api.polymarket.com"
STATE = Path("state.json")
REPORTS = Path("reports")
HEADERS = {"User-Agent": "PolymarketMonitor/0.1 (read-only)"}

def get_json(url):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)

def parse_list(value):
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            candidate = json.loads(value)
            return candidate if isinstance(candidate, list) else []
        except (ValueError, TypeError):
            return []
    return []

def get_market(slug):
    query = urllib.parse.urlencode({"slug": slug, "limit": 5})
    results = get_json(f"{BASE}/markets?{query}")
    matches = [x for x in results if x.get("slug") == slug]
    if matches:
        return matches[0]
    events = get_json(f"{BASE}/events?{query}")
    for event in events:
        for m in event.get("markets", []):
            if m.get("slug") == slug:
                return m
    raise RuntimeError(f"Market slug not found: {slug}")

def market_snapshot(item):
    market = get_market(item["slug"])
    outcomes = parse_list(market.get("outcomes"))
    prices = parse_list(market.get("outcomePrices"))
    parsed = {}
    for name, price in zip(outcomes, prices):
        try:
            parsed[str(name)] = round(float(price), 5)
        except (TypeError, ValueError):
            continue
    return {
        "slug": item["slug"], "label": item["label"],
        "question": market.get("question"), "prices": parsed,
        "closed": bool(market.get("closed")), "active": bool(market.get("active")),
        "end_date": market.get("endDate"),
        "url": "https://polymarket.com/market/" + urllib.parse.quote(item["slug"]),
        "volume24hr": market.get("volume24hr"), "liquidity": market.get("liquidityNum")
    }

def telegram_api(token, method, params=None):
    """Read Telegram error details without exposing the bot token or chat ID."""
    url = f"https://api.telegram.org/bot{token}/{method}"
    payload = urllib.parse.urlencode(params).encode() if params is not None else None
    request = urllib.request.Request(url, data=payload)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            detail = json.load(exc).get("description", "No additional details")
        except (ValueError, OSError):
            detail = "No additional details"
        raise RuntimeError(f"Telegram {method}: HTTP {exc.code}: {detail}") from None


def diagnose_telegram(token, chat):
    """Log bot identity and whether a recent private conversation matches the configured ID."""
    try:
        bot = telegram_api(token, "getMe").get("result", {})
        print("Telegram bot connected: @" + str(bot.get("username", "unknown")))
        updates = telegram_api(token, "getUpdates", {"limit": 30, "timeout": 0}).get("result", [])
        private_ids = set()
        for update in updates:
            message = update.get("message") or update.get("edited_message") or {}
            room = message.get("chat") or {}
            if room.get("type") == "private":
                private_ids.add(str(room.get("id")))
        if private_ids:
            print("Recent private chat ID matches TELEGRAM_CHAT_ID:", chat in private_ids)
            if chat not in private_ids:
                print("Check TELEGRAM_CHAT_ID: it must be the ID from the conversation with this bot, not the bot's own ID.")
        else:
            print("No recent private messages visible to this bot via getUpdates; make sure you pressed Start in the bot shown above.")
    except RuntimeError as exc:
        print("Telegram diagnostic:", exc)


def telegram(message):
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat:
        raise RuntimeError("Telegram secrets are incomplete")
    try:
        result = telegram_api(token, "sendMessage", {"chat_id": chat, "text": message})
    except RuntimeError as exc:
        print("Message not delivered:", exc)
        diagnose_telegram(token, chat)
        raise SystemExit("Telegram configuration needs correction; no message was sent.") from None
    if not result.get("ok"):
        raise RuntimeError("Telegram delivery unsuccessful")
    return True

def main():
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    config = json.loads(Path("config.json").read_text())
    try:
        old = json.loads(STATE.read_text()) if STATE.exists() else {}
    except (ValueError, OSError):
        old = {}
    previous = old.get("markets", {})
    fresh = {}
    notices = []
    errors = []
    threshold = float(config.get("alert_absolute_change", 0.08))
    if os.getenv("TEST_MESSAGE", "").lower() == "true":
        telegram("✅ Polymarket Monitor : test Telegram réussi. Aucune transaction ne sera effectuée.")
    if not os.getenv("TELEGRAM_BOT_TOKEN") or not os.getenv("TELEGRAM_CHAT_ID"):
        raise SystemExit("Telegram is not fully configured: add TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID as GitHub Actions secrets.")
    for item in config["tracked_markets"]:
        slug = item["slug"]
        try:
            snap = market_snapshot(item)
            fresh[slug] = snap
            prior = previous.get(slug, {})
            for outcome, price in snap["prices"].items():
                prior_price = prior.get("prices", {}).get(outcome)
                if isinstance(prior_price, (int, float)) and abs(price - prior_price) >= threshold:
                    direction = "hausse" if price > prior_price else "baisse"
                    notices.append(f"📈 {item['label']}\n{outcome}: {prior_price:.1%} → {price:.1%} ({direction})\n{snap['url']}")
            if snap["closed"] and not prior.get("closed"):
                notices.append(f"🔒 Marché clôturé : {item['label']}\n{snap['url']}")
        except Exception as exc:
            errors.append(f"{slug}: {exc}")
    REPORTS.mkdir(exist_ok=True)
    report = {"timestamp_utc":now, "markets": list(fresh.values()), "errors":errors,
              "simulation":{"initial_cash_usd":config["simulation_start_usd"],"cash_usd":config["simulation_start_usd"],"positions":[],"real_trading":False}}
    (REPORTS / "latest.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    if fresh:
        STATE.write_text(json.dumps({"updated":now, "markets":{**previous, **fresh}}, indent=2, ensure_ascii=False)+"\n")
    for notice in notices:
        telegram("⚠️ Changement Polymarket (information, pas un conseil d'achat/vente)\n\n"+notice)
    for error in errors:
        print("WARNING:", error)
    print(f"Checked {len(fresh)} market(s). Alerts: {len(notices)}. Errors: {len(errors)}")
    if errors:
        raise SystemExit(1)

if __name__ == "__main__":
    main()
