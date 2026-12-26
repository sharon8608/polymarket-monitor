#!/usr/bin/env python3
"""Public market discovery, bounded optional AI context, and PAPER-ONLY tracking.

Simulation messages report test actions only; they never instruct live staking.

Never authenticates with Polymarket, calls the CLOB, connects wallets or submits orders.
"""
import datetime as dt
import json
import os
from pathlib import Path
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from monitor import get_json, market_snapshot, parse_list, telegram

ROOT = Path(".")
STATE = ROOT / "state.json"
REPORTS = ROOT / "reports"
UTC = dt.timezone.utc
NOW = dt.datetime.now(UTC)
POLITICAL_TERMS = ("election", "president", "prime minister", "government",
                   "congress", "senate", "party", "parliament", "minister",
                   "netanyahu", "trump", "biden", "lisnard", "eisenkot", "war")
# For educational paper trading, choose objective categories, never electoral outcome speculation.
PAPER_TOPICS = ("temperature", "weather", "rain", "snow", "highest", "lowest",
                "bitcoin", "ethereum", "fed rate", "interest rate",
                "inflation", "unemployment", "gdp", "stock market", "market cap")

def number(value, default=0):
    try:
        return float(value)
    except (ValueError, TypeError):
        return default

def utc_date(text):
    if not text:
        return None
    try:
        return dt.datetime.fromisoformat(str(text).replace("Z", "+00:00")).astimezone(UTC)
    except (ValueError, TypeError):
        return None

def compact_market(raw):
    out = parse_list(raw.get("outcomes"))
    price_values = parse_list(raw.get("outcomePrices"))
    prices = {str(label): number(value, -1) for label, value in zip(out, price_values)}
    return {
        "slug": str(raw.get("slug", "")),
        "question": str(raw.get("question", "")),
        "prices": prices,
        "volume24hr": number(raw.get("volume24hr")),
        "liquidity": number(raw.get("liquidityNum") or raw.get("liquidity")),
        "oneDayPriceChange": number(raw.get("oneDayPriceChange")),
        "end_date": raw.get("endDate"),
        "closed": bool(raw.get("closed")),
        "url": "https://polymarket.com/market/" + urllib.parse.quote(str(raw.get("slug", "")))
    }

def discovery(limit=100, include_all_categories=False):
    params = urllib.parse.urlencode({"active": "true", "closed": "false",
                                     "limit": min(int(limit), 200), "order": "volume24hr",
                                     "ascending": "false"})
    data = get_json("https://gamma-api.polymarket.com/markets?" + params)
    candidates = []
    for raw in data:
        m = compact_market(raw)
        end = utc_date(m["end_date"])
        days = (end - NOW).total_seconds() / 86400 if end else 9999
        if not (1 <= days <= 365):
            continue
        if m["volume24hr"] < 5000 or m["liquidity"] < 10000:
            continue
        yes = m["prices"].get("Yes", -1)
        if not 0.08 <= yes <= 0.92:
            continue
        question = m["question"].lower()
        if not include_all_categories and any(word in question for word in POLITICAL_TERMS):
            continue
        candidates.append(m)
    return sorted(candidates, key=lambda x: x["volume24hr"], reverse=True)[:20]

def news_headlines(markets):
    """Read current public RSS headline metadata; do not treat snippets as verified facts."""
    output = []
    for m in markets[:3]:
        query = urllib.parse.quote_plus(m["question"][:90])
        url = "https://news.google.com/rss/search?q=" + query + "&hl=en-US&gl=US&ceid=US:en"
        try:
            request = urllib.request.Request(url, headers={"User-Agent":"Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=8) as response:
                raw = response.read(80000)
            root = ET.fromstring(raw)
            for item in root.findall(".//item")[:2]:
                title = item.findtext("title", default="").strip()[:180]
                link = item.findtext("link", default="").strip()
                date = item.findtext("pubDate", default="").strip()
                if title and link.startswith("https://"):
                    output.append({"market":m["slug"],"headline":title,"url":link,"published":date})
        except (OSError, ET.ParseError, ValueError):
            pass
    return output[:6]

def openai_context(candidates, headlines, config, month_spend, last_day):
    """One AI request per UTC day. Headlines and source checks are NOT verified here."""
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key or not candidates or last_day == NOW.date().isoformat():
        return None, 0.0, False
    max_month = number(config.get("monthly_ai_budget_usd"), 2)
    if month_spend >= max_month:
        return "Monthly estimated AI budget reached; no API call made.", 0.0, False
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    content = {
        "model": model,
        "max_output_tokens": 250,
        "store": False,
        "input": [
            {"role": "system", "content": (
                "Write 90 words max in French. These are market quotes ONLY, not verified facts. "
                "Summarize what additional independent primary sources and resolution rules "
                "would need checking. Do NOT make price predictions, recommend buys/sells, "
                "claim an edge, or invent news or sources. RSS headlines, when present, "
                "are not verified reporting; primary sources and settlement terms were not checked."
            )},
            {"role": "user", "content": json.dumps({"markets":[
                {"question": m["question"], "yes_price": m["prices"].get("Yes"),
                 "volume_24h": m["volume24hr"], "url": m["url"]}
                for m in candidates[:5]], "rss_headlines":headlines}, ensure_ascii=False)}
        ]
    }
    request = urllib.request.Request(
        "https://api.openai.com/v1/responses",
        data=json.dumps(content).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
        method="POST")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            result = json.load(response)
        pieces = []
        for item in result.get("output", []):
            for block in item.get("content", []):
                if block.get("type") == "output_text":
                    pieces.append(block.get("text", ""))
        usage = result.get("usage") or {}
        # Conservative provisional estimate, NOT a verified invoice.
        estimated = number(usage.get("input_tokens")) * .000001 + number(usage.get("output_tokens")) * .000005
        return " ".join(pieces)[:1200] or "No readable AI output.", estimated, True
    except (urllib.error.URLError, ValueError, TimeoutError) as exc:
        return "OpenAI unavailable this run; no conclusions generated. (" + type(exc).__name__ + ")", 0, False

def paper_step(portfolio, candidates, market_index, config):
    """A transparent, arbitrary momentum BASELINE; not an informed strategy."""
    events = []
    cash = number(portfolio.get("cash_usd"), 150)
    positions = portfolio.get("positions", [])
    realized = number(portfolio.get("realized_usd"))
    fee_rate = number(config.get("paper_fee_reserve_rate"), 0.02)
    for position in list(positions):
        market = market_index.get(position["slug"])
        if not market:
            continue
        quote = number(market["prices"].get(position["outcome"]), -1)
        if quote <= 0:
            continue
        basis = number(position["entry_price"])
        due = utc_date(market.get("end_date"))
        exit_reason = None
        if quote <= basis * .8:
            exit_reason = "paper stop -20%"
        elif quote >= basis * 1.2:
            exit_reason = "paper target +20%"
        elif market.get("closed") or (due and due <= NOW):
            # No settlement assumption: mark for review, don't invent payout.
            position["needs_resolution_review"] = True
        if exit_reason:
            gross = number(position["shares"]) * quote
            cost = gross * fee_rate
            cash += gross - cost
            pnl = (gross - cost) - number(position["entry_cost_usd"])
            realized += pnl
            events.append({"type": "paper_exit", "market": position["slug"],
                           "pnl_usd": round(pnl, 3), "reason": exit_reason,
                           "exit_price": quote, "shares": number(position["shares"]),
                           "cash_return_usd":round(gross-cost, 2)})
            positions.remove(position)
    # Maximum 3 paper positions, $5 notional each. Skip politics, sports, unresolved endings.
    for market in candidates:
        if len(positions) >= 3 or cash < 10:
            break
        text = market["question"].lower()
        if not any(term in text for term in PAPER_TOPICS):
            continue
        if any(pos["slug"] == market["slug"] for pos in positions):
            continue
        if not .03 <= market["oneDayPriceChange"] <= .10:
            continue
        entry = number(market["prices"].get("Yes"), -1)
        if not .15 <= entry <= .8:
            continue
        allocation = 5.0
        if cash < allocation * (1 + fee_rate):
            continue
        cash -= allocation * (1 + fee_rate)
        positions.append({"slug":market["slug"], "outcome":"Yes",
                          "entry_price":entry, "entry_cost_usd":allocation*(1+fee_rate),
                          "shares":allocation/entry, "opened_at":NOW.isoformat()})
        events.append({"type":"paper_entry", "market":market["slug"],
                       "notional_usd":allocation, "price":entry,
                       "assumed_initial_fee_usd":round(allocation*fee_rate,2)})
    marked = 0
    for pos in positions:
        market = market_index.get(pos["slug"])
        quote = number(market["prices"].get(pos["outcome"]), pos["entry_price"]) if market else pos["entry_price"]
        marked += number(pos["shares"]) * quote
    portfolio.update({"cash_usd":round(cash,3),"positions":positions,
                      "realized_usd":round(realized,3),
                      "estimated_equity_usd":round(cash+marked,3),
                      "updated_utc":NOW.isoformat(),
                      "paper_only":True,
                      "limitations":"Midpoint quotes, approximated fee reserve; no spreads/slippage/settlement."})
    return events

def main():
    config = json.loads(Path("config.json").read_text())
    if not os.getenv("TELEGRAM_BOT_TOKEN") or not os.getenv("TELEGRAM_CHAT_ID"):
        raise SystemExit("Telegram secrets missing")
    try:
        state = json.loads(STATE.read_text()) if STATE.exists() else {}
    except (OSError, ValueError):
        state = {}
    tracked = {}
    failures = []
    alerts = []
    threshold = number(config.get("alert_absolute_change"), .08)
    for item in config["tracked_markets"]:
        try:
            current = market_snapshot(item)
            tracked[item["slug"]] = current
            previous = state.get("tracked", {}).get(item["slug"], {})
            for outcome, price in current["prices"].items():
                old = previous.get("prices", {}).get(outcome)
                if isinstance(old, (int,float)) and abs(price-old) >= threshold:
                    alerts.append(f"🔵 MOUVEMENT DE COURS — POSITION SUIVIE\nPas un signal d’achat ou de vente.\n{item['label']} : {outcome} {old:.1%} → {price:.1%}\nPrix indicatifs, aucune opération exécutée.\n{current['url']}")
            if current["closed"] and not previous.get("closed"):
                alerts.append("Marché clôturé : " + item["label"] + "\n" + current["url"])
        except Exception as exc:
            failures.append(f"Tracked {item['slug']}: {exc}")
    # Read-only personal position valuations. These reflect indicative outcome prices,
    # NOT executable bids. Cost basis remains unverified until confirmed by user.
    holding_valuations = []
    old_zones = state.get("holding_alert_zones", {})
    new_zones = {}
    for position in config.get("real_holdings", []):
        slug = position["slug"]
        quote = tracked.get(slug)
        if not quote:
            continue
        shares = number(position.get("shares"))
        outcome = position.get("outcome", "Yes")
        price = number(quote["prices"].get(outcome), -1)
        if price < 0 or shares <= 0:
            continue
        mark = round(shares * price, 2)
        basis = number(position.get("estimated_initial_cost_usd"))
        gain = (mark / basis - 1) if basis > 0 else None
        position_data = {
            "slug":slug, "outcome":outcome, "shares":shares,
            "indicative_outcome_price":price,
            "indicative_position_value_usd":mark,
            "estimated_cost_basis_usd":basis if basis > 0 else None,
            "cost_basis_verified":bool(position.get("cost_verified", False)),
            "estimated_unrealized_pnl_usd":round(mark - basis, 2) if basis > 0 else None,
            "estimated_return_pct":round(100 * gain, 2) if gain is not None else None,
            "disclaimer":"Not an executable sale quote; spreads, fees and slippage not included."
        }
        holding_valuations.append(position_data)
        zone = ("gain" if gain is not None and gain >= number(config.get("real_holding_alert_gain_pct"), 0.2)
                else "loss" if gain is not None and gain <= number(config.get("real_holding_alert_loss_pct"), -0.2)
                else "neutral")
        new_zones[slug] = zone
        if zone != old_zones.get(slug) and zone != "neutral" and slug in old_zones:
            label = quote.get("label", slug)
            heading = "🟢 SEUIL DE GAIN ATTEINT" if zone == "gain" else "🔴 SEUIL DE PERTE ATTEINT"
            alerts.append(
                f"👀 SURVEILLER (POSITION RÉELLE) — {heading}\n"
                "ℹ️ Ce n'est PAS un conseil de vente ou d'achat.\n\n"
                f"Marché : {label}\n"
                f"Position : {shares:g} parts {outcome}\n"
                f"Prix indicatif par part : ${price:.3f}\n"
                f"Valeur estimée : ${mark:.2f}\n"
                f"Mise de référence (non confirmée) : ${basis:.2f}\n"
                f"Gain/perte estimé(e) : ${mark-basis:+.2f} ({100*gain:+.1f} %)\n\n"
                "Pourquoi l'alerte ? Un seuil automatique de suivi a été franchi. "
                "Cela ne tient PAS compte des nouvelles politiques ni des perspectives du candidat.\n"
                "À vérifier : mise réelle, prix de revente (bid), liquidité, frais et règles de résolution.\n"
                "✅ Aucune action n'est nécessaire automatiquement. Aucune vente effectuée.\n"
                + quote["url"]
            )

    markets = []
    try:
        markets = discovery(config.get("discovery_limit", 100), config.get("discovery_all_market_categories", False))
    except Exception as exc:
        failures.append("Discovery: " + str(exc))
    today = NOW.date().isoformat()
    force_digest = os.getenv("FORCE_DIGEST", "").lower() == "true"
    last_digest = state.get("last_digest_day")
    # Daily digest: only recently unseen markets; do not imply a profitable trade.
    # Keep a 7-day memory to avoid repeating the same candidates.
    previously_shown = state.get("discovery_seen", {})
    fresh_candidates = [
        m for m in markets
        if m["slug"] not in {p["slug"] for p in config.get("real_holdings", [])}
        and (not utc_date(previously_shown.get(m["slug"]))
             or (NOW - utc_date(previously_shown[m["slug"]])).total_seconds() >= 7*86400)
    ]
    selected_candidates = fresh_candidates[:3]
    should_digest = (force_digest or last_digest != today) and bool(selected_candidates)
    # Monthly reset of our *estimated* usage counter; actual billing is external.
    billing = state.get("ai_usage") or {}
    month = today[:7]
    spent = number(billing.get("estimated_usd")) if billing.get("month") == month else 0
    headlines = news_headlines(selected_candidates) if should_digest else []
    ai_text, ai_cost, ai_called = openai_context(selected_candidates if should_digest else [], headlines, config, spent,
                                                  state.get("last_ai_day"))
    if ai_called:
        spent += ai_cost
    portfolio = state.get("portfolio") or {
        "initial_cash_usd":number(config.get("simulation_start_usd"),150),
        "cash_usd":number(config.get("simulation_start_usd"),150),
        "positions":[], "realized_usd":0
    }
    market_index = {m["slug"]:m for m in markets}
    # Previously opened paper positions may have dropped out of today's top-volume scan.
    # Always refresh their quotes independently so paper exits do not silently stop.
    for pos in portfolio.get("positions", []):
        if pos["slug"] not in market_index:
            try:
                from monitor import get_market
                market_index[pos["slug"]] = compact_market(get_market(pos["slug"]))
            except Exception as exc:
                failures.append("Paper position quote unavailable: " + pos["slug"] + ": " + str(exc))
    paper_events = paper_step(portfolio, markets, market_index, config)
    if should_digest:
        listing = "\n".join(
            f"🔎 À EXAMINER : {m['question'][:100]}\nCours YES : {m['prices'].get('Yes', 0):.1%} | Volume 24 h : ${m['volume24hr']:,.0f}\n{m['url']}"
            for m in selected_candidates
        )
        digest = ("📋 NOUVEAUX MARCHÉS À EXAMINER — aucun achat conseillé automatiquement.\n\n"
                  + listing + "\n\nCes marchés passent seulement un premier filtre de volume/liquidité ; leurs règles, prix exécutables et actualités restent à vérifier."
                  + f"\nPortefeuille fictif indicatif : ${portfolio['estimated_equity_usd']:.2f}/$150.")
        if ai_text:
            digest += "\n\nPoints à vérifier (IA) : " + ai_text
        try:
            telegram(digest[:3800])
            last_digest = today
            for market in selected_candidates:
                previously_shown[market["slug"]] = NOW.isoformat()
        except Exception as exc:
            failures.append("Market discovery Telegram: " + str(exc))
    # Only notify once for newly recorded simulated actions; never suggest a real trade.
    if paper_events:
        lines = ["🧪 SIMULATION — aucun argent réel utilisé."]
        for event in paper_events[:4]:
            name = event["market"].replace("-", " ")[:90]
            if event["type"] == "paper_entry":
                lines.append(f"🟢 ACHETER (SIMULATION) : {name}\nMise fictive : ${event['notional_usd']:.2f}.")
            elif event["type"] == "paper_exit":
                lines.append(f"🔴 VENDRE (SIMULATION) : {name}\nRésultat fictif : ${event['pnl_usd']:+.2f}.")
        lines.append(f"Solde fictif : ${portfolio['estimated_equity_usd']:.2f}. Aucune action sur ton compte réel.")
        try:
            telegram("\n\n".join(lines)[:3500])
        except Exception as exc:
            failures.append("Paper event Telegram: " + str(exc))
    for msg in alerts[:4]:
        try:
            telegram(msg)
        except Exception as exc:
            failures.append("Alert: " + str(exc))
            break
    state.update({"tracked":{**state.get("tracked", {}), **tracked},
                  "discovery_seen":previously_shown,
                  "holding_alert_zones":{**old_zones, **new_zones},
                  "portfolio":portfolio,"last_digest_day":last_digest,
                  "last_ai_day":today if ai_called else state.get("last_ai_day"),
                  "ai_usage":{"month":month,"estimated_usd":round(spent,5)},
                  "updated_utc":NOW.isoformat()})
    STATE.write_text(json.dumps(state,indent=2,ensure_ascii=False)+"\n")
    REPORTS.mkdir(exist_ok=True)
    report={"time":NOW.isoformat(),"tracked":list(tracked.values()),
            "real_holdings_read_only":holding_valuations,
            "discovery":markets,"news_headlines_unverified":headlines,"paper_events":paper_events,
            "portfolio":portfolio,"ai_context":ai_text,"errors":failures,
            "disclaimer":"Paper entries are a naive benchmark, not recommendations. No real trading."}
    (REPORTS/"latest.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n")
    print(f"RealHoldings={len(holding_valuations)} NewCandidates={len(selected_candidates)}")
    print(f"Tracked={len(tracked)} Discovered={len(markets)} PaperEvents={len(paper_events)} AI_called={ai_called} AI_result={bool(ai_text)} Digest={should_digest} Errors={len(failures)}")
    for failure in failures:
        print("WARNING:", failure)
    if not tracked and not markets:
        raise SystemExit("No market data collected")

if __name__ == "__main__":
    main()
