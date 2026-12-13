"""Feedback on the human's decisions: equity against likely ranges, and a preflop chart check.

This is a coach, not a solver. Equity is estimated against the same range model the bots use (what
an opponent's actions so far suggest they hold), never their real cards. The preflop check compares
the player's action with a reference chart; a mixed spot (the chart plays two actions) is reported
as mixed rather than wrong. Pure functions: no files, no global randomness.
"""

from __future__ import annotations

from dataclasses import dataclass

from pokersim.decision_engine.decision_state import build_state
from pokersim.decision_engine.equity import EquityModel
from pokersim.decision_engine.preflop import (
    SPOT_ACTIONS,
    ChartPolicy,
    action_probabilities,
    hand_class,
)
from pokersim.decision_engine.spot import find_spot
from pokersim.game_engine.rules import Action
from pokersim.game_engine.seats import DecisionContext

SAMPLES = 400
GOOD_AT_LEAST = 0.5  # the player's action is the chart's main play
MIXED_AT_LEAST = 0.1  # the chart plays it sometimes


@dataclass(frozen=True)
class ChartCheck:
    spot: str
    position: str
    hand: str
    chosen: str  # the chart's name for what the player did: raise, 3bet, call, limp or fold
    probabilities: dict[str, float]  # the chart's mix for this hand, fold included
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


def chart_name(spot: str, kind: str) -> str:
    """The chart's name for a table action in a spot: raise/3bet/..., call/limp, or fold."""
    raise_name, passive_name = SPOT_ACTIONS[spot]
    if kind in ("bet", "raise"):
        return raise_name
    if kind in ("check", "call"):
        return passive_name
    return "fold"


def check_chart(ctx: DecisionContext, action: Action, policy: ChartPolicy) -> ChartCheck | None:
    info = find_spot(ctx)
    try:
        index = policy.rule_index(info.spot, info.position_group)
    except (ValueError, KeyError):
        return None  # the reference chart has nothing for this spot
    hand = hand_class(ctx.hole_cards)
    probs = action_probabilities(
        policy.stated(info.spot, index, hand), SPOT_ACTIONS[info.spot], 1.0
    )
    chosen = chart_name(info.spot, action.kind)
    share = probs.get(chosen, 0.0)
    verdict = "good" if share >= GOOD_AT_LEAST else "mixed" if share >= MIXED_AT_LEAST else "off"
    return ChartCheck(info.spot, info.position_group, hand, chosen, probs, verdict)


def hero_feedback(
    ctx: DecisionContext, action: Action | None, model: EquityModel, policy: ChartPolicy | None
) -> HeroFeedback:
    """Feedback for one decision of the human. ``action`` is None while they have yet to act.

    ``policy`` is the reference chart, or None where there is no sound reference (no chart check).
    """
    state = build_state(ctx)
    buckets = tuple(o.range_percent for o in state.opponents)
    equity = model.equity(state.hole, state.board, buckets, SAMPLES) if buckets else 1.0
    required = state.to_call / (state.pot + state.to_call) if state.to_call > 0 else None
    chart = None
    if action is not None and state.street == "preflop" and policy is not None:
        chart = check_chart(ctx, action, policy)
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
    )
