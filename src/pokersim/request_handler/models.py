"""Request and response shapes for the hand endpoint (Pydantic, since they are the API edge)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SeatIn(_Model):
    seat: int = Field(ge=0, le=9)
    personaId: str | None = None  # the playing style; None marks the human seat
    name: str | None = Field(default=None, max_length=20)  # who sits there; style is separate
    stack: int = Field(gt=0)


class ActionIn(_Model):
    kind: Literal["fold", "check", "call", "bet", "raise", "show", "muck", "runout"]
    amount: int = 0


class HandRequest(_Model):
    """A whole hand, stateless: the seed, the setup and every action so far."""

    seed: int
    handNumber: int = Field(ge=0)
    button: int
    seats: list[SeatIn] = Field(min_length=2, max_length=10)
    actions: list[ActionIn] = []
    smallBlind: int = Field(default=1, gt=0, le=1000)
    bigBlind: int = Field(default=2, gt=0, le=1000)
    peek: list[int] = []  # seats whose hole cards the player asks to see (a training aid)
    seen: int | None = Field(default=None, ge=0)  # actions the page already shows; default all

    @model_validator(mode="after")
    def _one_human(self) -> HandRequest:
        if sum(1 for s in self.seats if s.personaId is None) != 1:
            raise ValueError("exactly one seat must be the human (personaId null)")
        if self.smallBlind > self.bigBlind:
            raise ValueError("the small blind cannot be larger than the big blind")
        return self


class SeatOut(_Model):
    seat: int
    name: str  # the person's name, shown at the table
    style: str | None  # the playing style (persona) they use; None for the human
    personaId: str | None
    position: str
    stack: int
    bet: int
    inHand: bool
    allIn: bool
    isButton: bool
    cards: list[str] | None  # the human's cards always; others only once shown at showdown
    peek: list[str] | None = None  # cards the player asked to see (the `peek` request field)


class LegalOut(_Model):
    kinds: list[str]
    callAmount: int
    minRaiseTo: int
    maxRaiseTo: int


class SeatTable(_Model):
    seat: int
    stack: int
    bet: int
    inHand: bool
    allIn: bool


class TableOut(_Model):
    """The public table at one moment, for the page to draw between animation steps."""

    street: str
    board: list[str]
    pot: int
    seats: list[SeatTable]


class EventOut(_Model):
    index: int
    seat: int
    street: str
    kind: str
    amount: int
    reason: str | None = None  # why a bot acted; only for actions made in this request
    after: TableOut | None = None  # the table right after this action (for actions not yet seen)
    thinkMs: int | None = None  # how long a bot seems to think first; only for bot actions made now


class ResultOut(_Model):
    payoffs: dict[int, int]
    finalStacks: dict[int, int]
    wentToShowdown: bool


class NextHandOut(_Model):
    handNumber: int
    button: int
    stacks: dict[int, int]


class ChartCheckOut(_Model):
    spot: str  # open, vs_limp, vs_raise, vs_3bet or vs_4bet
    position: str  # UTG, HJ, CO, BTN, SB or BB
    villain: str | None  # position of the raiser (or limper) being faced
    depth: int  # solved stack depth in big blinds the reference comes from
    hand: str  # hand class such as AKo
    chosen: str  # the reference's name for what the player did
    probabilities: dict[str, float]  # the solver reference's mix for this hand, fold included
    verdict: Literal["good", "mixed", "off"]


class FeedbackOut(_Model):
    """Coaching for one of the human's decisions. Equity is against likely ranges."""

    street: str
    cards: list[str]
    board: list[str]
    equity: float
    opponents: int
    pot: int
    toCall: int
    requiredEquity: float | None
    action: ActionIn | None  # None while the decision is pending (no chart verdict is given yet)
    chart: ChartCheckOut | None = None
    chartGap: str | None = None  # why there is no preflop reference for this spot


class HandResponse(_Model):
    actions: list[ActionIn]  # the full list, to send back with the next action
    events: list[EventOut]
    seen: int  # actions the page already had; animate the events from this index on
    before: TableOut  # the table after those seen actions
    dealOrder: list[int]  # seats in the order cards are dealt: small blind first, button last
    street: str
    board: list[str]
    pot: int
    seats: list[SeatOut]
    hero: int
    waitingFor: int | None
    legal: LegalOut | None
    complete: bool
    result: ResultOut | None = None
    next: NextHandOut | None = None
    feedback: list[FeedbackOut] = []  # one per decision of the human so far, in order
