"""The preflop betting tree used by tools/solve_preflop.py.

Six seats act in the order UTG, HJ, CO, BTN, SB, BB. Simplifications (documented in docs/coach_charts.md):
no limping except the small blind completing, at most four raises (open, 3-bet, 4-bet, all-in), fixed
raise sizes, and no multiway pots: a flat call is allowed only while it keeps exactly two players matched
to the bet, so every showdown is heads-up.
"""

from __future__ import annotations

from dataclasses import dataclass, field

NAMES = ("UTG", "HJ", "CO", "BTN", "SB", "BB")
# order in which seats act after the flop (later is in position); used for who is in position
POST_ORDER = {"SB": 0, "BB": 1, "UTG": 2, "HJ": 3, "CO": 4, "BTN": 5}
BLIND = {"SB": 0.5, "BB": 1.0}
OPEN_TO = 2.5
SB_OPEN_TO = 3.0
JAM_SHARE = 0.45  # a raise to this share of the stack or more is an all-in


@dataclass
class Node:
    kind: str  # "decision", "fold_out" or "showdown"
    key: str  # action history, e.g. "UTG:r2.5/HJ:f/..."
    player: int = -1
    actions: list[str] = field(default_factory=list)  # "fold", "call", "raise"
    children: list[Node] = field(default_factory=list)
    inv: tuple[float, ...] = ()  # chips each seat has put in at a terminal
    pot: float = 0.0
    winner: int = -1  # fold_out
    pair: tuple[int, int] = (-1, -1)  # showdown
    stack: float = 0.0
    nraise: int = 0
    raiser: int = -1


def build(stack: float) -> Node:
    inv = [0.0] * 6
    inv[4], inv[5] = BLIND["SB"], BLIND["BB"]
    return _step(
        stack,
        tuple(inv),
        (False,) * 6,
        [0, 1, 2, 3, 4, 5],
        1.0,
        0,
        5,
        frozenset({5}),
        frozenset(),
        "",
        False,
    )


def _raise_to(stack: float, nraise: int, cur_bet: float, actor: int, raiser: int) -> float:
    """Chips (total, this hand) the actor puts in with a raise; the stack when it is an all-in."""
    if nraise == 0:
        size = SB_OPEN_TO if actor == 4 else OPEN_TO
    elif nraise == 1:
        ip = POST_ORDER[NAMES[actor]] > POST_ORDER[NAMES[raiser]]
        size = cur_bet * (3.0 if ip else 4.0)
    elif nraise == 2:
        size = cur_bet * 2.35
    else:
        return stack
    return stack if size >= JAM_SHARE * stack else size


def _step(
    stack: float,
    inv: tuple[float, ...],
    folded: tuple[bool, ...],
    pending: list[int],
    cur_bet: float,
    nraise: int,
    raiser: int,
    matched: frozenset[int],
    called: frozenset[int],
    key: str,
    jammed: bool,
) -> Node:
    alive = [i for i in range(6) if not folded[i]]
    if len(alive) == 1:
        return Node("fold_out", key, inv=inv, pot=sum(inv), winner=alive[0], stack=stack)
    if not pending:
        assert len(matched) == 2, key
        a, b = sorted(matched)
        return Node("showdown", key, inv=inv, pot=sum(inv), pair=(a, b), stack=stack)
    actor = pending[0]
    rest = pending[1:]
    name = NAMES[actor]
    actions: list[str] = []
    children: list[Node] = []

    def add(label: str, node: Node) -> None:
        actions.append(label)
        children.append(node)

    # fold (not for a big blind with nothing to call)
    free_check = actor == 5 and nraise == 0 and cur_bet == 1.0
    if not free_check:
        nf = (*folded[:actor], True, *folded[actor + 1 :])
        add(
            "fold",
            _step(
                stack,
                inv,
                nf,
                rest,
                cur_bet,
                nraise,
                raiser,
                matched,
                called,
                key + f"{name}:f/",
                jammed,
            ),
        )
    # call / check
    can_call = False
    if free_check:
        can_call = True
    elif nraise == 0:
        can_call = actor == 4  # only the small blind completes
    else:
        can_call = len(matched) < 2 and actor not in matched
    if can_call:
        ninv = (*inv[:actor], min(cur_bet, stack), *inv[actor + 1 :])
        add(
            "call",
            _step(
                stack,
                ninv,
                folded,
                rest,
                cur_bet,
                nraise,
                raiser,
                matched | {actor},
                called | {actor},
                key + f"{name}:c/",
                jammed,
            ),
        )
    # raise
    can_raise = (
        nraise < 4 and not jammed and (actor not in called or free_check) and cur_bet < stack
    )
    if can_raise:
        to = _raise_to(stack, nraise, cur_bet, actor, raiser)
        if to > cur_bet:
            ninv = (*inv[:actor], to, *inv[actor + 1 :])
            order = [(actor + k) % 6 for k in range(1, 6)]
            npending = [i for i in order if not folded[i]]
            label_to = "jam" if to >= stack else f"{to:g}"
            add(
                "raise",
                _step(
                    stack,
                    ninv,
                    folded,
                    npending,
                    to,
                    nraise + 1,
                    actor,
                    frozenset({actor}),
                    called,
                    key + f"{name}:r{label_to}/",
                    to >= stack,
                ),
            )
    return Node(
        "decision",
        key,
        player=actor,
        actions=actions,
        children=children,
        nraise=nraise,
        raiser=raiser,
        stack=stack,
    )


def count(node: Node) -> tuple[int, int]:
    d, t = (1, 0) if node.kind == "decision" else (0, 1)
    for c in node.children:
        a, b = count(c)
        d, t = d + a, t + b
    return d, t


if __name__ == "__main__":
    import sys

    sys.setrecursionlimit(10000)
    for s in (20.0, 40.0, 100.0):
        print(s, count(build(s)))
