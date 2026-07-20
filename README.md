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

## Architecture

```
ticks → candles → strategies ┐
              ML (optional) ─┼→ signal engine → decision (+risk +clock +ML gate)
                             ┘                        │
                                                      ▼
                            order manager (no-dup / partial / retry) → broker
                              (PaperBroker now · LiveBroker sealed)      │
                                                                         ▼
                                          trade manager → trailing stop-loss
                                                   │
                        Redis (hot state) ◀────────┼────────▶ Postgres (history)
                                                   │
                              FastAPI + WebSocket ──┴──▶ dashboard + Telegram
```

One engine runs three modes (backtest / paper / live) — only the data feed and the
broker adapter are swapped, so what you backtest is what runs live.

## Quick start (paper, no Docker)

```bash
pip install -e ".[dev]"
pytest                       # everything should pass
make paper                   # or: uvicorn app.api.main:app --reload
# open http://localhost:8000/
```

Without Postgres/Redis it boots in in-memory mode (history disabled) — fine for paper.

## Full stack (Docker)

```bash
cp .env.example .env         # edit limits / Telegram if you like
make up                      # app + postgres + redis
# open http://localhost:8000/
make logs                    # tail logs   ·   make down   to stop
```

## Configuration

All knobs live in `.env` (see `.env.example`). Nested settings use `__`, e.g.
`RISK__MAX_DAILY_LOSS=5000`, `TRAILING__TRAIL_GAP_POINTS=0.5`. Strategy on/off
lives in `config/strategies.yaml` and can also be toggled live from the dashboard.

## Train the ML model (optional)

```python
from app.data.historical import load_candles_from_csv
from app.ml.train import train_from_candles
candles = load_candles_from_csv("your_1min_candles.csv")
train_from_candles(candles, horizon=1).save("models/ml_model.npz")
```
On next start the model is picked up automatically. No model file → trades on rules.

## Backtest

```python
from app.backtest import BacktestEngine, compute_metrics
res = BacktestEngine(registry, signal_engine).run(candles)   # long-only premium series
print(compute_metrics(res.trades))
```

## Going live (do this deliberately)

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

## Tests

```bash
pytest -q        # ~97 tests covering indicators, strategies, trailing SL,
                 # risk, execution, the engine loop, ML gate, API, and backtest
```