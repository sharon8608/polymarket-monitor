# Polymarket Monitor — v0.1

A read-only watcher for two Polymarket markets. **No order placement, wallet access, or real trading.**

## What works

- Fetches public Polymarket Gamma API prices and market metadata.
- Tracks David Lisnard 2027 presidential election and Gadi Eisenkot resignation/removal by December 31, 2027.
- Runs through GitHub Actions on a best-effort 4-hour schedule.
- Sends French Telegram alerts when a tracked outcome changes by at least 8 **percentage points** since the previous successful recorded check, or when a market closes.
- Saves JSON reports as workflow artifacts (30-day retention), plus a lightweight cached previous snapshot.
- Records a $150 **empty hypothetical portfolio** in the report; it does not yet simulate trades.

## Setup

1. Open the Telegram bot `@Polymarket_sharon_bot` in Telegram and press **Start**.
2. Obtain your numeric Telegram chat ID (for example through Telegram's own update API, or a chat-ID lookup bot you trust).
3. Under **GitHub repository → Settings → Secrets and variables → Actions**, create these repository secrets:
   - `TELEGRAM_BOT_TOKEN` — the token BotFather gave you.
   - `TELEGRAM_CHAT_ID` — your numeric personal chat ID.
4. Go to **Actions → Polymarket read-only monitor → Run workflow**, enable **test_message**, and launch the run.
5. Confirm a test message arrives in Telegram. Check the run logs for missing markets or API errors.

Never paste a bot token, API key or private wallet key into a chat or commit it to GitHub. This repository is currently **public**; consider setting it to **private** in repository Settings.

## Configuration

Edit `config.json` to change tracked market slugs and movement threshold. `alert_absolute_change: 0.08` means an eight-percentage-point change in an outcome price, not an 8% relative move.

Only two markets are currently queried. Broader market scanning, source-based news checks, OpenAI analysis, expense monitoring, strategy/backtesting, and actual simulated buy/sell positions are **not yet implemented**. No OpenAI API key is required for v0.1.

## Reliability

The scheduled GitHub workflow runs approximately every four hours, but GitHub may delay or skip scheduled jobs. Cached snapshots and artifact retention are not a durable historical database. No notifications are sent for ordinary unchanged prices, and not all material news or fast price moves will be detected. Alerts are informational, not buying or selling instructions.

Read the market resolution rules carefully before making any real decision.
