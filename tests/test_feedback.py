"""Feedback on the human's decisions: preflop chart check and equity."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from pokersim.decision_engine.equity import EquityModel
from pokersim.decision_engine.feedback import chart_name, hero_feedback
from pokersim.decision_engine.preflop import hand_class
from pokersim.game_engine.rules import Action
from pokersim.request_handler.app import create_app
from tests.helpers import context, new_hand

DATA = Path(__file__).resolve().parent.parent / "data"
RANKING = [c["hand"] for c in json.loads((DATA / "hand_ranking.json").read_text())["classes"]]
POLICY = json.loads((DATA / "coach" / "preflop_solver.json").read_text())
MODEL = EquityModel(RANKING)


def _utg_hand(wanted: str):  # type: ignore[no-untyped-def]
    """A fresh six-handed hand where seat 2 (UTG, first to act) holds the wanted hand class."""
    for seed in range(1, 4000):
        hand = new_hand(seed=seed)
        if hand_class(hand.hole_cards(2)) == wanted:
            return hand
    raise AssertionError(f"no seed deals {wanted} to UTG")


def test_raising_aces_under_the_gun_matches_the_chart() -> None:
    ctx = context(_utg_hand("AA"))
    fb = hero_feedback(ctx, Action("raise", 6), MODEL, POLICY)
    assert fb.chart is not None
    assert (fb.chart.spot, fb.chart.position, fb.chart.chosen) == ("open", "UTG", "raise")
    assert fb.chart.depth == 100  # the default table starts everyone at 100 big blinds
    assert fb.chart.verdict == "good"
    assert fb.equity > 0.4  # aces are only about 49% against five wide, unacted ranges


def test_folding_aces_is_off_chart_and_raising_trash_is_too() -> None:
    aces = hero_feedback(context(_utg_hand("AA")), Action("fold"), MODEL, POLICY)
    assert aces.chart is not None and aces.chart.verdict == "off"
    trash = hero_feedback(context(_utg_hand("72o")), Action("raise", 6), MODEL, POLICY)
    assert trash.chart is not None and trash.chart.verdict == "off"
    folded = hero_feedback(context(_utg_hand("72o")), Action("fold"), MODEL, POLICY)
    assert folded.chart is not None and folded.chart.verdict == "good"


def test_a_pending_decision_has_equity_but_no_chart_verdict() -> None:
    fb = hero_feedback(context(_utg_hand("KQs")), None, MODEL, POLICY)
    assert fb.chart is None and fb.action is None
    assert 0 < fb.equity < 1
    assert fb.opponents == 5
    assert fb.required_equity is not None  # the big blind has to be called
    assert 0 < fb.required_equity < 0.5


def test_the_chart_names_match_each_spot() -> None:
    assert chart_name("open", "raise") == "raise" and chart_name("open", "call") == "limp"
    assert chart_name("vs_raise", "raise") == "3bet" and chart_name("vs_raise", "call") == "call"
    assert chart_name("vs_3bet", "raise") == "4bet" and chart_name("vs_raise", "fold") == "fold"


def test_feedback_is_repeatable() -> None:
    ctx = context(_utg_hand("T9s"))
    a = hero_feedback(ctx, Action("call"), EquityModel(RANKING), POLICY)
    b = hero_feedback(ctx, Action("call"), EquityModel(RANKING), POLICY)
    assert a == b


def _seats() -> list[dict[str, object]]:
    styles = ["nit", "dave_station", "lag_regular", "maniac", "solid_regular"]
    return [
        {"seat": i, "personaId": None if i == 0 else styles[i - 1], "stack": 200} for i in range(6)
    ]


def test_the_api_returns_feedback_for_each_of_the_players_decisions() -> None:
    client = TestClient(create_app())
    body: dict[str, object] = {
        "seed": 11,
        "handNumber": 0,
        "button": 5,
        "seats": _seats(),
        "actions": [],
    }
    seen_decisions = 0
    for _ in range(40):
        view = client.post("/api/hand", json=body).json()
        if view["complete"]:
            break
        feedback = view["feedback"]
        kinds = view["legal"]["kinds"] if view["legal"] else []
        if "show" not in kinds:  # showing cards at the end is not a betting decision
            # every decision so far has been acted on, plus the pending one without a verdict
            assert len(feedback) == seen_decisions + 1
            assert all(f["action"] is not None for f in feedback[:-1])
            pending = feedback[-1]
            assert pending["action"] is None and pending["chart"] is None
            assert 0 <= pending["equity"] <= 1
            seen_decisions += 1
        act = "show" if "show" in kinds else "call" if "call" in kinds else "check"
        body["actions"] = [*view["actions"], {"kind": act, "amount": 0}]
    final = client.post("/api/hand", json=body).json()
    preflop = [f for f in final["feedback"] if f["street"] == "preflop"]
    assert preflop and (preflop[0]["chart"] is not None or preflop[0]["chartGap"])
    if preflop[0]["chart"] is not None:
        assert preflop[0]["chart"]["verdict"] in ("good", "mixed", "off")
