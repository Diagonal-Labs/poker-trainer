"""The solver reference the coach compares against: data sanity and lookup."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pokersim.decision_engine.preflop import all_hand_classes, combos
from pokersim.decision_engine.solver_reference import (
    Gap,
    Reference,
    find_reference,
    nearest_depth,
)
from pokersim.game_engine.rules import HandSetup, SeatEntry
from tests.helpers import context, new_hand, play

DATA: dict[str, Any] = json.loads(
    (Path(__file__).resolve().parent.parent / "data" / "coach" / "preflop_solver.json").read_text()
)
HANDS = DATA["classes"]


def _freq(node: dict[str, list[float]], action: str) -> float:
    return sum(p * combos(h) for p, h in zip(node[action], HANDS, strict=True)) / 1326


def test_the_data_covers_the_same_hand_classes_as_the_app() -> None:
    assert sorted(HANDS) == sorted(all_hand_classes())
    assert {int(d) for d in DATA["depths"]} >= {20, 40, 100}


def test_every_hand_has_a_probability_mix_that_adds_up() -> None:
    for nodes in DATA["depths"].values():
        for name, node in nodes.items():
            actions = [a for a in node if a != "reach"]
            assert "fold" in actions or name.startswith("vs_limp"), name
            assert len(node["reach"]) == len(HANDS), name
            for i in range(len(HANDS)):
                assert sum(node[a][i] for a in actions) == pytest.approx(1.0, abs=0.03), name


def test_open_ranges_widen_towards_the_button_and_premiums_always_raise() -> None:
    for depth, nodes in DATA["depths"].items():
        freqs = [_freq(nodes[f"open|{p}|"], "raise") for p in ("UTG", "HJ", "CO", "BTN")]
        assert freqs == sorted(freqs), depth
        for pos in ("UTG", "HJ", "CO", "BTN"):
            node = nodes[f"open|{pos}|"]
            assert node["raise"][HANDS.index("AA")] >= 0.9, (depth, pos)
            assert node["raise"][HANDS.index("72o")] <= 0.1, (depth, pos)
    ranges = DATA["depths"]["100"]
    assert 0.10 < _freq(ranges["open|UTG|"], "raise") < 0.28  # a real 6-max solver opens about 17%
    assert 0.30 < _freq(ranges["open|BTN|"], "raise") < 0.60


def test_the_big_blind_defends_wider_against_a_late_open_than_an_early_one() -> None:
    nodes = DATA["depths"]["100"]
    vs_btn = nodes["vs_raise|BB|BTN"]
    vs_utg = nodes["vs_raise|BB|UTG"]
    assert _freq(vs_btn, "fold") < _freq(vs_utg, "fold")
    assert vs_btn["raise"][HANDS.index("AA")] >= 0.5 or vs_btn["call"][HANDS.index("AA")] >= 0.5


def test_the_nearest_depth_is_picked_on_a_ratio_scale() -> None:
    assert nearest_depth([20, 40, 100], 100) == 100
    assert nearest_depth([20, 40, 100], 28) == 20  # closer to 20 than 40 by ratio
    assert nearest_depth([20, 40, 100], 75) == 100
    assert nearest_depth([20, 40, 100], 5) is None  # push or fold, not covered


def _hero_hand(wanted: str, seat: int):  # type: ignore[no-untyped-def]
    from pokersim.decision_engine.preflop import hand_class

    for seed in range(1, 4000):
        hand = new_hand(seed=seed)
        if hand_class(hand.hole_cards(seat)) == wanted:
            return hand
    raise AssertionError("no seed")


def test_an_unopened_pot_looks_up_the_open_node() -> None:
    ref = find_reference(context(_hero_hand("AKs", 2)), DATA)
    assert isinstance(ref, Reference)
    assert (ref.spot, ref.hero, ref.villain, ref.depth) == ("open", "UTG", None, 100)
    assert ref.probabilities["raise"] > 0.9 and ref.probabilities["fold"] < 0.1


def test_facing_a_raise_uses_the_raisers_position() -> None:
    hand = new_hand()
    play(hand, "raise", "fold", "fold", "fold")  # UTG opens to the minimum; HJ, CO and BTN fold
    ref = find_reference(context(hand), DATA)  # the small blind acts
    assert isinstance(ref, Reference)
    assert (ref.spot, ref.hero, ref.villain) == ("vs_raise", "SB", "UTG")
    assert set(ref.probabilities) == {"3bet", "call", "fold"}


def test_pots_the_solver_does_not_model_have_no_reference() -> None:
    limped = new_hand()
    play(limped, "call")  # UTG limps
    gap = find_reference(context(limped), DATA)
    assert isinstance(gap, Gap) and "limp" in gap.reason

    multiway = new_hand()
    play(multiway, "raise", "call")  # UTG opens and HJ flat-calls
    gap = find_reference(context(multiway), DATA)
    assert isinstance(gap, Gap) and "multiway" in gap.reason

    short = new_hand(HandSetup(tuple(SeatEntry(i, 20) for i in range(6)), button=5))
    gap = find_reference(context(short), DATA)  # 10 big blinds deep
    assert isinstance(gap, Gap) and "stack" in gap.reason

    five = new_hand(HandSetup(tuple(SeatEntry(i, 200) for i in range(5)), button=4))
    gap = find_reference(context(five), DATA)
    assert isinstance(gap, Gap) and "six-handed" in gap.reason
