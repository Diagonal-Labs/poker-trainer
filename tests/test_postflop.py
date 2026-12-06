import random
from pathlib import Path

import pytest

from pokersim.calibration.simulate import build_bots
from pokersim.decision_engine.choose import choose, final_probabilities, softmax
from pokersim.decision_engine.decision import decide_postflop
from pokersim.decision_engine.decision_state import build_state
from pokersim.decision_engine.equity import EquityModel
from pokersim.decision_engine.hand_category import read_hand
from pokersim.decision_engine.scoring import Candidate
from pokersim.decision_engine.sizing import postflop_menu
from pokersim.storage.persona_library import PersonaLibrary
from tests.helpers import context, new_hand, play

DATA = Path(__file__).resolve().parent.parent / "data"
LIB = PersonaLibrary(DATA)
BOTS = {b.persona.id: b for b in build_bots(LIB, LIB.persona_ids(), 1.0)}


def _flop_context():  # type: ignore[no-untyped-def]
    hand = new_hand()
    play(hand, "fold", "fold", "fold", "call", "call", "check")
    assert len(build_state(context(hand)).board) == 3
    return context(hand)


# --- hand reading ---------------------------------------------------------------------------


def test_made_hand_categories() -> None:
    assert read_hand(("As", "Ad"), ("Ah", "7c", "2d")).made == "monster"  # set
    assert read_hand(("Ks", "Qd"), ("Kh", "7c", "2d")).made in ("strong", "medium")
    assert read_hand(("7s", "6d"), ("Ah", "Kc", "2d")).made == "air"
    assert read_hand(("2s", "2d"), ("Ah", "Kc", "9d")).made in ("weak", "medium")


def test_draws_and_board_flags() -> None:
    flush_draw = read_hand(("As", "Ks"), ("2s", "7s", "Jd"))
    assert flush_draw.draw == "strong_draw"
    assert read_hand(("As", "Ks"), ("2c", "7d", "Jh")).draw == "none"
    assert read_hand(("Ac", "Kd"), ("2s", "7s", "Js")).scary_board


# --- equity ---------------------------------------------------------------------------------


def test_equity_is_deterministic_and_ordered() -> None:
    model = EquityModel(LIB.hand_ranking())
    a = model.equity(("As", "Ad"), ("Kh", "7c", "2d"), (30,))
    assert a == EquityModel(LIB.hand_ranking()).equity(("As", "Ad"), ("Kh", "7c", "2d"), (30,))
    assert a > model.equity(("7s", "3d"), ("Kh", "9c", "2d"), (30,))
    assert 0.0 <= a <= 1.0


def test_more_opponents_means_less_equity() -> None:
    model = EquityModel(LIB.hand_ranking())
    board = ("Kh", "7c", "2d")
    assert model.equity(("As", "Kd"), board, (30,)) > model.equity(("As", "Kd"), board, (30, 30))


# --- selector -------------------------------------------------------------------------------

CANDIDATES = [
    Candidate("fold", "fold", 0, 0.0),
    Candidate("call", "call", 0, 0.2),
    Candidate("raise_3x", "raise", 30, 0.5),
    Candidate("raise_allin", "raise", 100, 0.1),
]


def test_probabilities_sum_to_one() -> None:
    probs = final_probabilities(CANDIDATES, 0.1, 0.05)
    assert sum(probs.values()) == pytest.approx(1.0)
    assert set(probs) == {c.id for c in CANDIDATES}


def test_two_step_equals_one_softmax_when_temperatures_match() -> None:
    probs = final_probabilities(CANDIDATES, 0.1, 0.1)
    one = softmax([c.score for c in CANDIDATES], 0.1)
    for c, p in zip(CANDIDATES, one, strict=True):
        assert probs[c.id] == pytest.approx(p)


def test_low_temperature_picks_the_best() -> None:
    rng = random.Random(1)
    picks = {choose(CANDIDATES, 0.001, 0.001, rng)[0].id for _ in range(50)}
    assert picks == {"raise_3x"}


# --- sizing menu ----------------------------------------------------------------------------


def test_menu_is_sorted_unique_and_within_bounds() -> None:
    ctx = _flop_context()
    bot = BOTS["solid_regular"]
    state = build_state(ctx)
    menu = postflop_menu(state, bot.tuning)
    amounts = [o.amount for o in menu]
    assert menu
    assert amounts == sorted(set(amounts))
    assert all(state.legal.min_raise_to <= a <= state.legal.max_raise_to for a in amounts)


def test_deep_stack_does_not_offer_all_in_into_a_small_pot() -> None:
    ctx = _flop_context()
    menu = postflop_menu(build_state(ctx), BOTS["solid_regular"].tuning)
    assert not any(o.id.endswith("allin") for o in menu)  # 200 behind into a 6 pot


# --- the decision ---------------------------------------------------------------------------


@pytest.mark.parametrize("persona_id", sorted(BOTS))
def test_postflop_decision_is_legal_and_has_a_record(persona_id: str) -> None:
    bot = BOTS[persona_id]
    ctx = _flop_context()
    action = decide_postflop(ctx, bot.profile, bot.tuning, bot.model)[0]
    legal = ctx.legal
    assert action.kind in legal.kinds
    if action.kind in ("bet", "raise"):
        assert legal.min_raise_to <= action.amount <= legal.max_raise_to


def test_postflop_decision_is_deterministic_for_a_seed() -> None:
    bot = BOTS["lag_regular"]
    first = decide_postflop(_flop_context(), bot.profile, bot.tuning, bot.model)
    second = decide_postflop(_flop_context(), bot.profile, bot.tuning, bot.model)
    assert first[0] == second[0]
    assert first[1].probabilities == second[1].probabilities


# --- facing big bets (the "everyone folds to an all-in" fix) --------------------------------


class _Shover:
    """Calls preflop, then shoves the first time it can bet on the flop."""

    def act(self, ctx):  # type: ignore[no-untyped-def]
        from pokersim.game_engine.rules import Action

        kinds = ctx.legal.kinds
        if "show" in kinds:
            return Action("show")
        if ctx.snapshot.street == "flop" and ("bet" in kinds or "raise" in kinds):
            return Action("bet" if "bet" in kinds else "raise", ctx.legal.max_raise_to)
        return Action("check" if "check" in kinds else "call")


def _shove_call_rate(persona_id: str, hands: int = 150) -> tuple[float, int]:
    from pokersim.game_engine.game import run_until_human_turn, start_hand
    from pokersim.game_engine.rules import HandSetup, SeatEntry

    calls = total = 0
    for n in range(hands):
        bots = build_bots(LIB, [persona_id] * 5, None)
        seats = {0: _Shover(), **{i + 1: b for i, b in enumerate(bots)}}
        setup = HandSetup(tuple(SeatEntry(i, 200) for i in range(6)), button=n % 6)
        hand = start_hand(setup, 5, n)
        run_until_human_turn(hand, seats, 5, n)
        for bot in bots:
            for r in bot.postflop_records:
                if r.street == "flop" and r.state.to_call >= 50:
                    total += 1
                    calls += r.action.kind == "call"
    return calls / max(total, 1), total


@pytest.mark.parametrize("persona_id", sorted(BOTS))
def test_every_persona_sometimes_calls_a_flop_shove_but_not_always(persona_id: str) -> None:
    rate, total = _shove_call_rate(persona_id)
    assert total > 100
    assert 0.03 < rate < 0.7


def test_a_nit_calls_a_shove_less_than_a_station() -> None:
    assert _shove_call_rate("nit")[0] < _shove_call_rate("dave_station")[0]


def test_perceived_price_is_a_share_of_the_pot_including_the_bet() -> None:
    from pokersim.game_engine.game import run_until_human_turn, start_hand
    from pokersim.game_engine.rules import HandSetup, SeatEntry

    # solid_regular is Level 3 (money dial 3), so its price has no dollar-feel term
    seen = []
    for n in range(60):
        bots = build_bots(LIB, ["solid_regular"] * 5, None)
        seats = {0: _Shover(), **{i + 1: b for i, b in enumerate(bots)}}
        setup = HandSetup(tuple(SeatEntry(i, 200) for i in range(6)), button=n % 6)
        hand = start_hand(setup, 5, n)
        run_until_human_turn(hand, seats, 5, n)
        seen += [r for b in bots for r in b.postflop_records if r.state.to_call >= 50]
    assert seen
    for r in seen:
        s = r.state
        assert r.perception.call_cost == pytest.approx(s.to_call / s.pot)
        assert r.perception.call_cost <= 1.0


# --- a bot that forgot its chart (preflop through the pipeline) -----------------------------


def test_a_forgetful_bot_reads_a_starting_hand_by_its_rank() -> None:
    from pokersim.decision_engine.perception import _preflop_reading  # pyright: ignore

    ctx = _flop_context()
    state = build_state(ctx)
    bot = BOTS["dave_station"]
    from dataclasses import replace

    pair = replace(state, hole=("As", "Ad"), board=())
    junk = replace(state, hole=("7s", "2d"), board=())
    assert _preflop_reading(pair, bot.tuning, bot.model).made == "monster"
    assert _preflop_reading(junk, bot.tuning, bot.model).made == "air"


def test_a_level_3_forgetful_bot_has_more_equity_with_aces_than_with_junk() -> None:
    from dataclasses import replace

    from pokersim.decision_engine.perception import perceive

    bot = BOTS["solid_regular"]
    state = build_state(_flop_context())
    aces = perceive(
        replace(state, hole=("As", "Ad"), board=()),
        bot.profile,
        bot.tuning,
        bot.model,
        random.Random(1),
    )
    junk = perceive(
        replace(state, hole=("7s", "2d"), board=()),
        bot.profile,
        bot.tuning,
        bot.model,
        random.Random(1),
    )
    assert aces.equity > junk.equity + 0.2
