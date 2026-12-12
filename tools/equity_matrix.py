"""Monte Carlo all-in equity of every hand class against every other (eval7), seeded.

Writes data/coach/equity_matrix.json: rows and columns follow data/hand_ranking.json's class order.
"""

from __future__ import annotations

import itertools
import json
import random
import sys
from multiprocessing import Pool
from pathlib import Path

import eval7

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = 3000
SEED = 20260612
SUITS = "shdc"


def combos_of(hand: str) -> list[tuple[str, str]]:
    if len(hand) == 2:
        return [(hand[0] + a, hand[1] + b) for a, b in itertools.combinations(SUITS, 2)]
    if hand[2] == "s":
        return [(hand[0] + s, hand[1] + s) for s in SUITS]
    return [(hand[0] + a, hand[1] + b) for a in SUITS for b in SUITS if a != b]


def _row(args: tuple[int, list[str]]) -> tuple[int, list[float]]:
    i, classes = args
    rng = random.Random(SEED * 1000 + i)
    cards = {c: eval7.Card(c) for c in (r + s for r in "23456789TJQKA" for s in SUITS)}
    deck_all = list(cards)
    mine = combos_of(classes[i])
    out = [0.0] * len(classes)
    for j in range(i, len(classes)):
        theirs = combos_of(classes[j])
        total = 0.0
        n = 0
        while n < SAMPLES:
            a = rng.choice(mine)
            b = rng.choice(theirs)
            if set(a) & set(b):
                continue
            dead = set(a) | set(b)
            board = rng.sample([c for c in deck_all if c not in dead], 5)
            ha = [cards[c] for c in a] + [cards[c] for c in board]
            hb = [cards[c] for c in b] + [cards[c] for c in board]
            x, y = eval7.evaluate(ha), eval7.evaluate(hb)
            total += 1.0 if x > y else 0.5 if x == y else 0.0
            n += 1
        out[j] = total / SAMPLES
    return i, out


def main() -> None:
    ranking = json.loads((ROOT / "data" / "hand_ranking.json").read_text())["classes"]
    classes = [c["hand"] for c in ranking]
    n = len(classes)
    m = [[0.5] * n for _ in range(n)]
    with Pool() as pool:
        for i, row in pool.imap_unordered(_row, [(i, classes) for i in range(n)]):
            for j in range(i, n):
                m[i][j] = row[j]
                m[j][i] = 1.0 - row[j]
    for i in range(n):
        m[i][i] = 0.5
    path = ROOT / "data" / "coach" / "equity_matrix.json"
    path.write_text(
        json.dumps(
            {
                "classes": classes,
                "samplesPerPair": SAMPLES,
                "seed": SEED,
                "equity": [[round(x, 4) for x in r] for r in m],
            },
            separators=(",", ":"),
        )
        + "\n"
    )
    print("wrote", path, file=sys.stderr)


if __name__ == "__main__":
    main()
