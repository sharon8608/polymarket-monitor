# Polymarket Monitor

A read-only Polymarket market watcher with Telegram alerts and a $150 simulated portfolio. **No real trading, no wallet credentials, no order placement.**

## Setup

1. In this repository, go to Settings > Secrets and variables > Actions > New repository secret.
2. Add `TELEGRAM_BOT_TOKEN` (from BotFather), `TELEGRAM_CHAT_ID` (your numeric Telegram chat ID), and optionally `OPENAI_API_KEY` (from your OpenAI project). **Never put secrets in this repository or in chat.**
3. Open your Telegram bot and press Start (or send `/start`).
4. Edit `config.json` to select tracked Polymarket market slugs. Two markets are configured by default.
5. In Actions, enable workflows if needed. Use `workflow_dispatch` to test once manually. Then check the workflow logs and a Telegram alert.

The workflow is scheduled approximately every 4 hours in UTC. GitHub can delay or skip scheduled runs; this is a best-effort watch, not a real-time trading system.

## How it works

Fetches read-only public Polymarket Gamma market data, records snapshots as GitHub Actions artifacts, and sends a Telegram notification only when configured price-movement thresholds are exceeded. The workflow does not know your wallet or your holdings. No financial orders are submitted.

A simulated $150 portfolio is initialized without positions. The suggested-markets module is informational only; it does not recommend automatic trades. OpenAI analysis is optional and off by default to control expense.

## Important

Polymarket pricing can be stale, order book liquidity can be poor, and market settlement conditions are the controlling rules. Notifications are not investment instructions. The 4-hour cadence can miss moves. Review costs and applicable local laws before using any trading service.
