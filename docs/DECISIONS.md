# Decisions log

Short entries, newest first. The design doc holds the full reasoning for the early ones.

## Slice 1

- **Package and layout.** One Python package, `pokersim`, in the `src` layout. Engine, schemas, storage, api and
  calibration are subpackages with inward-pointing imports, enforced by `tests/test_architecture.py`.
- **Tooling.** ruff for lint and format, pyright (strict on `src/pokersim`), pytest with hypothesis available.
  CI runs all of them on Python 3.11 and 3.13.
- **Charts are generated, not hand-written.** `tools/generate_charts.py` builds the six starter charts from
  `data/hand_ranking.json` and per-persona profiles, fitted to VPIP and PFR targets. A test fails if the
  committed charts differ from the generator's output. The implied stats depend on an assumed spot mix
  (`data/spot_mix.json`) that slice 3 replaces with simulation measurements.
- **Chart module.** `decision_engine/preflop.py` (was `engine/chart.py`) holds the range-string parser, validator and implied-stat report as pure
  functions. Reading files is done by callers, not the engine.
- **Chart rename.** `l2_tight_passive` became `l2_nit`, because the nit's targets mean it raises almost every
  hand it plays.

## Slice 2

- **Game engine shape.** `game_engine/rules.py` is the only PokerKit importer. It exposes `RulesHand` with
  `start`, `replay`, `legal`, `apply`, `snapshot` and `result`. `game_engine/game.py` runs hands to a human turn,
  and `game_engine/seats.py` holds the seat types (human, check/call, random, scripted).
- **Replay.** A hand is rebuilt from setup, seed and action list. The deck comes from a generator derived from
  `seed:hand:stream:index`, so streams never share draws and replay needs no stored state.
- **Button straddle: out of V1.** An under-the-gun straddle is supported (at least 4 players, at least twice
  the big blind). These rules are the common live-room ones, and the button straddle is rare.
- **Dead button and missed blinds: out of V1.** The button moves to the next active seat.
- **Odd chips: in.** They happen whenever a pot splits unevenly. The odd chip goes to the first winner left of
  the button, and a test covers it.
- **No rake. Single runout only.** Run-it-twice is a later option.
- **Fold is not offered on a free check.** PokerKit warns on it, and it is never right.
- **Muck rules.** A hand cannot muck if it is the only one left contending for any pot (PokerKit would burn
  that pot), and nobody can muck while the board is incomplete (all-in players show before the runout).
  Both were found by the property test, not by design.
- **Property test.** A hypothesis fuzz plays random hands with random stacks, including stacks smaller than the
  blinds, and checks chip conservation, unique cards and exact replay. `filterwarnings = error` turns any
  PokerKit warning (such as burned chips) into a failure.

## Folder names follow the design doc

- **Two engine packages.** `engine/` became `game_engine/` (rules, game, seats, positions) and
  `decision_engine/` (preflop so far). The doc's `engine.rules` is now `game_engine.rules`, and so on.
- **Dependency direction.** `decision_engine` may import `game_engine` for the table and action types;
  `game_engine` never imports `decision_engine`. The hand loop only sees the `Seat` interface, so it is
  testable with scripted seats and needs no bots. A test enforces both rules.
- **BotSeat moves.** The doc put BotSeat in `engine.seats`. It will live in `decision_engine/bot_seat.py`,
  because it calls the Decision engine and the dependency runs that way. HumanSeat and the test seats stay in
  `game_engine/seats.py`.
- **`api` is `request_handler`.** The doc calls it the Request handler. The doc's "API design" section still
  describes its HTTP surface.
- **`chart.py` is `preflop.py`.** The doc's pipeline step is `preflop`, and charts are its data.
- **Slice 1 entries below** use the old names, kept as written at the time.

## Slice 3

- **Persona schema covers the preflop part only.** `schemas/persona.py` has the doc's field names
  (`preflop.chart`, `chartAdherence`, `mixFidelity`, `biases.looseness`, `targetStats`). Unknown fields are
  rejected, so the other doc fields (perception, habits, selector, other biases) are added with the slices that
  use them. `preflop.chart` is required for now; the doc's "a persona with only a skillLevel is valid" needs
  level default charts, which come with presets.
- **Starter personas.** Six files in `data/personas/`, one per starter chart, with the doc's target ranges.
  `looseness` is 0 on all of them because the charts are already fitted to each persona's targets. The doc lists
  looseness values for the nit, Dave, the maniac and the LAG. Those would be applied on top of the chart and
  move the stats away from the targets, so the doc and the files differ here. To decide with the doc.
- **Looseness** shifts every rule by `round(looseness * classesPerUnit)` hand classes down (or up) the hand
  ranking. `data/bias_scales.json` starts at 20 classes per unit, a guess for calibration.
- **Chart adherence stand-in.** The doc sends a bot that "forgets" its chart to the full perception pipeline,
  which does not exist yet. Until slice 4, such a decision is check-if-free, otherwise fold. The simulation
  reports the chart-only numbers (adherence 1) and, separately, the persona presets.
- **Postflop placeholder.** Bots check when they can and fold to any bet, and always show at showdown.
- **Spot detection** reads the action log: raises so far (0 open or vs_limp, 1 vs_raise, 2 vs_3bet, 3+ vs_4bet),
  and calls before the first raise are limpers. `DecisionContext` now carries that log.
- **Preflop sizes** (`decision_engine/sizing.py`): opens of 3, 4 or 5 big blinds, isolation raises add 2.5 big
  blinds per limper, 3-bets are 3x in position and 4x out, 4-bets about 2.3x, 5-bets all-in, and any raise that
  commits over half the stack is a shove. The doc's level-based sizing styles come later.
- **Only the `pos` chart condition is read.** `raiserPos`, `callers`/`limpers` and `depth` are in the format but
  no starter chart uses them yet.
- **Simulation.** `calibration/simulate.py` plays bot-only hands with stacks reset to 100 big blinds and the
  button moving every hand. The result does not depend on the number of worker processes. VPIP counts a call of a
  bet or a raise, not a big-blind check. Results are in `docs/preflop_simulation.md`.
- **Performance fix.** `RulesHand.phase` is cached: working it out made PokerKit rank hands several times per
  decision, and caching more than doubled simulation speed.

## Slice 4

Decided on my own, as asked. Review these.

- **Pipeline implemented:** decision state, perception, baseline EV, biases, selector (two steps), in
  `decision_engine/` with one module per stage. **Habits and tells are deferred** (the doc's later stages).
- **Perception dials:** only `handStrength`, `boardTexture`, `money` and `multiway` exist. A dial of 0 reads like 1.
  Levels 1 and 2 use category tables, misreads and flags; Level 3 uses real equity against range buckets.
- **Equity:** eval7 only, in `decision_engine/eval7_adapter.py`, the single importer (a test enforces it). The
  sampler is seeded by the inputs, so the cache is pure and the engine stays deterministic.
- **Opponent ranges** are guessed from the action log: raises narrow to 30/12/6/4 percent of hands, calls to
  35/20/12, a postflop bet keeps 80 percent of the range (floor 30), a call 90 percent.
- **Baseline EV** follows the doc's formulas. Extra stand-ins in `data/presets.json`: `callBonus` (0.2, implied
  odds), `raiseFoldFactor`, `maxFoldPerOpponent`, `raiseCalledPenalty`, which stop raises looking free.
- **Size menu:** bets 33/66/100/150 percent of the pot, raises min/3x/3.5x, all-in only when the stack is at most
  2.5 pots (`shoveMaxPotMultiple`); sizes near the stack collapse into the all-in.
- **Biases:** looseness, aggression, stickiness, riskAversion and sizing style are implemented. `looseness` stays
  0 on the starter personas because their charts already encode it. Bias scales are guesses.
- **Chart adherence fallback** is still check-if-free, otherwise fold. Routing it into this pipeline is the
  next change; it is why fit-or-fold VPIP is below target.
- **Postflop targets** (af, wtsd, cbet, foldToBet) in the persona files are my estimates, not data.
- **Game engine:** `RulesHand` now records the street of every action and each seat's chips invested, and
  `DecisionContext` carries `history_streets`.
- **Simulation:** `docs/postflop_simulation.md`. Several stats are still outside the estimated targets.

## Slice 5

- **Build order changed.** The playable table moved ahead of storage so the product can be tested early (UAT in
  slices, not only code). Game-feel UI is slice 6, fixes from playing slice 7, storage and hand history slice 8,
  tells and habits slice 9.
- **One endpoint, stateless.** `POST /api/hand` takes the seed, hand number, button, seats and every action so
  far; the server replays the hand, runs bots until the human must act, and returns the table, the legal
  options and the full action list to send back. Bots do not decide again for replayed actions.
- **Hidden information.** The response carries the human's cards, and other cards only once shown at showdown.
- **Bot reasons** (`reason` on events) come from the decision records and exist only for actions made during
  that request. The page keeps them, so a page reload after the action keeps them. They are for UAT.
- **Session lives in the browser** (seed, stacks, button, personas, hand number, in localStorage). `next` in the
  response gives the next hand's button and stacks; a busted seat is topped up to 200.
- **One human seat (seat 0), six handed**, 200 chip stacks. No straddle, no rake, and bots never rebuy to a
  target stack, so stacks drift apart over a session.
- **Bots play at their own chart adherence**, so the chart-adherence stand-in (check or fold) is visible in play
  ("forgot the chart"). It is the first thing to fix after UAT.
- **No animation or delays.** Bots act instantly; everything shows when it is your turn.
- **Static page** `frontend/index.html` (vanilla JS), served by the API at `/`. No build step, so it can be
  replaced by the real frontend later.
- **Bot factory.** `decision_engine/bot_factory.py` builds a bot from plain data so the request handler does not
  import calibration; calibration uses it too.
- **Project root** for `data/` and `frontend/` comes from `POKERSIM_ROOT`, else the working directory, else the
  source checkout (the Docker image runs from /app).

## Slice 6

Decided on my own after the request to make the table feel like a game. Review these.

- **Order of play on screen.** Deal one card at a time from a deck at the table, starting with the small blind and
  ending with the button, two rounds. Your cards flip when the deal is done. Then each action plays in turn: the
  seat lights up, a bot shows "thinking..." (about 0.65 s), then its action appears as a tag by its seat
  (Folds, Calls $6, Raises to $20, all-in), its chips move out, and the next seat lights up. At the end of a
  street the chips sweep to the pot, then the board is dealt one card at a time. Showdown cards turn over as
  players show, and winners get a +$ tag.
- **The server sends the table after every action** (`events[].after`) plus the table before the first new one
  (`before`) and the deal order. The page only draws; it never works out chips itself. `seen` in the request says
  how many actions the page already shows, so your own action is animated too. Without `seen` nothing already
  played is animated (a page reload shows the table as it stands).
- **How the engine gives these steps.** `run_until_human_turn` takes an optional `observer` called after every
  applied action, so the web table sees each step without the engine knowing about the web.
- **Speed menu** (Slow, Normal, Fast, Instant), remembered in the browser. Clicking the table skips the rest of the
  current step's animation.
- **Still no sound, and no per-bot think time by persona.** Every bot thinks the same time for now.
- **Position of the top seat moved** down a little so its cards stay on the table.

## Slice 7

From playing: everyone folded to my all-ins, and I wanted to look at opponents' cards. Decided on my own. Review.

- **Bug found: perceived call price used the wrong pot.** Scores are in units of the pot including the bet, but
  the perceived price divided by the pot before it, so a 100 big blind shove cost "20 pots" and no bot could
  call it. Fixed in `perception.py`. This also means the slice 4 tuning had been compensating for it (the `callBonus`
  of 0.2 and several scales), so the postflop numbers were retuned (below).
- **Dollar feel is capped** (`dollarFeelCap` 1.2 pots): a huge amount scares, but not infinitely.
- **Big-bet flag scales with the bet** (Level 2): strength grows with the bet up to `bigBetMaxScale` (2.5) times.
- **Range narrowing by bet size (Level 3).** The bettor's assumed range narrows with the bet (kept share 1.0,
  0.85, 0.7, 0.5, 0.35 for bets up to 0.4, 0.8, 1.5, 3 pots and beyond), down to a floor of 6 percent.
- **`callBonus` (implied odds stand-in) is now -0.1 and fades to zero when the call is all-in** (no implied odds
  once everything is in).
- **Stickiness pull fades for huge bets** (peaks at a pot, shrinks after), and an aggressive bot's call penalty is
  halved (0.25 of its aggression, was 0.5), so the maniac stops folding as much.
- **Bias scales**: stickiness 0.35 (was 0.6), aggression 0.12 (was 0.08). Persona data: Dave stickiness 1.0,
  maniac stickiness 0.3, solid regular aggression 0.5 (it was passive, AF 1.0).
- **Preflop:** a raise of 30 or more big blinds to call is played as the next spot up (`find_spot`): a bot facing a
  100 big blind shove uses its 3-bet defence, and its 4-bet defence if it was already a 3-bet. Charts are
  unchanged. Dave's call rate against a preflop shove is still low (28 percent); widen his `vs_3bet` and `vs_4bet`.
- **Peek.** The request can carry `peek` (a list of seats); the response then includes those seats' cards in
  `seats[].peek`. The page has "Show all opponents' cards" and click-an-opponent. Cards are never sent unless
  asked, and peeking changes nothing in the hand. A training aid, so a future online version should drop it.
- **`tools/simulate_shoves.py`** measures the call rate against a shove, by street.
- Numbers are in `docs/postflop_simulation.md`.

## Slice 8

From playing and feedback on the table. Decided on my own. Review.

- **Deck beside the dealer.** The deck sits next to the button seat (one fixed spot per seat), and cards are dealt
  from it. It moves with the button. The centre of the table is for the pot and the board only.
- **Chips.** The pot and every bet are drawn as chip stacks ($1 white, $5 red, $25 green, $100 black, largest
  first). The pot's number shows the whole pot including bets in front of players, but its chips show only the
  collected part. At the end of a hand the pot chips slide to the winner.
- **Sound.** Small effects made in the browser (card, chips, check, fold, your turn, win). No audio files. A Sound
  checkbox in the header, remembered in the browser. It is off in Instant speed and when you skip.
- **Thinking time per persona.** A new persona field `tempo` (`minSeconds`, `maxSeconds`, default 0.5 to 1.4). A
  bot's pause runs from the minimum for an obvious decision to the maximum for a close one, plus some jitter from
  the hand's seed, so a replay is identical. The server sends it as `thinkMs` on each new bot action. The page
  uses it for the "thinking..." pause. Starters: maniac 0.3 to 0.9, Dave 0.6 to 1.6, LAG 0.5 to 1.6, solid 0.7 to 1.9,
  fit-or-fold 0.8 to 2.0, nit 1.0 to 2.8.
- **A bot that forgets its chart now uses the full pipeline** (what the design doc said it should). The old
  check-or-fold stand-in is gone. It reads the starting hand by its place in the hand ranking (top 3 percent is a
  monster, 10 strong, 25 medium, 50 weak, the rest air; Level 3 uses real equity against the ranges it believes
  in), prices the bet, and chooses fold, call or raise to the size its chart would use. Tables are in
  `perceptionScales.preflop` in `data/presets.json`. The multiway lottery bonus is not applied preflop.
- **Retuned for that:** fit-or-fold stickiness -0.4 (it folds to bets unless it has something).
- **Dave's chart** now defends more against 3-bets and 4-bets (`f0` 0.30, `h0` 0.15 in
  `tools/generate_charts.py`, then `make charts`), so he calls a 100 big blind preflop shove 56 percent of the time
  (was 28). `callBonus` is -0.15 (was -0.1).
- Results: every persona's VPIP and PFR are inside their target ranges again; see `docs/postflop_simulation.md`.

## Slice 9

- **Seats are people with names; play style is a separate setting.** Before, some seats showed a person's name (Dave)
  and others the style (Maniac, Nit). Now every opponent shows only a name, and each seat has a name box and a
  style (persona) menu in the Players panel. Defaults: Walt (nit), Dave (calling station), Priya (loose-aggressive
  regular), Tony (maniac), Linda (solid regular). The style is shown only as a tooltip on the seat.
- **Style names.** The persona that was called "Dave" is now "Calling station" (its id `dave_station` is unchanged,
  since files and tests refer to it). Persona names are now always styles.
- **Changes apply from the next hand**, never mid-hand (a hand is replayed from its actions, so changing a style in
  the middle would change old decisions). The panel says so while there are pending changes. "New session" keeps the
  current setup.
- **API:** `seats[].name` is the person's name (blank falls back to the style's name) and the response adds
  `seats[].style`. Names are the table's choice, so nothing in the engines or the persona files knows about them.
- **Saved sessions** from before this change are migrated to the default names.

## Earlier (see the design doc)

- PokerKit 0.7.x pinned, wrapped behind `game_engine.rules`. eval7 for all equity.
- Stateless server: table state is rebuilt each request by replaying the current hand from its seed and action
  list. No table-state cache in V1.
- SQLite for sessions and hand history, JSON files for personas and charts.

## Open

- License. Undecided, since the project may be commercialized. Add one before the repo goes public.

## Fix: stale page after an update

The page was served without cache headers, so a browser could keep showing the old `index.html`
(old Opponents panel, styles as seat labels) while the server already ran new code and data.
`/` now sends `Cache-Control: no-cache`, so the browser checks for a new copy on every load.

## Fix: the deal replayed after the human acted first

The page treated any response with `seen === 0` as a new hand. When the human is first to act (UTG),
no action exists yet, so their own action is also sent with `seen` 0 and the cards were dealt again.
A hand is now new only when nothing is drawn for it yet (`display` missing or from another hand).
`tools/check_no_redeal.py` reproduces it in a browser (needs Playwright; not part of `make check`).

## Tester reports go behind a ReportStore interface (PR: bug report button)
Reports are saved through the `ReportStore` protocol (storage/report_store.py). The default is a JSONL file
(`POKERSIM_REPORTS_PATH`, default `var/reports.jsonl`), and every report is also written to the log, because
Cloud Run has no persistent disk and the log is the durable copy there. A Firestore store can implement the same
two methods later. Each report can attach the table context (seed, seats, actions), which is enough to replay
the hand since the engine is deterministic.

## Cloud Run deploy: Firestore for reports, localStorage for progress (PR: Firestore + deploy)
Per-tester progress already lives in each browser's localStorage, so the only server-side data is tester reports.
`FirestoreReportStore` keeps them (`POKERSIM_REPORT_STORE=firestore`); the log copy stays as a backup. The image
installs the optional `cloud` extra and honours Cloud Run's `PORT`. Deploys run from GitHub Actions on merge to main
using Workload Identity Federation (no stored keys).

## Peeking at opponents' cards is a debug tool, off by default (PR: phone layout)
Testers should not see opponents' cards by accident. Peek, show-all and bot reasons now sit behind a "Debug tools"
checkbox (remembered in localStorage, or `?debug=1`). When it is off the page never asks the server for peek cards.
"Reset my data" clears every `pokersim*` key in the browser; there is no server-side data to delete yet.

## Per-hand feedback is a coach, not a solver (PR: hand feedback)
Each decision of the human gets (a) equity against the ranges the bots' own range model assigns to the opponents
from their actions so far (`decision_state.opponent_ranges`, 400 samples, eval7), the price to call and the equity
needed, and (b) preflop only, a comparison with a reference chart (`REFERENCE_CHART = "l3_solid"` in
`hand_service.py`). A verdict is "good" when the chart plays the chosen action at least 50% of the time for that
hand, "mixed" from 10% to 50%, otherwise "off". The pending decision gets equity but no chart answer, so the page
never reveals the chart before the player acts. Postflop there is no verdict yet, only numbers. A true GTO
comparison would need a solver and is out of scope.

## Peeking is visible again; stakes are selectable; feedback replaces bug reports
Peeking at opponents' cards (click a seat, or "Show all opponents' cards") no longer sits behind the debug toggle,
because testers could not find it. Only the "why bots acted" reasons stay under "Debug tools". The request carries
`smallBlind` and `bigBlind` (default 1/2). The page offers $1/$2, $1/$3, $2/$5, $5/$5 and $5/$10; everyone starts
with 100 big blinds and a busted seat is topped back up to 100 big blinds. Changing stakes starts a new session.
The report form is now "Provide Feedback" with kinds comment (default), idea and bug; old stored reports stay valid.

## Table sizes 6 to 10 and a hand history instead of debug tools
The player picks 6, 7, 8, 9 or 10 players in the header (changing it starts a new session, like stakes). The engines
already supported 2 to 10 seats; the page layout is new (six-handed keeps its hand-tuned seats, other sizes sit on an
even oval) and the stress test now also runs 7 to 10 players. The coach's preflop chart is tuned for six-handed play
(`REFERENCE_TABLE_SIZE`), so other sizes get no chart verdict and a "No preflop chart reference" note; equity is
still shown. The "Debug tools" toggle and bot reasons are gone, and the API no longer sends `reason`. In their place is
a Hand history panel (actions with chip amounts, pot, board per street, showdown, result) for the current hand and
the last 25 hands of the session, kept in localStorage, with a Copy button. Events carry `put` and `potAfter`.
Bots' reasoning is never shown. Peeking is unchanged. Preflop decision records are still read, only to pace thinking time.

## Archetype realism: per-street call bonus, call-aware ranges, line-aware fold equity
A 760k-hand HUD-stat study (`docs/archetype_validation.md`, `tools/hud_stats.py`) found the bots fold too much to
flop c-bets, then call down and go to showdown far more often than real players. They also bluff more often into
players who have already called. The nit, solid regular and LAG play alike postflop. The persona dials could not fix
the first two problems, so three engine settings were added, all in `data/presets.json`:
- `callBonusFlop`, `callBonusTurn` and `callBonusRiver` replace the single `callBonus` on those streets (it still
  applies preflop). One value could not cut flop folding without raising showdown rates.
- `opponentRanges` (`betNarrows`, `callNarrows`, `betFloor`, `callFloor`) moves the postflop range-narrowing
  constants out of `decision_state.py`. `callNarrows` goes from 0.9 to 0.5, so a player who keeps calling is read as
  strong.
- `callerFoldFactor` (0.35): every bet an opponent called on an earlier street multiplies that opponent's fold chance.
  Before this, fold equity depended only on bet size.
The personas now have their own postflop biases (LAG aggression 1.0, solid 0.8, nit 0, fit-or-fold -0.4) and
sizing styles: the nit and solid favour 33% and 66% bets with low tell leakage. Each persona's `version` went up by
one. In the chart generator the nit, solid and LAG continue less often against 3-bets and 4-bets, and the maniac no
longer open-limps. The design doc still describes a single `callBonus` and fixed range constants, so it needs the
same update.
