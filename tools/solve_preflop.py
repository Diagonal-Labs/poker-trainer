"""Solve the preflop game in tools/preflop_tree.py with CFR+ and write the coach's reference ranges.

Offline tool: `python tools/solve_preflop.py [--iterations N] [--depths 20,40,100]` writes
data/coach/preflop_solver.json. Hand strength is the all-in equity matrix (tools/equity_matrix.py)
adjusted by an equity-realisation model for who is in position and for suitedness. See docs/coach_charts.md.
"""

from __future__ import annotations

import argparse
import itertools
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from preflop_tree import NAMES, POST_ORDER, Node, build

ROOT = Path(__file__).resolve().parent.parent
RANK_OF = "23456789TJQKA"
SUITS = "shdc"
POS_DEV = 0.15  # equity-realisation penalty for the player out of position (at deep stacks)
SUITED_BONUS = 1.05
DEPTHS = (20, 40, 100)
EXPLORE = 0.01  # floor on every action probability while training


def class_combos(hand: str) -> list[tuple[str, str]]:
    if len(hand) == 2:
        return [(hand[0] + a, hand[1] + b) for a, b in itertools.combinations(SUITS, 2)]
    if hand[2] == "s":
        return [(hand[0] + s, hand[1] + s) for s in SUITS]
    return [(hand[0] + a, hand[1] + b) for a in SUITS for b in SUITS if a != b]


class Tables:
    def __init__(self) -> None:
        d = json.loads((ROOT / "data" / "coach" / "equity_matrix.json").read_text())
        self.classes: list[str] = d["classes"]
        self.eq = np.array(d["equity"])
        n = len(self.classes)
        self.w = np.array([len(class_combos(h)) for h in self.classes], dtype=float)
        compat = np.zeros((n, n))
        cc = [class_combos(h) for h in self.classes]
        for i in range(n):
            for j in range(n):
                compat[i, j] = sum(1 for a in cc[i] for b in cc[j] if not set(a) & set(b))
        self.f = compat / np.outer(self.w, self.w)  # share of combo pairs that do not share a card
        self.suited = np.array([1.0 if len(h) == 3 and h[2] == "s" else 0.0 for h in self.classes])
        vs_random = self.eq @ self.w / self.w.sum()
        strength = (vs_random - vs_random.min()) / (vs_random.max() - vs_random.min())
        # weak hands realise less of their raw equity postflop, strong ones a little more
        self.hand_factor = (0.80 + 0.30 * strength) * (1.0 + (SUITED_BONUS - 1.0) * self.suited)


class Solver:
    def __init__(self, stack: float, tables: Tables) -> None:
        sys.setrecursionlimit(10000)
        self.t = tables
        self.stack = stack
        self.root = build(stack)
        self.n = len(tables.classes)
        self.regret: dict[str, np.ndarray] = {}
        self.sum: dict[str, np.ndarray] = {}
        self.share_cache: dict[tuple[int, int, float], np.ndarray] = {}
        self.t_iter = 0

    # ----- showdown payoff matrix for seat a against seat b: pot*share - invested -----
    def payoff(self, node: Node) -> tuple[np.ndarray, np.ndarray]:
        a, b = node.pair
        pot = node.pot
        spr = max(0.0, (self.stack - node.inv[a]) / pot)
        dev = POS_DEV * min(1.0, spr / 3.0)
        ia = POST_ORDER[NAMES[a]] > POST_ORDER[NAMES[b]]
        ra = (1.0 if ia else 1.0 - dev) * self.t.hand_factor
        rb = (1.0 - dev if ia else 1.0) * self.t.hand_factor
        ea = self.t.eq
        sa = ra[:, None] * ea / (ra[:, None] * ea + rb[None, :] * (1.0 - ea))
        return pot * sa - node.inv[a], pot * (1.0 - sa) - node.inv[b]

    def terminal(self, node: Node, r: np.ndarray) -> np.ndarray:
        t = self.t
        out = np.zeros((6, self.n))
        # mass of seat o as seen by a player holding each hand: sum_h' f[h,h'] w[h'] r_o[h'] / 1326
        mass = [t.f @ (t.w * r[o]) / 1326.0 for o in range(6)]
        if node.kind == "fold_out":
            for p in range(6):
                pay = (node.pot - node.inv[p]) if p == node.winner else -node.inv[p]
                prod = np.ones(self.n)
                for o in range(6):
                    if o != p:
                        prod = prod * mass[o]
                out[p] = pay * prod
            return out
        a, b = node.pair
        pa, pb = self.payoff(node)
        for p in range(6):
            if p in (a, b):
                continue
            prod = np.ones(self.n)
            for o in range(6):
                if o != p:
                    prod = prod * mass[o]
            out[p] = -node.inv[p] * prod
        others_a = np.ones(self.n)
        others_b = np.ones(self.n)
        for o in range(6):
            if o not in (a, b):
                others_a = others_a * mass[o]
                others_b = others_b * mass[o]
        # seat a holding h: opponent b holds h' with weight f[h,h'] w[h'] r_b[h'] / 1326
        out[a] = others_a * ((t.f * pa) @ (t.w * r[b]) / 1326.0)
        out[b] = others_b * ((t.f * pb).T @ (t.w * r[a]) / 1326.0)
        return out

    def traverse(self, node: Node, r: np.ndarray) -> np.ndarray:
        if node.kind != "decision":
            return self.terminal(node, r)
        i = node.player
        na = len(node.actions)
        reg = self.regret.get(node.key)
        if reg is None:
            reg = self.regret[node.key] = np.zeros((na, self.n))
            self.sum[node.key] = np.zeros((na, self.n))
        pos = np.maximum(reg, 0.0)
        tot = pos.sum(axis=0)
        sigma = np.where(tot > 0, pos / np.where(tot > 0, tot, 1.0), 1.0 / na)
        sigma = (
            1.0 - EXPLORE * na
        ) * sigma + EXPLORE  # keep every branch reachable so it keeps being learned
        vals = []
        for k, child in enumerate(node.children):
            rc = r.copy()
            rc[i] = r[i] * sigma[k]
            vals.append(self.traverse(child, rc))
        node_val = np.zeros((6, self.n))
        for k in range(na):
            for q in range(6):
                if q == i:
                    node_val[q] += sigma[k] * vals[k][q]
                else:
                    node_val[q] += vals[k][q]
        for k in range(na):
            reg[k] = np.maximum(reg[k] + vals[k][i] - node_val[i], 0.0)  # CFR+
        self.sum[node.key] += self.t_iter * r[i] * sigma  # linear averaging
        return node_val

    def run(self, iterations: int) -> None:
        for it in range(1, iterations + 1):
            self.t_iter = it
            self.traverse(self.root, np.ones((6, self.n)))
            if it % 50 == 0:
                print(
                    f"  stack {self.stack:g}: iteration {it}/{iterations}",
                    file=sys.stderr,
                    flush=True,
                )

    def average(self, key: str) -> np.ndarray:
        s = self.sum[key]
        tot = s.sum(axis=0)
        return np.where(tot > 0, s / np.where(tot > 0, tot, 1.0), 1.0 / s.shape[0])


def spot_key(node: Node) -> tuple[str, str, str, str] | None:
    """(spot, hero, villain, role) for a decision node the coach can look up, else None."""
    hist = [h for h in node.key.split("/") if h]
    acts = [(h.split(":")[0], h.split(":")[1]) for h in hist]
    hero = NAMES[node.player]
    live = [(p, a) for p, a in acts if a != "f"]
    calls = [p for p, a in live if a == "c"]
    raises = [(p, a) for p, a in live if a.startswith("r")]
    if len(raises) != node.nraise:
        return None
    if node.nraise == 0:
        if calls:  # the small blind limped: the big blind's option
            return ("vs_limp", hero, "SB", "none") if hero == "BB" else None
        return ("open", hero, "", "none")
    if calls:  # a flat call is already in the pot: multiway-ish, no reference
        return None
    villain = raises[-1][0]
    role = "opener" if raises[0][0] == hero else "none"
    spot = {1: "vs_raise", 2: "vs_3bet", 3: "vs_4bet"}.get(node.nraise)
    if spot is None:
        return None
    if node.nraise >= 2 and role != "opener":
        return None
    return (spot, hero, villain, role)


def reach_weights(solver: Solver) -> dict[str, np.ndarray]:
    """For each decision node: how often each hand class gets there (all seats playing the average strategy)."""
    out: dict[str, np.ndarray] = {}

    def go(node: Node, r: np.ndarray) -> None:
        if node.kind != "decision":
            return
        out[node.key] = r.copy()
        sigma = solver.average(node.key)
        for k, child in enumerate(node.children):
            rc = r.copy()
            rc[node.player] = r[node.player] * sigma[k]
            go(child, rc)

    go(solver.root, np.ones((6, solver.n)))
    return out


def num(x: float) -> float | int:
    x = round(float(x), 2)
    return int(x) if x in (0.0, 1.0) else x


def clean(sigma: np.ndarray) -> np.ndarray:
    """Drop the training noise: actions under 3% go to zero and the rest are renormalised."""
    kept = np.where(sigma < 0.03, 0.0, sigma)
    tot = kept.sum(axis=0)
    return np.where(tot > 0, kept / np.where(tot > 0, tot, 1.0), sigma)


def export(solver: Solver) -> dict[str, dict[str, list[float | int]]]:
    reach = reach_weights(solver)
    out: dict[str, dict[str, list[float | int]]] = {}

    def go(node: Node) -> None:
        if node.kind != "decision":
            return
        key = spot_key(node)
        r = reach[node.key]
        # only keep nodes that actually occur: someone can reach them with real probability
        mass = float((solver.t.w * r[node.player]).sum() / 1326.0)
        others = 1.0
        for o in range(6):
            if o != node.player:
                others *= float((solver.t.w * r[o]).sum() / 1326.0)
        if key is not None and mass * others > 1e-5:
            spot, hero, villain, _role = key
            name = f"{spot}|{hero}|{villain}"
            sigma = clean(solver.average(node.key))
            out[name] = {
                "reach": [num(x) for x in r[node.player]],
                **{a: [num(x) for x in sigma[k]] for k, a in enumerate(node.actions)},
            }
        for c in node.children:
            go(c)

    go(solver.root)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--iterations", type=int, default=600)
    ap.add_argument("--depths", default=",".join(str(d) for d in DEPTHS))
    ap.add_argument("--out", default=str(ROOT / "data" / "coach" / "preflop_solver.json"))
    ap.add_argument("--merge", nargs="*", help="combine part files written by separate runs")
    args = ap.parse_args()
    if args.merge:
        parts = [json.loads(Path(f).read_text()) for f in args.merge]
        merged = parts[0]
        for part in parts[1:]:
            merged["depths"].update(part["depths"])
        merged["depths"] = dict(sorted(merged["depths"].items(), key=lambda kv: int(kv[0])))
        Path(args.out).write_text(json.dumps(merged, separators=(",", ":")) + "\n")
        return
    tables = Tables()
    result: dict[str, object] = {
        "schemaVersion": 1,
        "classes": tables.classes,
        "iterations": args.iterations,
        "depths": {},
    }
    for d in (int(x) for x in args.depths.split(",")):
        solver = Solver(float(d), tables)
        solver.run(args.iterations)
        nodes = export(solver)
        result["depths"][str(d)] = nodes  # type: ignore[index]
        print(f"stack {d}bb: {len(nodes)} reference spots", file=sys.stderr)
    Path(args.out).write_text(json.dumps(result, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
