# Polymarket Monitor — read-only + paper simulation

A lightweight monitoring system that runs independently on GitHub Actions, checks public Polymarket prices, discovers liquid markets, reads a small sample of RSS headlines, and produces a paper-only tracking benchmark. **It never places real bets, connects a wallet, or handles private keys.**

## Confirmed integration test

On December 21, 2026, [the integration workflow](https://github.com/sharon8608/polymarket-monitor/actions/runs/50772111631) ran successfully: 2 tracked markets, 14 discovery candidates, 2 paper events, 0 application errors. This is one test, not proof that future scheduled runs will always succeed.

## How it works

- Runs approximately every **four hours** using GitHub Actions; GitHub may delay or skip scheduled executions.
- Tracks David Lisnard (French presidential 2027) and Gadi Eisenkot (resignation/removal by Dec. 31, 2027) for **price changes**, not electoral predictions.
- Fetches up to 100 currently active Polymarket markets by 24-hour volume; screens for basic liquidity and an end date within 120 days.
- Sends a **at most one daily digest, only when newly discovered markets are available** with up to five discovered nonpolitical markets. These are **not investment recommendations**, and top volume does not imply positive expected value.
- Sends additional alerts when a tracked outcome's quoted price shifts at least eight **percentage points** from the saved snapshot, or when the market closes.
- Attempts to retrieve up to six public RSS headlines. RSS headlines are unverified and may be irrelevant or unavailable.
- Optional OpenAI API summarizes what independent evidence/contract terms require checking, **not** a recommended bet. At most one AI request per UTC day when a new-market digest is sent. No live web search built into the AI call.
- Paper-only hypothetical portfolio starts at **$150**. Uses an arbitrary momentum baseline for at most 3 small nonpolitical positions ($5 notional each). It has a 2% assumed fee reserve per side and marks holdings to indicative Gamma prices, **not executable fills**. Does not account for all spreads, slippage, settlement, or tax; therefore paper P&L is not evidence of tradable profitability.
- Stores JSON reports as GitHub Actions artifacts (30-day retention) and state as GitHub Actions cache. Caches are not an audit-grade database or guaranteed persistent storage.

## Telegram

Start the chat with `@Polymarket_sharon_bot`, then set GitHub **Settings → Secrets and variables → Actions**:
- `TELEGRAM_BOT_TOKEN`: from BotFather.
- `TELEGRAM_CHAT_ID`: **your own numeric chat ID**, not your bot ID.

The connection has already been verified. Never share tokens or wallet secrets in chat or commit them to the repository.

## Optional OpenAI analysis — requires one user step

Create a GitHub Actions repository secret `OPENAI_API_KEY` containing a **project-scoped OpenAI API key**. The workflow already passes this secret to the monitoring script. No key = no OpenAI calls, while discovery, paper simulation and Telegram still operate.

Set a **real usage budget and notifications in the OpenAI project dashboard**. The local `monthly_ai_budget_usd: 2` is an **estimated counter**, not a guaranteed billing cap. The configured default model is `gpt-4o-mini`. Confirm model availability and pricing in your own API project before enabling.

## Useful links

- [GitHub Actions](https://github.com/sharon8608/polymarket-monitor/actions)
- [GitHub secrets](https://github.com/sharon8608/polymarket-monitor/settings/secrets/actions)
- [Source configuration](config.json)
- [Polymarket Gamma market data](https://docs.polymarket.com/market-data/market-details)

## What is not implemented

No authenticated Polymarket positions or real wallet balance; existing holdings must be described separately. No verified fact-checking of RSS article contents, no market settlement resolver, no robust trading strategy, no backtesting of executable market orders, and no trading execution. Treat alerts as information only.
