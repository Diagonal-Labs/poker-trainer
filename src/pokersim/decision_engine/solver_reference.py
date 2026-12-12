"""The coach's preflop reference: ranges computed by tools/solve_preflop.py, picked by stack depth.

Pure functions on plain dicts (the file is read by storage). A lookup either returns the reference
mix for the hand or says why there is none: the solver models six-handed pots that stay heads-up,
at the sizes in tools/preflop_tree.py, so limped, multiway and oddly sized pots have no reference.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, NamedTuple

from pokersim.decision_engine.preflop import SPOT_ACTIONS, hand_class
from pokersim.game_engine.rules import Action
from pokersim.game_engine.seats import DecisionContext

SIX_MAX = frozenset({"UTG", "HJ", "CO", "BTN", "SB", "BB"})
MIN_STACK_BB = 12  # shorter than this is push/fold territory, which the solver does not cover
MAX_STACK_BB = 220
MAX_RAISE_TO_BB = {1: 6.0, 2: 25.0}  # larger raises are not the sizes the solver assumed
MIN_REACH = 0.05  # the solver rarely holds this hand in this spot, so it has no advice for it


@dataclass(frozen=True)
class Reference:
    spot: str  # open, vs_limp, vs_raise, vs_3bet or vs_4bet
    hero: str  # UTG, HJ, CO, BTN, SB or BB
    villain: str | None  # the last raiser (or the limper), if any
    depth: int  # the solved stack depth in big blinds that was used
    hand: str
    probabilities: dict[
        str, float
    ]  # chart names (raise, 3bet, call, limp, fold ...), fold included


class _Key(NamedTuple):
    spot: str
    hero: str
    villain: str | None


@dataclass(frozen=True)
class Gap:
    reason: str


def _spot_key(ctx: DecisionContext) -> _Key | Gap:
    snap = ctx.snapshot
    pos = {s.seat: s.position for s in snap.seats}
    if frozenset(pos.values()) != SIX_MAX:
        return Gap("the solver reference covers six-handed tables only")
    if snap.street != "preflop":
        return Gap("the solver reference is preflop only")
    hero = pos[ctx.seat]
    bb = snap.big_blind
    raises: list[tuple[int, Action]] = []
    limpers: list[int] = []
    cold_calls = 0
    for seat, action in ctx.history:
        if action.kind in ("bet", "raise"):
            raises.append((seat, action))
        elif action.kind == "call":
            if raises:
                cold_calls += 1
            else:
                limpers.append(seat)
    if not raises:
        if not limpers:
            return _Key("open", hero, None)
        if len(limpers) == 1 and pos[limpers[0]] == "SB" and hero == "BB":
            return _Key("vs_limp", hero, "SB")
        return Gap("limped pots are not covered by the solver reference")
    if limpers:
        return Gap("a limper is already in the pot, which the solver reference does not cover")
    if cold_calls:
        return Gap("a flat call is already in the pot, so the pot is multiway; no solver reference")
    n = len(raises)
    if n > 3:
        return Gap("no solver reference after a 5-bet")
    last_seat, last = raises[-1]
    cap = MAX_RAISE_TO_BB.get(n)
    if cap is not None and last.amount > cap * bb:
        return Gap("the raise is bigger than the sizes the solver reference assumes")
    if n >= 2 and raises[0][0] != ctx.seat:
        return Gap("a squeeze or cold 4-bet: no solver reference")
    if n == 1 and raises[0][0] == ctx.seat:
        return Gap("no solver reference for this spot")
    spot = {1: "vs_raise", 2: "vs_3bet", 3: "vs_4bet"}[n]
    return _Key(spot, hero, pos[last_seat])


def effective_stack_bb(ctx: DecisionContext) -> float:
    snap = ctx.snapshot
    start = {s.seat: s.stack + s.invested for s in snap.seats if s.in_hand}
    others = [v for seat, v in start.items() if seat != ctx.seat]
    return min(start[ctx.seat], max(others)) / snap.big_blind if others else 0.0


def nearest_depth(depths: list[int], stack_bb: float) -> int | None:
    if not MIN_STACK_BB <= stack_bb <= MAX_STACK_BB or not depths:
        return None
    return min(depths, key=lambda d: abs(math.log(d / stack_bb)))


def find_reference(ctx: DecisionContext, data: dict[str, Any]) -> Reference | Gap:
    """The solver's mix for the acting player's hand, or why there is none."""
    key = _spot_key(ctx)
    if isinstance(key, Gap):
        return key
    spot, hero, villain = key
    stack = effective_stack_bb(ctx)
    depth = nearest_depth(sorted(int(d) for d in data["depths"]), stack)
    if depth is None:
        return Gap(f"no solver reference for an effective stack of {stack:.0f} big blinds")
    name = f"{spot}|{hero}|{villain or ''}"
    node = data["depths"][str(depth)].get(name)
    if node is None:
        return Gap("the solver reference has no entry for this spot")
    hand = hand_class(ctx.hole_cards)
    i = data["classes"].index(hand)
    if node["reach"][i] < MIN_REACH:
        return Gap(f"the solver would rarely reach this spot holding {hand}")
    raise_name, passive_name = SPOT_ACTIONS[spot]
    names = {"raise": raise_name, "call": passive_name, "fold": "fold"}
    probs = {names[a]: float(node[a][i]) for a in node if a != "reach"}
    probs.setdefault("fold", 0.0)  # the big blind may not fold to a limp
    return Reference(spot, hero, villain, depth, hand, probs)
