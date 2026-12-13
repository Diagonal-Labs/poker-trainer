"""The archetype-realism settings: per-street call bonus, call-aware ranges, line-aware fold equity.

See docs/archetype_validation.md for the measurements behind them.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from pokersim.calibration.simulate import build_bots
from pokersim.decision_engine.decision_state import (
    RangeNarrowing,
    build_state,
    opponent_ranges,
    postflop_calls,
)
from pokersim.decision_engine.scoring import call_bonus, fold_equity
from pokersim.storage.persona_library import PersonaLibrary
from tests.helpers import context, new_hand, play

DATA = Path(__file__).resolve().parent.parent / "data"
LIB = PersonaLibrary(DATA)
TUNING = build_bots(LIB, ["solid_regular"], 1.0)[0].tuning


def _turn_context():  # type: ignore[no-untyped-def]
    """BTN and SB limp in, BB checks; SB bets the flop and both call. SB acts on the turn."""
    hand = new_hand()
    play(hand, "fold", "fold", "fold", "call", "call", "check")
    play(hand, "bet", "call", "call")
    ctx = context(hand)
    assert ctx.snapshot.street == "turn"
    return ctx


def test_postflop_calls_counts_calls_on_earlier_streets_only() -> None:
    ctx = _turn_context()
    assert postflop_calls(ctx) == {1: 1, 5: 1}
    state = build_state(ctx, TUNING.narrowing)
    assert {o.seat: o.postflop_calls for o in state.opponents} == {1: 1, 5: 1}


def test_a_postflop_call_narrows_the_range_by_the_data_setting() -> None:
    ctx = _turn_context()
    wide, _ = opponent_ranges(ctx, RangeNarrowing(call_narrows=1.0))
    narrow, _ = opponent_ranges(ctx, RangeNarrowing(call_narrows=0.5))
    assert narrow[5] < wide[5]
    floored, _ = opponent_ranges(ctx, RangeNarrowing(call_narrows=0.01, call_floor=6))
    assert floored[5] >= 6


def test_presets_load_the_narrowing_settings() -> None:
    ranges = LIB.presets()["opponentRanges"]
    assert TUNING.narrowing.call_narrows == ranges["callNarrows"]
    assert TUNING.narrowing.bet_floor == ranges["betFloor"]


def test_fold_equity_shrinks_against_players_who_already_called() -> None:
    state = build_state(_turn_context(), TUNING.narrowing)
    fresh = replace(state, opponents=tuple(replace(o, postflop_calls=0) for o in state.opponents))
    assert fold_equity(state, 0.66, TUNING) < fold_equity(fresh, 0.66, TUNING)
    neutral = replace(TUNING, baseline={**TUNING.baseline, "callerFoldFactor": 1.0})
    assert fold_equity(state, 0.66, neutral) == fold_equity(fresh, 0.66, neutral)


def test_call_bonus_is_set_per_street_with_a_preflop_default() -> None:
    state = build_state(_turn_context(), TUNING.narrowing)
    base = TUNING.baseline
    assert call_bonus(state, TUNING) == base["callBonusTurn"]
    assert call_bonus(replace(state, street="flop"), TUNING) == base["callBonusFlop"]
    assert call_bonus(replace(state, street="preflop"), TUNING) == base["callBonus"]
    bare = replace(TUNING, baseline={k: v for k, v in base.items() if k != "callBonusRiver"})
    assert call_bonus(replace(state, street="river"), bare) == base["callBonus"]
