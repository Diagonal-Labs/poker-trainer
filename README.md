# pokersim

A simulator and trainer for low-stakes live poker ($1/$2 card rooms and home games). You practice against
bots built from player-type personas (a calling station, a nit, a maniac and so on) that are realistic and
flawed on purpose, not solver-perfect.

The full design is in the
[technical design doc](https://docs.google.com/document/d/1DB4krwIPZAsGksaVoPLSTvSjJjRjS6PnvEzObejL_Pc/edit).
Decisions made while building are logged in [docs/DECISIONS.md](docs/DECISIONS.md).

## Status

Early build, in slices. See the build order in the design doc.

| Slice | What | State |
|---|---|---|
| 1 | Scaffold, tooling, preflop chart module and starter charts | done |
| 2 | Game engine: PokerKit wrapper, replayable hands | done |
| 3 | Preflop bots and simulation check of VPIP and PFR | done |
| 4 | Postflop decision engine | done |
| 5 | Playable table: hand endpoint and a bare web page, to play the bots (UAT) | done |
| 6 | Game-feel UI: dealing, turn-by-turn action, chips and streets animated | done |
| 7 | Fixes from playing: all-in response, profile tuning, peek at cards | done |
| 8 | Table polish: deck by the dealer, chips, sound, thinking time, forgotten-chart pipeline | done |
| 9 | Player names separate from playing styles | in review |
| 10 | Storage and hand history | |
| 11 | Tells, habits, full personas | |

## Play the bots

```bash
make dev   # then open http://localhost:8000
```

You are seat 0 at a $1/$2 table (6 to 10 players, chosen in the header) with 200 chip stacks. Give each opponent a name and pick their playing style in the side panel (changes apply from the next hand). The Hand
history panel shows what happened in this hand and your recent ones (actions, board, showdown), with a Copy button. The Speed menu sets the animation pace
(Instant turns it off); the Sound checkbox mutes the effects; click the table to skip the animation of the current step.

## Quick start

Needs Python 3.11 or newer.

```bash
python -m venv .venv && source .venv/bin/activate
make install        # package plus dev tools
make check          # lint, types and tests, the same as CI
make dev            # API on http://localhost:8000 (try /health)
```

Other commands: `make charts` regenerates the starter charts, `make ranking` recomputes the hand ranking,
`make docker` runs the app in Docker. `grep '##' Makefile` lists every command.

## Layout

```
src/pokersim/
  game_engine/      the Game engine: poker rules, seats, the hand loop (pure, no I/O)
  decision_engine/  the Decision engine: one bot decision, step by step (pure, no I/O)
  schemas/          pydantic models shared everywhere
  storage/          SessionStore, PersonaLibrary, HandHistory
  request_handler/  the Request handler: FastAPI routes only
  calibration/      simulation runner and stats harness
data/            charts, hand ranking, spot mix, later personas and presets (files, not code)
tools/           scripts that generate data files
tests/           pytest, including architecture rules
frontend/        the web table (one static page, no build step)
```
