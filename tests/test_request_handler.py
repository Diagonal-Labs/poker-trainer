"""API smoke test."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pokersim import __version__
from pokersim.request_handler.app import create_app
from pokersim.storage.report_store import JsonlReportStore, MemoryReportStore


def test_health() -> None:
    client = TestClient(create_app())
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


PERSONAS = ["dave_station", "fit_or_fold", "lag_regular", "maniac", "nit", "solid_regular"]


def _seats(stacks: dict[int, int] | None = None) -> list[dict[str, object]]:
    stacks = stacks or {i: 200 for i in range(6)}
    return [
        {"seat": i, "personaId": None if i == 0 else PERSONAS[i - 1], "stack": stacks[i]}
        for i in range(6)
    ]


def _play_hand(client: TestClient, number: int, button: int, stacks: dict[int, int]):  # type: ignore[no-untyped-def]
    body: dict[str, object] = {
        "seed": 5,
        "handNumber": number,
        "button": button,
        "seats": _seats(stacks),
        "actions": [],
    }
    for _ in range(60):
        response = client.post("/api/hand", json=body)
        assert response.status_code == 200, response.text
        view = response.json()
        body["actions"] = view["actions"]
        if view["complete"]:
            return view
        legal = view["legal"]
        assert view["waitingFor"] == view["hero"] and legal
        kinds = legal["kinds"]
        if "show" in kinds:
            act = {"kind": "show", "amount": 0}
        elif "call" in kinds:
            act = {"kind": "call", "amount": 0}
        else:
            act = {"kind": "check", "amount": 0}
        body["actions"] = [*view["actions"], act]
    raise AssertionError("hand did not finish")


def test_playing_many_hands_through_the_api_conserves_chips() -> None:
    client = TestClient(create_app())
    stacks = {i: 200 for i in range(6)}
    button = 5
    for n in range(12):
        view = _play_hand(client, n, button, stacks)
        assert sum(view["result"]["payoffs"].values()) == 0
        nxt = view["next"]
        assert nxt["handNumber"] == n + 1
        stacks = {int(k): v for k, v in nxt["stacks"].items()}
        button = nxt["button"]


def test_the_same_request_gives_the_same_table() -> None:
    client = TestClient(create_app())
    body = {"seed": 9, "handNumber": 2, "button": 3, "seats": _seats(), "actions": []}
    assert client.post("/api/hand", json=body).json() == client.post("/api/hand", json=body).json()


def test_the_player_sees_only_their_own_cards_and_no_bot_reasoning() -> None:
    client = TestClient(create_app())
    body = {"seed": 4, "handNumber": 0, "button": 2, "seats": _seats(), "actions": []}
    view = client.post("/api/hand", json=body).json()
    assert [bool(s["cards"]) for s in view["seats"]] == [True, False, False, False, False, False]
    bot_events = [e for e in view["events"] if e["seat"] != view["hero"]]
    assert bot_events and all("reason" not in e for e in bot_events)
    # every action says how many chips it put in and the pot after it, for the hand history
    assert all("put" in e and "potAfter" in e for e in view["events"])


def test_an_illegal_action_is_rejected() -> None:
    client = TestClient(create_app())
    body = {"seed": 4, "handNumber": 0, "button": 2, "seats": _seats(), "actions": []}
    view = client.post("/api/hand", json=body).json()
    body["actions"] = [*view["actions"], {"kind": "raise", "amount": 99999}]
    assert client.post("/api/hand", json=body).status_code == 422


def test_exactly_one_human_seat_is_required() -> None:
    client = TestClient(create_app())
    seats = _seats()
    seats[1]["personaId"] = None
    body = {"seed": 1, "handNumber": 0, "button": 2, "seats": seats, "actions": []}
    assert client.post("/api/hand", json=body).status_code == 422


def test_personas_endpoint_lists_the_starters() -> None:
    names = {p["id"] for p in TestClient(create_app()).get("/api/personas").json()}
    assert names == set(PERSONAS)


def test_the_web_page_is_served() -> None:
    page = TestClient(create_app()).get("/")
    assert page.status_code == 200
    assert "Poker trainer" in page.text
    assert page.headers["cache-control"] == "no-cache"


def test_the_page_has_an_onboarding_overlay_that_can_be_reopened() -> None:
    page = TestClient(create_app()).get("/").text
    for needle in (
        'id="onboarding"',
        'id="helpbtn"',
        'id="ob-close"',
        "pokersim-onboarded",
        'id="ob-personas"',
    ):
        assert needle in page


def test_each_new_action_carries_the_table_after_it() -> None:
    client = TestClient(create_app())
    body = {"seed": 4, "handNumber": 0, "button": 2, "seats": _seats(), "actions": []}
    view = client.post("/api/hand", json=body).json()
    assert view["seen"] == 0 and view["dealOrder"] == [3, 4, 5, 0, 1, 2]  # SB first, button last
    assert all(e["after"] for e in view["events"])
    assert view["events"][-1]["after"]["pot"] == view["pot"]
    assert sum(s["bet"] for s in view["before"]["seats"]) == 3  # only the blinds are in


def test_the_players_own_action_is_animated_when_the_page_says_what_it_has_seen() -> None:
    client = TestClient(create_app())
    body = {"seed": 4, "handNumber": 0, "button": 2, "seats": _seats(), "actions": []}
    view = client.post("/api/hand", json=body).json()
    body["actions"] = [*view["actions"], {"kind": "call", "amount": 0}]
    body["seen"] = len(view["actions"])
    after = client.post("/api/hand", json=body).json()
    first = after["events"][len(view["actions"])]
    assert first["seat"] == view["hero"] and first["after"]
    assert all(e["after"] is None for e in after["events"][: len(view["actions"])])
    # without `seen`, the page is taken to have every action sent in the request
    body.pop("seen")
    plain = client.post("/api/hand", json=body).json()
    assert all(e["after"] is None for e in plain["events"][: len(body["actions"])])


def test_opponent_cards_are_sent_only_when_the_player_asks_to_peek() -> None:
    client = TestClient(create_app())
    body = {"seed": 4, "handNumber": 0, "button": 2, "seats": _seats(), "actions": []}
    plain = client.post("/api/hand", json=body).json()
    assert all(s["peek"] is None for s in plain["seats"])
    body["peek"] = [1, 3, 0]  # the player's own seat is ignored: its cards are always shown
    peeked = client.post("/api/hand", json=body).json()
    got = {s["seat"]: s["peek"] for s in peeked["seats"]}
    assert got[1] and len(got[1]) == 2 and got[3] and got[0] is None and got[2] is None
    # peeking never changes the hand
    assert [e["kind"] for e in peeked["events"]] == [e["kind"] for e in plain["events"]]


def test_bot_actions_carry_a_think_time_inside_the_persona_tempo() -> None:
    from pathlib import Path

    from pokersim.storage.persona_library import PersonaLibrary

    library = PersonaLibrary(Path(__file__).resolve().parent.parent / "data")
    tempo = {p: library.persona(p).tempo for p in PERSONAS}
    client = TestClient(create_app())
    body = {"seed": 4, "handNumber": 0, "button": 2, "seats": _seats(), "actions": []}
    view = client.post("/api/hand", json=body).json()
    bot_events = [e for e in view["events"] if e["seat"] != view["hero"]]
    assert bot_events
    for e in bot_events:
        t = tempo[PERSONAS[e["seat"] - 1]]
        assert round(t.minSeconds * 1000) <= e["thinkMs"] <= round(t.maxSeconds * 1000)
    again = client.post("/api/hand", json=body).json()
    assert [e["thinkMs"] for e in again["events"]] == [e["thinkMs"] for e in view["events"]]
    assert all(e["thinkMs"] is None for e in view["events"] if e["seat"] == view["hero"])


def test_seats_show_the_chosen_names_and_keep_the_style_separate() -> None:
    client = TestClient(create_app())
    seats = _seats()
    for seat, name in zip(seats[1:], ["Walt", "Dave", "Priya", "Tony", "Linda"], strict=True):
        seat["name"] = name
    seats[2]["name"] = "  "  # blank falls back to the style's name
    body = {"seed": 4, "handNumber": 0, "button": 2, "seats": seats, "actions": []}
    view = client.post("/api/hand", json=body).json()
    by_seat = {s["seat"]: s for s in view["seats"]}
    assert by_seat[1]["name"] == "Walt" and by_seat[1]["style"] == "Calling station"
    assert by_seat[2]["name"] == "Fit-or-fold"
    assert by_seat[0]["name"] == "You" and by_seat[0]["style"] is None
    # the same name can use any style: swap the style and the person stays
    seats[1]["personaId"] = "nit"
    swapped = client.post("/api/hand", json={**body, "seats": seats}).json()
    assert swapped["seats"][1]["name"] == "Walt" and swapped["seats"][1]["style"] == "Nit"


def test_a_report_is_stored_with_server_details() -> None:
    store = MemoryReportStore()
    client = TestClient(create_app(report_store=store))
    body = {
        "kind": "bug",
        "message": "  Stuck after the flop  ",
        "context": {"seed": 5, "actions": []},
    }
    response = client.post("/api/report", json=body, headers={"user-agent": "test-browser"})
    assert response.status_code == 201
    [saved] = store.list()
    assert saved.id == response.json()["id"]
    assert saved.message == "Stuck after the flop"
    assert saved.context["seed"] == 5
    assert saved.userAgent == "test-browser"
    assert saved.version == __version__


def test_bad_reports_are_rejected() -> None:
    store = MemoryReportStore()
    client = TestClient(create_app(report_store=store))
    for body in (
        {"message": ""},
        {"message": "   "},
        {"message": "x" * 2001},
        {"message": "hi", "kind": "spam"},
        {"message": "hi", "context": {"blob": "x" * 30_000}},
        {"message": "hi", "extra": 1},
    ):
        assert client.post("/api/report", json=body).status_code == 422, body
    assert store.list() == []


def test_the_file_store_round_trips_and_survives_a_missing_folder(tmp_path: Path) -> None:
    path = tmp_path / "deep" / "reports.jsonl"
    client = TestClient(create_app(report_store=JsonlReportStore(path)))
    client.post("/api/report", json={"message": "one", "kind": "comment"})
    client.post("/api/report", json={"message": "two"})
    assert [r.message for r in JsonlReportStore(path).list()] == ["one", "two"]
    assert JsonlReportStore(tmp_path / "none.jsonl").list() == []


def test_an_unexpected_error_is_logged_and_hidden_from_the_page(
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = create_app(report_store=MemoryReportStore())

    @app.get("/boom")
    def boom() -> None:  # pyright: ignore[reportUnusedFunction]
        raise RuntimeError("secret detail")

    response = TestClient(app, raise_server_exceptions=False).get("/boom")
    assert response.status_code == 500
    assert "secret detail" not in response.text
    assert any("unhandled error on GET /boom" in r.message and r.exc_info for r in caplog.records)


def test_the_page_has_a_report_button() -> None:
    page = TestClient(create_app()).get("/").text
    for needle in ('id="reportbtn"', 'id="rp-form"', "/api/report"):
        assert needle in page


def test_the_page_has_reset_peeking_and_a_hand_history_but_no_debug_tools() -> None:
    page = TestClient(create_app()).get("/").text
    for needle in (
        'id="resetbtn"',
        'id="peekall"',
        'id="histsel"',
        'id="tablesize"',
        "@media (max-width: 640px)",
    ):
        assert needle in page
    for gone in ('id="debug"', 'id="reasons"', "Show why bots acted"):
        assert gone not in page


def test_the_page_has_a_coach_panel() -> None:
    page = TestClient(create_app()).get("/").text
    for needle in ('id="coachbox"', 'id="coach"', "renderCoach", "view.feedback"):
        assert needle in page


class _FakeDoc:
    def __init__(self, data: dict[str, object]) -> None:
        self._data = data

    def to_dict(self) -> dict[str, object]:
        return self._data


class _FakeCollection:
    def __init__(self, rows: dict[str, dict[str, object]]) -> None:
        self.rows = rows

    def document(self, doc_id: str) -> "_FakeCollection":
        self._id = doc_id
        return self

    def set(self, data: dict[str, object]) -> None:
        self.rows[self._id] = data

    def order_by(self, _field: str) -> "_FakeCollection":
        return self

    def stream(self) -> list[_FakeDoc]:
        return [_FakeDoc(r) for r in self.rows.values()]


class _FakeFirestore:
    def __init__(self) -> None:
        self.rows: dict[str, dict[str, object]] = {}

    def collection(self, _name: str) -> _FakeCollection:
        return _FakeCollection(self.rows)


def test_firestore_report_store_round_trips() -> None:
    from datetime import UTC, datetime

    from pokersim.schemas.report import Report
    from pokersim.storage.report_store import FirestoreReportStore

    store = FirestoreReportStore(client=_FakeFirestore())
    report = Report(
        message="odd bet size",
        id="abc123",
        receivedAt=datetime(2026, 1, 1, tzinfo=UTC),
        version="0",
        context={"seed": 5},
    )
    store.add(report)
    assert store.list() == [report]


@pytest.mark.parametrize(("small", "big"), [(1, 3), (2, 5), (5, 5), (5, 10)])
def test_other_stakes_post_blinds_and_scale_the_rebuy(small: int, big: int) -> None:
    client = TestClient(create_app())
    stacks = {i: 100 * big for i in range(6)}
    body = {
        "seed": 5,
        "handNumber": 0,
        "button": 5,
        "seats": _seats(stacks),
        "actions": [],
        "smallBlind": small,
        "bigBlind": big,
    }
    view = client.post("/api/hand", json=body).json()
    posted = sorted(s["bet"] for s in view["before"]["seats"] if s["bet"])
    assert posted == sorted([small, big])
    assert view["legal"]["minRaiseTo"] >= 2 * big or view["legal"]["kinds"] == ["fold", "call"]


def test_a_small_blind_above_the_big_blind_is_rejected() -> None:
    client = TestClient(create_app())
    body = {"seed": 1, "handNumber": 0, "button": 5, "seats": _seats(), "smallBlind": 5}
    assert client.post("/api/hand", json=body).status_code == 422


def test_feedback_accepts_an_idea() -> None:
    client = TestClient(create_app(report_store=MemoryReportStore()))
    assert client.post("/api/report", json={"kind": "idea", "message": "x"}).status_code == 201


def _table(players: int) -> list[dict[str, object]]:
    styles = ["nit", "dave_station", "lag_regular", "maniac", "solid_regular", "fit_or_fold"]
    return [
        {"seat": i, "personaId": None if i == 0 else styles[i % 6], "stack": 200}
        for i in range(players)
    ]


def test_preflop_chart_check_is_only_given_at_six_handed_tables() -> None:
    client = TestClient(create_app())
    for players in (6, 7, 10):
        body = {
            "seed": 3,
            "handNumber": 1,
            "button": players - 1,
            "seats": _table(players),
            "actions": [],
        }
        view = client.post("/api/hand", json=body).json()
        assert view["waitingFor"] == 0 and view["street"] == "preflop"
        body["actions"] = [*view["actions"], {"kind": "fold", "amount": 0}]
        view = client.post("/api/hand", json=body).json()
        done = [f for f in view["feedback"] if f["action"] is not None]
        assert done, "the hero should have acted preflop"
        if players == 6:
            assert done[0]["chart"] is not None and done[0]["chartNote"] is None
        else:
            assert done[0]["chart"] is None
            assert f"{players}-handed" in done[0]["chartNote"]
            assert isinstance(done[0]["equity"], float)


def test_event_chip_counts_add_up_to_the_pot() -> None:
    client = TestClient(create_app())
    body = {"seed": 5, "handNumber": 0, "button": 7, "seats": _table(8), "actions": []}
    view = client.post("/api/hand", json=body).json()
    blinds = 3  # $1/$2 blinds are posted before the first action
    assert view["events"]
    assert view["events"][-1]["potAfter"] == blinds + sum(e["put"] for e in view["events"])
