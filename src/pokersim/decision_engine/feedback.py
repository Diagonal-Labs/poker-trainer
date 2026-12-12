"""Feedback on the human's decisions: equity against likely ranges, and a preflop reference check.

Equity is estimated against the same range model the bots use (what an opponent's actions so far
suggest they hold), never their real cards. The preflop check compares the player's action with
ranges computed offline by tools/solve_preflop.py for the effective stack depth (see
solver_reference.py for the spots it covers; elsewhere there is no verdict). A mixed spot is
reported as mixed rather than wrong. Pure functions: no files, no global randomness.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pokersim.decision_engine.decision_state import build_state
from pokersim.decision_engine.equity import EquityModel
from pokersim.decision_engine.preflop import SPOT_ACTIONS
from pokersim.decision_engine.solver_reference import Gap, find_reference
from pokersim.game_engine.rules import Action
from pokersim.game_engine.seats import DecisionContext

SAMPLES = 400
GOOD_AT_LEAST = 0.5  # the player's action is the chart's main play
MIXED_AT_LEAST = 0.1  # the chart plays it sometimes


@dataclass(frozen=True)
class ChartCheck:
    spot: str
    position: str  # UTG, HJ, CO, BTN, SB or BB
    villain: str | None  # position of the raiser (or limper) being faced
    depth: int  # the solved stack depth, in big blinds, the reference comes from
    hand: str
    chosen: str  # the reference's name for what the player did: raise, 3bet, call, limp or fold
    probabilities: dict[str, float]  # the reference mix for this hand, fold included
    verdict: str  # "good", "mixed" or "off"


@dataclass(frozen=True)
class HeroFeedback:
    street: str
    hole: tuple[str, str]
    board: tuple[str, ...]
    equity: float  # chance to win, ties half, against the ranges the opponents' actions suggest
    opponents: int
    pot: int
    to_call: int
    required_equity: (
        float | None
    )  # equity needed for a call to break even; None when nothing to call
    action: Action | None  # None while the decision is still pending
    chart: ChartCheck | None  # preflop only, and only once the player has acted
    chart_gap: str | None = None  # why there is no reference for this preflop spot, if so


def chart_name(spot: str, kind: str) -> str:
    """The chart's name for a table action in a spot: raise/3bet/..., call/limp, or fold."""
    raise_name, passive_name = SPOT_ACTIONS[spot]
    if kind in ("bet", "raise"):
        return raise_name
    if kind in ("check", "call"):
        return passive_name
    return "fold"


def check_chart(
    ctx: DecisionContext, action: Action, reference: dict[str, Any]
) -> ChartCheck | Gap:
    ref = find_reference(ctx, reference)
    if isinstance(ref, Gap):
        return ref
    chosen = chart_name(ref.spot, action.kind)
    share = ref.probabilities.get(chosen, 0.0)
    verdict = "good" if share >= GOOD_AT_LEAST else "mixed" if share >= MIXED_AT_LEAST else "off"
    return ChartCheck(
        ref.spot, ref.hero, ref.villain, ref.depth, ref.hand, chosen, ref.probabilities, verdict
    )


def hero_feedback(
    ctx: DecisionContext, action: Action | None, model: EquityModel, reference: dict[str, Any]
) -> HeroFeedback:
    """Feedback for one decision of the human. ``action`` is None while they have yet to act."""
    state = build_state(ctx)
    buckets = tuple(o.range_percent for o in state.opponents)
    equity = model.equity(state.hole, state.board, buckets, SAMPLES) if buckets else 1.0
    required = state.to_call / (state.pot + state.to_call) if state.to_call > 0 else None
    chart = None
    gap = None
    if action is not None and state.street == "preflop":
        checked = check_chart(ctx, action, reference)
        if isinstance(checked, Gap):
            gap = checked.reason
        else:
            chart = checked
    return HeroFeedback(
        street=state.street,
        hole=state.hole,
        board=state.board,
        equity=equity,
        opponents=len(buckets),
        pot=state.pot,
        to_call=state.to_call,
        required_equity=required,
        action=action,
        chart=chart,
        chart_gap=gap,
    )
