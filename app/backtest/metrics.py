"""Performance metrics from a list of backtest trades.

Produces the standard report you asked for: win rate, profit factor, Sharpe,
max drawdown, expectancy, monthly returns, costs vs gross, and the equity curve.
"""
from collections import defaultdict
from math import sqrt
from typing import Dict, List

from app.backtest.engine import BacktestTrade


def equity_curve(trades: List[BacktestTrade], capital: float) -> List[float]:
    eq = [capital]
    for t in sorted(trades, key=lambda x: x.exit_time):
        eq.append(eq[-1] + t.net_pnl)
    return eq


def max_drawdown(curve: List[float]) -> float:
    peak = curve[0]
    mdd = 0.0
    for v in curve:
        peak = max(peak, v)
        if peak > 0:
            mdd = max(mdd, (peak - v) / peak)
    return mdd


def sharpe_ratio(trades: List[BacktestTrade], capital: float,
                 periods_per_year: int = 252) -> float:
    # daily returns from net pnl grouped by exit date
    daily: Dict = defaultdict(float)
    for t in trades:
        daily[t.exit_time.date()] += t.net_pnl
    rets = [pnl / capital for pnl in daily.values()]
    if len(rets) < 2:
        return 0.0
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    sd = sqrt(var)
    return (mean / sd) * sqrt(periods_per_year) if sd > 0 else 0.0


def monthly_returns(trades: List[BacktestTrade]) -> Dict[str, float]:
    out: Dict[str, float] = defaultdict(float)
    for t in trades:
        out[t.exit_time.strftime("%Y-%m")] += t.net_pnl
    return {k: round(v, 2) for k, v in sorted(out.items())}


def compute_metrics(trades: List[BacktestTrade], capital: float = 100000.0) -> dict:
    n = len(trades)
    if n == 0:
        return {"trades": 0, "note": "no trades generated"}

    wins = [t for t in trades if t.net_pnl > 0]
    losses = [t for t in trades if t.net_pnl <= 0]
    gross_profit = sum(t.net_pnl for t in wins)
    gross_loss = abs(sum(t.net_pnl for t in losses))
    net = sum(t.net_pnl for t in trades)
    total_costs = sum(t.cost for t in trades)

    curve = equity_curve(trades, capital)
    avg_win = gross_profit / len(wins) if wins else 0.0
    avg_loss = gross_loss / len(losses) if losses else 0.0
    win_rate = len(wins) / n

    return {
        "trades": n,
        "wins": len(wins),
        "losses": len(losses),
        "win_rate": round(win_rate, 4),
        "net_pnl": round(net, 2),
        "gross_profit": round(gross_profit, 2),
        "gross_loss": round(gross_loss, 2),
        "total_costs": round(total_costs, 2),
        "profit_factor": round(gross_profit / gross_loss, 2) if gross_loss > 0 else float("inf"),
        "avg_win": round(avg_win, 2),
        "avg_loss": round(avg_loss, 2),
        "expectancy": round(net / n, 2),
        "return_pct": round(net / capital * 100, 2),
        "max_drawdown_pct": round(max_drawdown(curve) * 100, 2),
        "sharpe": round(sharpe_ratio(trades, capital), 2),
        "monthly_returns": monthly_returns(trades),
        "equity_curve": [round(v, 2) for v in curve],
    }