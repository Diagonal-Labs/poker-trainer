"""Stress the whole request path with short-handed tables, uneven and short stacks, and a human who
plays random legal actions. Every hand must finish, conserve chips and replay identically."""

from __future__ import annotations

import random

import pytest
from fastapi.testclient import TestClient

from pokersim.request_handler.app import create_app

STYLES = ["nit", "dave_station", "lag_regular", "maniac", "solid_regular", "fit_or_fold"]


def _hero_action(view: dict[str, object], rng: random.Random) -> dict[str, object]:
    legal = view["legal"]
    assert isinstance(legal, dict)
    kinds: list[str] = legal["kinds"]
    if "show" in kinds:
        return {"kind": "show", "amount": 0}
    roll = rng.random()
    if ("raise" in kinds or "bet" in kinds) and roll < 0.3:
        kind = "raise" if "raise" in kinds else "bet"
        hi = legal["maxRaiseTo"]
        amount = hi if rng.random() < 0.2 else rng.randint(legal["minRaiseTo"], hi)
        return {"kind": kind, "amount": amount}
    if "fold" in kinds and roll > 0.8:
        return {"kind": "fold", "amount": 0}
    return {"kind": "call" if "call" in kinds else "check", "amount": 0}


def _play(client: TestClient, body: dict[str, object], rng: random.Random) -> dict[str, object]:
    for _ in range(80):
        view = client.post("/api/hand", json=body).json()
        body["actions"] = view["actions"]
        if view["complete"]:
            return view
        body["actions"] = [*view["actions"], _hero_action(view, rng)]
    raise AssertionError("hand did not finish")


@pytest.mark.parametrize("players", [2, 3, 6, 7, 8, 9, 10])
def test_random_sessions_finish_conserve_chips_and_replay(players: int) -> None:
    client = TestClient(create_app())
    rng = random.Random(players)
    stacks = {i: rng.choice([20, 55, 200, 400]) for i in range(players)}
    button = players - 1
    for number in range(12):
        seats = [
            {"seat": i, "personaId": None if i == 0 else STYLES[i % 6], "stack": stacks[i]}
            for i in range(players)
        ]
        body: dict[str, object] = {
            "seed": 1000 + players,
            "handNumber": number,
            "button": button,
            "seats": seats,
            "actions": [],
        }
        view = _play(client, body, rng)
        result = view["result"]
        assert isinstance(result, dict)
        assert sum(result["payoffs"].values()) == 0
        assert sum(result["finalStacks"].values()) == sum(stacks.values())
        # a stateless replay of the finished hand gives the same result and the same coaching
        again = client.post("/api/hand", json=body).json()
        assert again["result"] == result and again["feedback"] == view["feedback"]
        nxt = view["next"]
        assert isinstance(nxt, dict)
        stacks = {int(k): v for k, v in nxt["stacks"].items()}
        button = nxt["button"]
