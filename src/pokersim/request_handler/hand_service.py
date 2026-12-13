"""Plays a hand forward for the web table: rebuild it, run the bots, describe what the player sees.

Stateless: the request carries the seed, the setup and every action so far. Bots do not decide again
for actions already taken (the replay applies them), so a hand always comes back the same.
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path

from pokersim.decision_engine.bot_factory import make_bot
from pokersim.decision_engine.bot_seat import BotSeat
from pokersim.decision_engine.equity import EquityModel
from pokersim.decision_engine.feedback import HeroFeedback, hero_feedback
from pokersim.decision_engine.preflop import ChartPolicy
from pokersim.decision_engine.presets import Tuning
from pokersim.game_engine.game import (
    decision_context,
    derive_rng,
    next_button,
    run_until_human_turn,
    start_hand,
)
from pokersim.game_engine.rules import Action, HandSetup, IllegalAction, RulesHand, SeatEntry
from pokersim.game_engine.seats import HumanSeat, Seat
from pokersim.request_handler.models import (
    ActionIn,
    ChartCheckOut,
    EventOut,
    FeedbackOut,
    HandRequest,
    HandResponse,
    LegalOut,
    NextHandOut,
    ResultOut,
    SeatOut,
    SeatTable,
    TableOut,
)
from pokersim.storage.persona_library import PersonaLibrary

REBUY_BB = 100  # a busted seat is topped up to this many big blinds for the next hand
HUMAN_NAME = "You"
REFERENCE_CHART = "l3_solid"  # the chart the player's preflop choices are compared with
REFERENCE_TABLE_SIZE = 6  # the chart is tuned for six-handed play; other sizes get no chart check


class _World:
    """Everything loaded from data/ once: the tables the bots share."""

    def __init__(self, data_dir: Path) -> None:
        self.library = PersonaLibrary(data_dir)
        self.ranking = self.library.hand_ranking()
        self.presets = self.library.presets()
        scales = self.library.bias_scales()
        self.tuning = Tuning.from_data(self.presets, scales)
        self.looseness_scale = scales["looseness"]["classesPerUnit"]
        self.model = EquityModel(self.ranking)  # its cache is pure, so sharing it is safe
        self.reference = ChartPolicy(self.library.chart(REFERENCE_CHART), self.ranking)

    def bot(self, persona_id: str) -> BotSeat:
        persona = self.library.persona(persona_id)
        chart = self.library.chart(persona.preflop.chart)
        return make_bot(
            persona,
            chart,
            self.ranking,
            self.presets,
            self.looseness_scale,
            self.tuning,
            self.model,
        )


@lru_cache(maxsize=4)
def _world(data_dir: Path) -> _World:
    return _World(data_dir)


def personas(data_dir: Path) -> list[dict[str, object]]:
    library = _world(data_dir).library
    out: list[dict[str, object]] = []
    for pid in library.persona_ids():
        p = library.persona(pid)
        out.append({"id": p.id, "name": p.name, "description": p.description})
    return out


def _closeness(bot: BotSeat, street: str) -> float | None:
    """How close the bot's latest decision was (0 obvious, up to 1 a coin flip), used only to pace
    its thinking time. The reasoning itself is never sent to the page."""
    if street == "preflop" and bot.records:
        r = bot.records.pop(0)
        return 1 - max(r.probabilities.values(), default=0.5)
    if street != "preflop" and bot.postflop_records:
        q = bot.postflop_records.pop(0)
        return 1 - max(q.probabilities.values(), default=0.5)
    return None


def _think_ms(bot: BotSeat, closeness: float, rng_value: float) -> int:
    """Pause before a bot acts: its tempo, longer when the decision was close, with some jitter."""
    lo, hi = bot.persona.tempo.minSeconds, bot.persona.tempo.maxSeconds
    share = min(1.0, 0.7 * (closeness / 0.5) + 0.3 * rng_value)
    return round(1000 * (lo + (hi - lo) * share))


def _setup(req: HandRequest) -> HandSetup:
    setup = HandSetup(
        tuple(SeatEntry(s.seat, s.stack) for s in req.seats),
        button=req.button,
        small_blind=req.smallBlind,
        big_blind=req.bigBlind,
    )
    setup.validate()
    return setup


def play(req: HandRequest, data_dir: Path) -> HandResponse:
    """Replay the hand from the request, run bots to the human's turn, and describe the result."""
    world = _world(data_dir)
    setup = _setup(req)
    hero = next(s.seat for s in req.seats if s.personaId is None)
    bots: dict[int, BotSeat] = {
        s.seat: world.bot(s.personaId) for s in req.seats if s.personaId is not None
    }
    seats: Mapping[int, Seat] = {**bots, hero: HumanSeat()}
    actions = [Action(a.kind, a.amount) for a in req.actions]
    seen = len(actions) if req.seen is None else min(req.seen, len(actions))
    tables: dict[int, TableOut] = {}  # event index -> the table right after that action
    hand = start_hand(setup, req.seed, req.handNumber)
    start = before = _table(hand)
    coaching: list[HeroFeedback] = []
    reference = world.reference if len(req.seats) == REFERENCE_TABLE_SIZE else None
    try:
        for i, action in enumerate(actions):
            if i == seen:
                before = _table(hand)
            if hand.phase == "betting" and hand.actor == hero:
                ctx = decision_context(hand, req.seed, req.handNumber)
                coaching.append(hero_feedback(ctx, action, world.model, reference))
            hand.apply(action)
            tables[i] = _table(hand)
    except IllegalAction as exc:
        raise ValueError(str(exc)) from exc
    known = len(hand.history)
    if seen == known:
        before = _table(hand)

    def record(h: RulesHand) -> None:
        tables[len(h.history) - 1] = _table(h)

    step = run_until_human_turn(hand, seats, req.seed, req.handNumber, record)
    if step.waiting_for == hero and hand.phase == "betting":
        ctx = decision_context(hand, req.seed, req.handNumber)
        coaching.append(hero_feedback(ctx, None, world.model, reference))
    deal_order = _deal_order(hand)
    return _describe(
        req,
        hand,
        bots,
        hero,
        known,
        step.waiting_for,
        step.complete,
        seen,
        before,
        tables,
        deal_order,
        coaching,
        start,
        reference is not None,
    )


def _table(hand: RulesHand) -> TableOut:
    snap = hand.snapshot()
    return TableOut(
        street=snap.street,
        board=list(snap.board),
        pot=snap.pot,
        seats=[
            SeatTable(seat=s.seat, stack=s.stack, bet=s.bet, inHand=s.in_hand, allIn=s.all_in)
            for s in snap.seats
        ],
    )


def _deal_order(hand: RulesHand) -> list[int]:
    """Seats clockwise from the small blind to the button, the order a dealer deals in."""
    seats = sorted(s.seat for s in hand.snapshot().seats)
    button = hand.snapshot().button
    after = [x for x in seats if x > button] + [x for x in seats if x <= button]
    return after


def _describe(
    req: HandRequest,
    hand: RulesHand,
    bots: dict[int, BotSeat],
    hero: int,
    known: int,
    waiting_for: int | None,
    complete: bool,
    seen: int,
    before: TableOut,
    tables: dict[int, TableOut],
    deal_order: list[int],
    coaching: list[HeroFeedback],
    start: TableOut,
    has_reference: bool,
) -> HandResponse:
    names = {s.seat: HUMAN_NAME for s in req.seats if s.personaId is None}
    for s in req.seats:
        if s.personaId is not None:
            names[s.seat] = (s.name or "").strip() or bots[s.seat].persona.name
    snap = hand.snapshot()
    result = hand.result() if complete else None
    shown = result.shown if result else {}
    events: list[EventOut] = []
    stacks = {s.seat: s.stack for s in start.seats}  # each seat's stack after the previous action
    for i, ((seat, act), street) in enumerate(zip(hand.history, hand.history_streets, strict=True)):
        think = None
        if i >= known and seat in bots and act.kind in ("fold", "check", "call", "bet", "raise"):
            close = _closeness(bots[seat], street)
            if close is not None:
                jitter = derive_rng(req.seed, req.handNumber, "think", i).random()
                think = _think_ms(bots[seat], close, jitter)
        after = tables[i]
        mine = next(x for x in after.seats if x.seat == seat)
        put = stacks[seat] - mine.stack
        stacks[seat] = mine.stack
        events.append(
            EventOut(
                index=i,
                seat=seat,
                street=street,
                kind=act.kind,
                amount=act.amount,
                put=put,
                potAfter=after.pot,
                thinkMs=think,
                after=after if i >= seen else None,
            )
        )
    persona_of = {s.seat: s.personaId for s in req.seats}
    out_seats: list[SeatOut] = []
    for s in snap.seats:
        cards: list[str] | None = None
        if s.seat == hero:
            cards = list(hand.hole_cards(hero))
        elif s.seat in shown:
            cards = list(shown[s.seat])
        out_seats.append(
            SeatOut(
                seat=s.seat,
                name=names[s.seat],
                style=bots[s.seat].persona.name if s.seat in bots else None,
                personaId=persona_of[s.seat],
                position=s.position,
                stack=s.stack,
                bet=s.bet,
                inHand=s.in_hand,
                allIn=s.all_in,
                isButton=s.seat == snap.button,
                cards=cards,
                peek=list(hand.hole_cards(s.seat))
                if s.seat in req.peek and s.seat != hero
                else None,
            )
        )
    legal = hand.legal() if waiting_for == hero else None
    legal_out = (
        LegalOut(
            kinds=list(legal.kinds),
            callAmount=legal.call_amount,
            minRaiseTo=legal.min_raise_to,
            maxRaiseTo=legal.max_raise_to,
        )
        if legal
        else None
    )
    result_out = next_out = None
    if result is not None:
        result_out = ResultOut(
            payoffs=result.payoffs,
            finalStacks=result.final_stacks,
            wentToShowdown=result.went_to_showdown,
        )
        stacks = {
            seat: (stack if stack > 0 else REBUY_BB * req.bigBlind)
            for seat, stack in result.final_stacks.items()
        }
        next_out = NextHandOut(
            handNumber=req.handNumber + 1,
            button=next_button(list(stacks), req.button),
            stacks=stacks,
        )
    note = None if has_reference else _no_chart_note(len(req.seats))
    return HandResponse(
        actions=[ActionIn(kind=a.kind, amount=a.amount) for a in hand.actions],
        events=events,
        seen=seen,
        before=before,
        dealOrder=deal_order,
        street=snap.street,
        board=list(snap.board),
        pot=snap.pot,
        seats=out_seats,
        hero=hero,
        waitingFor=waiting_for,
        legal=legal_out,
        complete=complete,
        result=result_out,
        next=next_out,
        feedback=[_feedback_out(f, note) for f in coaching],
    )


def _no_chart_note(players: int) -> str:
    return f"No preflop chart reference for {players}-handed tables yet; equity is still shown."


def _feedback_out(f: HeroFeedback, no_chart_note: str | None) -> FeedbackOut:
    chart = f.chart
    return FeedbackOut(
        street=f.street,
        cards=list(f.hole),
        board=list(f.board),
        equity=f.equity,
        opponents=f.opponents,
        pot=f.pot,
        toCall=f.to_call,
        requiredEquity=f.required_equity,
        action=ActionIn(kind=f.action.kind, amount=f.action.amount) if f.action else None,
        chart=ChartCheckOut(
            spot=chart.spot,
            position=chart.position,
            hand=chart.hand,
            chosen=chart.chosen,
            probabilities=chart.probabilities,
            verdict=chart.verdict,  # pyright: ignore[reportArgumentType]
        )
        if chart
        else None,
        chartNote=no_chart_note if f.street == "preflop" and f.action is not None else None,
    )
