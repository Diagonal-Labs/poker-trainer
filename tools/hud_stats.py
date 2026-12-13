"""Measure HUD-style stats (VPIP, PFR, 3-bet, c-bet, WTSD, ...) for each persona over many hands.

    python tools/hud_stats.py --hands 60000 --seats 6 --json-out out/six.json
    python tools/hud_stats.py --hands 30000 --seats 9 --table solo:nit
    python tools/hud_stats.py --hands 30000 --seats 6 --blinds 5/10

It plays bot-only hands (stacks reset to 100 big blinds every hand) and reads each stat off the hand's
action log, so it needs nothing from the engines beyond what the web table already uses. The default
adherence is each persona's own `chartAdherence`, which is how the bots play in the product.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from pokersim.calibration.simulate import build_bots
from pokersim.game_engine.game import run_until_human_turn, start_hand
from pokersim.game_engine.rules import Action, HandSetup, RulesHand, SeatEntry
from pokersim.storage.persona_library import PersonaLibrary

DATA = Path(__file__).resolve().parent.parent / "data"
SIZE_BINS = ((0.40, "lt40"), (0.60, "40_60"), (0.85, "60_85"), (1.15, "85_115"), (99.0, "gt115"))


def _bin(ratio: float) -> str:
    return next(name for limit, name in SIZE_BINS if ratio < limit)


def _pre_stats(
    c: Counter[tuple[str, str]],
    who: dict[int, str],
    positions: dict[int, str],
    acts: list[tuple[int, Action, float, int]],
    bb: int,
) -> tuple[int | None, set[int]]:
    """Preflop stats. Returns the last raiser and the seats that folded."""
    raises = 0
    limpers = 0
    first_raiser: int | None = None
    second_raiser: int | None = None
    last_raiser: int | None = None
    open_to = 0
    folded: set[int] = set()
    acted_voluntarily = False
    seen: set[tuple[int, int]] = set()  # (seat, raise level) already counted
    for seat, a, _pot, _ in acts:
        p = who[seat]
        pos = positions[seat]
        key = (seat, raises)
        first_look = key not in seen
        seen.add(key)
        if a.kind == "fold":
            folded.add(seat)
        if raises == 0 and pos != "BB" and first_look:
            c[p, "limp_opp"] += 1
            if a.kind == "call":
                c[p, "limp"] += 1
            if limpers == 0:
                c[p, "rfi_opp"] += 1
                if a.kind in ("bet", "raise"):
                    c[p, "rfi"] += 1
                    if pos in ("CO", "BTN", "SB") and not acted_voluntarily:
                        c[p, "steal_opp"] += 1
                        c[p, "steal"] += 1
                elif pos in ("CO", "BTN", "SB") and not acted_voluntarily:
                    c[p, "steal_opp"] += 1
        elif raises == 1 and first_look and seat != first_raiser:
            c[p, "threebet_opp"] += 1
            c[p, "fold_to_open"] += int(a.kind == "fold")
            c[p, "cold_call_open"] += int(a.kind == "call")
            if a.kind in ("bet", "raise"):
                c[p, "threebet"] += 1
                c[p, "threebet_size_sum"] += int(100 * a.amount / max(open_to, 1))
                c[p, "threebet_size_n"] += 1
            if (
                pos == "BB"
                and first_raiser is not None
                and positions[first_raiser]
                in (
                    "CO",
                    "BTN",
                    "SB",
                )
            ):
                c[p, "bb_vs_steal_opp"] += 1
                c[p, "bb_vs_steal_fold"] += int(a.kind == "fold")
        elif raises == 2 and first_look and seat == first_raiser:
            c[p, "f3b_opp"] += 1
            c[p, "f3b_fold"] += int(a.kind == "fold")
            c[p, "f3b_call"] += int(a.kind == "call")
            c[p, "fourbet"] += int(a.kind in ("bet", "raise"))
        elif raises == 3 and first_look and seat == second_raiser:
            c[p, "f4b_opp"] += 1
            c[p, "f4b_fold"] += int(a.kind == "fold")
        if a.kind == "call":
            if raises == 0:
                limpers += 1
            acted_voluntarily = True
        if a.kind in ("bet", "raise"):
            acted_voluntarily = True
            raises += 1
            last_raiser = seat
            if raises == 1:
                first_raiser = seat
                open_to = a.amount
                c[p, "open_size_sum"] += int(10 * a.amount / bb)
                c[p, "open_size_n"] += 1
            elif raises == 2:
                second_raiser = seat
    return last_raiser, folded


def _post_stats(
    c: Counter[tuple[str, str]],
    who: dict[int, str],
    acts: dict[str, list[tuple[int, Action, float, int]]],
    aggressor: int | None,
) -> None:
    flop_cbet = False
    for street in ("flop", "turn", "river"):
        bets = 0
        bettor: int | None = None
        checked: set[int] = set()
        xr_done: set[int] = set()
        seen: set[tuple[int, int]] = set()
        for seat, a, pot, _ in acts.get(street, []):
            p = who[seat]
            first_look = (seat, bets) not in seen
            seen.add((seat, bets))
            if a.kind in ("bet", "raise"):
                c[p, "aggr"] += 1
                c[p, f"aggr_{street}"] += 1
                if bets == 0 and pot > 0:
                    c[p, f"size_{street}_{_bin(a.amount / pot)}"] += 1
                    c[p, f"size_{street}_n"] += 1
            elif a.kind == "call":
                c[p, "calls"] += 1
                c[p, f"calls_{street}"] += 1
            elif a.kind == "fold":
                c[p, "post_folds"] += 1
                c[p, f"folds_{street}"] += 1
            if street == "flop" and bets == 0 and seat == aggressor and first_look:
                c[p, "cbet_opp"] += 1
                if a.kind == "bet":
                    c[p, "cbet"] += 1
                    flop_cbet = True
            if street == "turn" and bets == 0 and seat == aggressor and first_look and flop_cbet:
                c[p, "barrel_opp"] += 1
                c[p, "barrel"] += int(a.kind == "bet")
            if bets >= 1 and bettor == aggressor and seat != aggressor and first_look:
                if street == "flop" and flop_cbet and bets == 1:
                    c[p, "f2cbet_opp"] += 1
                    c[p, "f2cbet"] += int(a.kind == "fold")
                    c[p, "raise_cbet"] += int(a.kind == "raise")
                if street == "turn" and flop_cbet and bets == 1:
                    c[p, "f2barrel_opp"] += 1
                    c[p, "f2barrel"] += int(a.kind == "fold")
            if bets >= 1 and first_look:
                c[p, f"facing_bet_{street}"] += 1
                c[p, f"fold_facing_{street}"] += int(a.kind == "fold")
            if street == "flop" and bets >= 1 and seat in checked and seat not in xr_done:
                xr_done.add(seat)
                c[p, "xr_opp"] += 1
                c[p, "xr"] += int(a.kind == "raise")
            if a.kind == "check":
                checked.add(seat)
            if a.kind in ("bet", "raise"):
                bets += 1
                bettor = seat


def play_range(
    persona_ids: list[str],
    first: int,
    last: int,
    seed: int,
    adherence: float | None,
    blinds: tuple[int, int],
) -> dict[str, int]:
    sb, bb = blinds
    library = PersonaLibrary(DATA)
    bots = build_bots(library, persona_ids, adherence)
    n = len(bots)
    seats = dict(enumerate(bots))
    c: Counter[tuple[str, str]] = Counter()
    for hand_number in range(first, last):
        setup = HandSetup(
            tuple(SeatEntry(i, 100 * bb) for i in range(n)),
            button=hand_number % n,
            small_blind=sb,
            big_blind=bb,
        )
        hand = start_hand(setup, seed, hand_number)
        pots = [hand.snapshot().pot]

        def observe(h: RulesHand, pots: list[int] = pots) -> None:
            pots.append(h.snapshot().pot)

        positions = {s.seat: s.position for s in hand.snapshot().seats}
        run_until_human_turn(hand, seats, seed, hand_number, observe)
        res = hand.result()
        who = {i: b.persona.id for i, b in seats.items()}
        pre: list[tuple[int, Action, float, int]] = []
        post: dict[str, list[tuple[int, Action, float, int]]] = {}
        for i, ((seat, a), street) in enumerate(
            zip(hand.history, hand.history_streets, strict=True)
        ):
            if a.kind not in ("fold", "check", "call", "bet", "raise"):
                continue
            row = (seat, a, float(pots[i]), i)
            if street == "preflop":
                pre.append(row)
            else:
                post.setdefault(street, []).append(row)
        last_raiser, folded_pre = _pre_stats(c, who, positions, pre, bb)
        _post_stats(c, who, post, last_raiser)
        saw_flop = len(res.board) >= 3
        folded_post = {s for rows in post.values() for s, a, _, _ in rows if a.kind == "fold"}
        raised: set[int] = set()
        vpip: set[int] = set()
        for seat, a, _, _ in pre:
            if a.kind in ("bet", "raise"):
                raised.add(seat)
                vpip.add(seat)
            elif a.kind == "call":
                vpip.add(seat)
        for seat, p in who.items():
            pos = positions[seat]
            c[p, "hands"] += 1
            c[p, "net"] += res.payoffs[seat]
            c[p, f"pos_{pos}_hands"] += 1
            c[p, f"pos_{pos}_vpip"] += int(seat in vpip)
            c[p, f"pos_{pos}_pfr"] += int(seat in raised)
            c[p, "vpip"] += int(seat in vpip)
            c[p, "pfr"] += int(seat in raised)
            if saw_flop and seat not in folded_pre:
                c[p, "saw_flop"] += 1
                if seat not in folded_post:
                    c[p, "pot_to_flop_end"] += 1
                sd = seat in res.shown
                c[p, "wtsd"] += int(sd)
                c[p, "wwsf"] += int(res.payoffs[seat] > 0)
                if sd:
                    c[p, "wsd"] += int(res.payoffs[seat] > 0)
    return {f"{p}|{k}": v for (p, k), v in c.items()}


def run(
    persona_ids: list[str],
    hands: int,
    seed: int,
    adherence: float | None,
    blinds: tuple[int, int],
    workers: int,
) -> dict[str, dict[str, int]]:
    step = -(-hands // (workers * 4)) or 1
    ranges = [(a, min(a + step, hands)) for a in range(0, hands, step)]
    total: Counter[str] = Counter()
    with ProcessPoolExecutor(workers) as pool:
        for f in [
            pool.submit(play_range, persona_ids, a, b, seed, adherence, blinds) for a, b in ranges
        ]:
            total.update(f.result())
    out: dict[str, dict[str, int]] = {}
    for key, v in total.items():
        persona, stat = key.split("|", 1)
        out.setdefault(persona, {})[stat] = v
    return out


def pc(n: int, d: int) -> float:
    return 100.0 * n / d if d else float("nan")


def derived(s: dict[str, int]) -> dict[str, float]:
    g = s.get
    aggr, calls = g("aggr", 0), g("calls", 0)
    out = {
        "hands": float(g("hands", 0)),
        "vpip": pc(g("vpip", 0), g("hands", 0)),
        "pfr": pc(g("pfr", 0), g("hands", 0)),
        "limp": pc(g("limp", 0), g("limp_opp", 0)),
        "rfi": pc(g("rfi", 0), g("rfi_opp", 0)),
        "steal": pc(g("steal", 0), g("steal_opp", 0)),
        "cold_call": pc(g("cold_call_open", 0), g("threebet_opp", 0)),
        "threebet": pc(g("threebet", 0), g("threebet_opp", 0)),
        "fold_to_3b": pc(g("f3b_fold", 0), g("f3b_opp", 0)),
        "fourbet": pc(g("fourbet", 0), g("f3b_opp", 0)),
        "fold_to_4b": pc(g("f4b_fold", 0), g("f4b_opp", 0)),
        "bb_fold_vs_steal": pc(g("bb_vs_steal_fold", 0), g("bb_vs_steal_opp", 0)),
        "saw_flop": pc(g("saw_flop", 0), g("hands", 0)),
        "cbet": pc(g("cbet", 0), g("cbet_opp", 0)),
        "barrel": pc(g("barrel", 0), g("barrel_opp", 0)),
        "f2cbet": pc(g("f2cbet", 0), g("f2cbet_opp", 0)),
        "f2barrel": pc(g("f2barrel", 0), g("f2barrel_opp", 0)),
        "xr": pc(g("xr", 0), g("xr_opp", 0)),
        "af": aggr / calls if calls else float("inf"),
        "afq": pc(aggr, aggr + calls + g("post_folds", 0)),
        "wtsd": pc(g("wtsd", 0), g("saw_flop", 0)),
        "wsd": pc(g("wsd", 0), g("wtsd", 0)),
        "wwsf": pc(g("wwsf", 0), g("saw_flop", 0)),
        "bb100": 100.0 * g("net", 0) / max(g("hands", 0), 1),  # in chips; divide by bb in caller
        "open_size_bb": g("open_size_sum", 0) / 10 / max(g("open_size_n", 0), 1),
        "threebet_size_x": g("threebet_size_sum", 0) / 100 / max(g("threebet_size_n", 0), 1),
    }
    for street in ("flop", "turn", "river"):
        out[f"fold_facing_{street}"] = pc(
            g(f"fold_facing_{street}", 0), g(f"facing_bet_{street}", 0)
        )
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--hands", type=int, default=20000)
    ap.add_argument("--seats", type=int, default=6)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--table", default="mixed", help="mixed or solo:<persona id>")
    ap.add_argument("--blinds", default="1/2")
    ap.add_argument("--adherence", choices=["chart", "preset"], default="preset")
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--json-out", type=Path)
    args = ap.parse_args()

    library = PersonaLibrary(DATA)
    sb, bb = (int(x) for x in args.blinds.split("/"))
    if args.table.startswith("solo:"):
        ids = [args.table.split(":", 1)[1]] * args.seats
    else:
        everyone = library.persona_ids()
        ids = [everyone[i % len(everyone)] for i in range(args.seats)]
    start = time.time()
    raw = run(
        ids,
        args.hands,
        args.seed,
        1.0 if args.adherence == "chart" else None,
        (sb, bb),
        args.workers,
    )
    print(f"{args.hands} hands, {args.seats} seats, {args.blinds}, {time.time() - start:.0f}s")
    cols = [
        "vpip",
        "pfr",
        "limp",
        "threebet",
        "fold_to_3b",
        "cbet",
        "f2cbet",
        "af",
        "afq",
        "wtsd",
        "wsd",
    ]
    print(f"{'persona':<14}" + "".join(f"{c:>11}" for c in cols))
    for persona, stats in sorted(raw.items()):
        d = derived(stats)
        print(f"{persona:<14}" + "".join(f"{d[c]:>11.1f}" for c in cols))
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        meta = {
            "seats": args.seats,
            "blinds": args.blinds,
            "table": args.table,
            "hands": args.hands,
        }
        args.json_out.write_text(json.dumps({"meta": meta, "raw": raw}, indent=1))


if __name__ == "__main__":
    main()
