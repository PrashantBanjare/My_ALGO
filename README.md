# Disclaimer: This project is for educational purposes only and should not be used for live trading or investment decisions. I am not a SEBI-registered investment advisor. The model was built for learning, research, and personal development.


# Nifty50 Options Algo (paper-first)

A personal, intraday Nifty50 options (CE/PE) trading system. It buys options on a
combined rule-based + ML signal, manages every position with a dynamic trailing
stop-loss, enforces hard risk limits, and exits flat before the close. It runs in
**paper mode by default** — live trading is sealed behind multiple locks.

> Not financial advice. Intraday options buying can lose money quickly. Run paper
> until you have evidence of an edge, and read the compliance note below.

---

## What it does

- **Signals**: modular strategies (EMA crossover, VWAP, RSI, Supertrend, price
  action), each individually toggleable, combined by a weighted-vote signal engine.
- **ML (optional)**: a probability model that votes in the ensemble *and* gates
  trades by a confidence threshold. The AI never trades alone — the rules must agree.
- **Trailing stop-loss**: entry 100 → SL 97; once +3 in profit the stop trails 0.5
  below the peak (102.5, 104.5, …) and only ratchets up. Same logic for CE and PE.
- **Risk**: max daily loss, max trades/day, % position sizing, consecutive-loss
  circuit breaker, anti-revenge-trade cooldown, optional daily profit target.
- **Market filters**: trade only in a configurable window, skip on volatility out
  of band or during configured news blackouts, force square-off before close.
- **Controls**: start / stop / emergency-exit, live dashboard, Telegram alerts.
- **Backtesting**: replays history through the *same* logic; reports Sharpe, max
  drawdown, win rate, profit factor, monthly returns, and cost/slippage analysis.
- **Safety**: no duplicate orders, partial-fill handling, auto square-off,
  reconnecting feed/websocket, and full state recovery after a restart.


Live trading is sealed by three locks: the broker factory refuses LIVE mode, the
`LiveBroker` raises, and the real SDK call is commented out. To enable, wire your
SEBI-registered broker SDK in `app/broker/live.py`, remove the guard, and return
`LiveBroker` from the factory. None of your strategy/risk/trailing code changes.

## Compliance (India)

Self-built algos for your own account are allowed but regulated under SEBI's 2025
framework (fully mandatory April 2026). Practically: register your algo with your
broker, route orders through broker-approved infrastructure, and tag orders with
the exchange Algo-ID (`Order.algo_id`). A bot like this stays well under the
~10-orders/sec threshold, but confirm the exact requirements with your broker.
