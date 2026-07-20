"""Tests for the trailing stop-loss -- including your exact worked example."""
from app.core.config import TrailingConfig
from app.core.enums import ExitReason, OptionType, PositionStatus
from app.engine.trade_manager import TradeManager

CFG = TrailingConfig(initial_sl_points=3.0, activation_points=3.0, trail_gap_points=0.5)


def _open(opt=OptionType.CE):
    tm = TradeManager(cfg=CFG)
    tm.open(symbol="NIFTY24500" + opt.value, option_type=opt, entry_price=100, qty=75)
    return tm


def test_initial_sl_is_97():
    tm = _open()
    assert tm.position.stop_loss == 97
    assert tm.position.highest_price == 100


def test_exact_example_sequence():
    tm = _open()

    # price 101 -> profit 1 < activation, SL stays 97
    assert tm.on_tick(101) is None
    assert tm.position.stop_loss == 97

    # price 103 -> profit 3 hits activation -> SL = 103 - 0.5 = 102.5
    assert tm.on_tick(103) is None
    assert tm.position.stop_loss == 102.5

    # price 105 -> SL = 105 - 0.5 = 104.5
    assert tm.on_tick(105) is None
    assert tm.position.stop_loss == 104.5

    # price 104 -> 104 <= 104.5 -> stop hit
    assert tm.on_tick(104) == ExitReason.SL_HIT


def test_sl_only_ratchets_up():
    tm = _open()
    tm.on_tick(105)                  # SL -> 104.5
    assert tm.position.stop_loss == 104.5
    tm.on_tick(104.6)                # pullback but not a hit; SL must NOT drop
    assert tm.position.stop_loss == 104.5
    assert tm.position.highest_price == 105


def test_initial_stop_can_be_hit_immediately():
    tm = _open()
    assert tm.on_tick(96) == ExitReason.SL_HIT   # 96 <= 97


def test_same_logic_for_pe():
    # A long PE position trails identically -- it's the option's own LTP that matters.
    tm = _open(OptionType.PE)
    assert tm.on_tick(103) is None
    assert tm.position.stop_loss == 102.5
    assert tm.on_tick(105) is None
    assert tm.position.stop_loss == 104.5
    assert tm.on_tick(104) == ExitReason.SL_HIT


def test_close_sets_realized_pnl():
    tm = _open()
    tm.on_tick(105)
    pos = tm.close(exit_price=104.5, reason=ExitReason.SL_HIT)
    assert pos.status == PositionStatus.CLOSED
    assert pos.realized_pnl == (104.5 - 100) * 75