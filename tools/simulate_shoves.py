"""How often does each persona call an all-in? A calibration check for big bets.

A scripted player calls preflop and then moves all-in at its first chance on the chosen street (or
shoves preflop). Five copies of one persona sit at the other seats; the script counts how often they
call the shove. Hands are random, so this is the call rate against a wide shoving range.

    python tools/simulate_shoves.py flop 300
    python tools/simulate_shoves.py preflop 300
    python tools/simulate_shoves.py turn 300 --by-category
"""

from __future__ import annotations

import argparse
import collections
from pathlib import Path

from pokersim.calibration.simulate import build_bots
from pokersim.game_engine.game import run_until_human_turn, start_hand
from pokersim.game_engine.rules import Action, HandSetup, SeatEntry
from pokersim.game_engine.seats import DecisionContext
from pokersim.storage.persona_library import PersonaLibrary

DATA = Path(__file__).resolve().parent.parent / "data"


class Shover:
    def __init__(self, street: str) -> None:
        self.street = street

    def act(self, ctx: DecisionContext) -> Action | None:
        kinds = ctx.legal.kinds
        if "show" in kinds:
            return Action("show")
        can_bet = "bet" in kinds or "raise" in kinds
        if can_bet and (self.street == "preflop" or ctx.snapshot.street == self.street):
            return Action("bet" if "bet" in kinds else "raise", ctx.legal.max_raise_to)
        return Action("check" if "check" in kinds else "call")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("street", choices=["preflop", "flop", "turn", "river"])
    parser.add_argument("hands", type=int, nargs="?", default=300, help="hands per persona")
    parser.add_argument(
        "--by-category", action="store_true", help="split by the bot's hand category"
    )
    args = parser.parse_args()
    library = PersonaLibrary(DATA)
    totals: dict[str, list[int]] = collections.defaultdict(lambda: [0, 0])
    by_category: dict[tuple[str, str], list[int]] = collections.defaultdict(lambda: [0, 0])
    for persona_id in library.persona_ids():
        for n in range(args.hands):
            bots = build_bots(library, [persona_id] * 5, None)
            seats = {0: Shover(args.street), **{i + 1: b for i, b in enumerate(bots)}}
            setup = HandSetup(tuple(SeatEntry(i, 200) for i in range(6)), button=n % 6)
            hand = start_hand(setup, 77, n)
            run_until_human_turn(hand, seats, 77, n)
            for bot in bots:
                if args.street == "preflop":
                    for r in bot.records:
                        if r.to_call >= 100:
                            totals[persona_id][1] += 1
                            totals[persona_id][0] += r.action.kind == "call"
                    continue
                for q in bot.postflop_records:
                    if q.street == args.street and q.state.to_call >= 50:
                        called = q.action.kind == "call"
                        totals[persona_id][1] += 1
                        totals[persona_id][0] += called
                        cell = by_category[(persona_id, q.perception.category)]
                        cell[1] += 1
                        cell[0] += called
    print(f"call rate facing a shove on {args.street}")
    for persona_id in library.persona_ids():
        calls, total = totals[persona_id]
        print(f"{persona_id:<15}{total:>6} decisions   call {100 * calls / max(total, 1):5.1f}%")
    if args.by_category:
        for (persona_id, category), (calls, total) in sorted(by_category.items()):
            print(f"  {persona_id:<14}{category:<12}{total:>5}  call {100 * calls / total:5.1f}%")


if __name__ == "__main__":
    main()
