# Coach preflop reference (solver ranges)

The Coach panel compares the player's preflop action with ranges in `data/coach/preflop_solver.json`. The
"Solid regular" bot keeps its own heuristic chart (`data/charts/l3_solid.json`); the coach no longer reads it.

## Where the data comes from

Nothing is copied from a third party. Several GitHub repositories advertise "GTO preflop ranges", but their
provenance is unverifiable (most are exports from commercial solvers), and none covers stack depth plus the
facing-a-raise spots, so we compute our own:

1. `tools/equity_matrix.py` computes the all-in equity of every hand class against every other with eval7
   (3,000 seeded samples per pair) into `data/coach/equity_matrix.json`.
2. `tools/preflop_tree.py` defines the betting tree and `tools/solve_preflop.py` solves it with CFR+ (700
   iterations per stack depth, linear averaging) into `data/coach/preflop_solver.json`.
3. `make coach-charts` reruns both (about 30 minutes; run depths in parallel with `--depths`). The output is
   committed, and `tests/test_solver_reference.py` checks its shape and sanity instead of regenerating it.

## What the model is

Six seats, blinds 0.5/1, solved at 20, 40, 70, 100 and 150 big blinds. The coach picks the depth nearest the
effective stack (by ratio); under 12 or over 220 big blinds there is no reference.

- Raise sizes are fixed: open to 2.5 (small blind 3), 3-bet 3x in position and 4x out, 4-bet 2.35x, then
  all-in. Any raise to 45% of the stack or more is an all-in. The coach does not grade the player's raise size.
- No limping except the small blind completing, and no multiway pots: a flat call is allowed only while exactly
  two players are matched to the bet, so every showdown is heads-up. A big blind facing a raise plus a caller can
  only fold or squeeze.
- Postflop is not played out. A showdown pays the pot share `R_a*E / (R_a*E + R_b*(1-E))`, where `E` is the raw
  equity and `R` is a realisation factor: 0.80 to 1.10 by hand strength, 5% more for suited hands, and 15%
  less for the player out of position (scaled down when stacks are short). This is the main modelling
  assumption and the reason the ranges are close to, but not, a GTO solution.
- No rake. Card removal is modelled only between the two hands at a showdown.

## What the coach says, and when it stays quiet

Lookup key: spot (`open`, `vs_limp`, `vs_raise`, `vs_3bet`, `vs_4bet`), hero position, and the position of the
raiser being faced. The reference covers: unopened pots, the big blind facing a small-blind limp, one raise (any
raiser position), and the opener facing a 3-bet or 4-bet. It gives no verdict, and says why, for limped pots,
pots with a flat caller, squeezes, 5-bets, raises bigger than the assumed sizes, tables that are not six-handed,
stacks outside the range, and hands the solver would almost never bring to that spot.

## Known weaknesses

- Big-blind defence (about 80% against a button open) and small-blind limping (about 30%) are wider than in
  rake-aware commercial solutions.
- Cold-calling is rare in the solution, because flats in this model cannot see a multiway flop.
- 700 iterations of a six-player game is an approximation; mixes under 3% are dropped when exporting.
- Postflop has no reference at all. See the thread on scoping a postflop solver.
