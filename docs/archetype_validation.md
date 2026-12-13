# Archetype validation: do the bots play like their real-world types?

Analysis only. No bot behaviour was changed. Harness: `python tools/hud_stats.py` (new, reads every stat off the
hand's action log).

## What was run

| Run | Hands | Notes |
|---|---|---|
| Mixed table, 6 seats | 100,000 | one of each persona, each persona's own `chartAdherence` (how the product plays) |
| Mixed table, 7 / 8 / 9 / 10 seats | 60,000 each | personas repeat in file order (7 seats adds a second Dave, 8 a second fit-or-fold, 9 a second LAG, 10 a second maniac) |
| Solo tables (one persona in every seat), 6 and 9 seats | 15,000 each | isolates the persona from its opponents |
| Stakes $1/$3, $2/$5, $5/$5, $5/$10, 6 seats | 20,000 each | |
| Chart-only (adherence 1.0), 6 seats | 40,000 | |

About 760,000 hands in total. Stacks reset to 100 big blinds every hand, no rake, bots only. Every stat below is
6-max, mixed table, 100k hands unless said otherwise. Nothing depends on the stakes: all five stake levels give the
same stats within noise, so stakes are not a realism concern. Chart-only adherence moves VPIP/PFR by 0 to 7 points
for Dave, the maniac and fit-or-fold only.

## Reference ranges and sources

These are community and training-site rules of thumb, not peer-reviewed. Archetype labels are loose and sites
disagree, so treat each range as a band, not a hard line.

| Archetype | Published numbers | Source |
|---|---|---|
| Nit | VPIP about 10-15, PFR about 8-12 | [Hand2Note](https://h2ncom-prerendering-app.azurewebsites.net/Blog/Features/exploiting-different-types-of-opponents-in-poker) |
| TAG (6-max) | 20/17 ideal; AF 3; 3-bet 7; fold to 3-bet 65; steal 35; fold to steal 70; flop c-bet 70, turn 50; fold to flop c-bet 60; WTSD 27 | [BlackRain79](https://www.blackrain79.com/2017/10/what-are-the-best-poker-hud-stats.html) |
| LAG | 27/25, AF 4 (BlackRain79); 35/22 example (Hand2Note) | same two sources |
| Calling station | VPIP 35-55, PFR 4-12, AF under 1.5, WTSD 33+ | [VIP Grinders](https://www.vip-grinders.com/poker-strategy/what-is-a-fish-in-poker/); Hand2Note says VPIP 40+, PFR 5-10 |
| Maniac | VPIP 40+, PFR 30+, AF 5+, 3-bet above 12 | VIP Grinders; Hand2Note says VPIP 30+, PFR 20+ |
| Fit-or-fold | VPIP 25+, PFR 5-15, AF low, WTSD low | Hand2Note |
| Fish flags | VPIP above 35 (6-max), limp above 15%, WTSD above 32 | VIP Grinders |
| Population | AF 1-3, WTSD 20-32, c-bet 55-88 | [PokerListings](https://www.pokerlistings.com/poker-strategies/cash-game-nl-holdem/interpreting-your-opponents-stats) |
| Population | WTSD 25-28, W$SD 50-52, fold to 3-bet 55-62, winning AF 2-3.5, a 35/8 player is a station | [Deuces Cracked](https://www.deucescracked.com/poker/strategy/hud-stats) |
| Winning full-ring | VPIP 15-27, c-bet 70-90, defend vs c-bet at least 55% (fold 45% or less), WTSD 17-25 | [PokerTraining](https://www.pokertraining.com/poker/poker_statistics.php) |

## Where the bots land (6-max, mixed table)

| Stat | Dave (station) | Fit-or-fold | LAG | Maniac | Nit | Solid (TAG) |
|---|---|---|---|---|---|---|
| VPIP / PFR | 60 / 4.2 | 26 / 4.4 | 35.5 / 28.5 | 55.5 / 32 | 12 / 7.8 | 23 / 17.6 |
| Limp % | 53 | 26 | 5.8 | 15.6 | 3.0 | 2.9 |
| 3-bet % | 2.1 | 2.6 | 13.1 | 19.9 | 5.2 | 8.7 |
| Fold to 3-bet % | 1.4 | 39 | 52 | 22 | 32 | 51 |
| 4-bet when 3-bet % | 34 | 19 | 27 | 26 | 37 | 29 |
| BB fold vs steal % | 7.5 | 74 | 69 | 23 | 87 | 77 |
| Flop c-bet % | 56 | 56 | 42 | 76 | 52 | 48 |
| Turn barrel after c-bet % | 47 | 64 | 73 | 87 | 64 | 77 |
| Fold to flop c-bet % | 43 | 68 | 73 | 61 | 68 | 69 |
| Fold to turn barrel % | 29 | 59 | 20 | 27 | 35 | 25 |
| Check-raise flop % | 0.9 | 16.9 | 2.7 | 5.8 | 5.2 | 2.3 |
| AF / AFq | 0.6 / 28 | 4.9 / 57 | 2.2 / 46 | 5.5 / 67 | 2.4 / 48 | 2.1 / 46 |
| WTSD / W$SD | 40 / 44 | 31 / 53 | 34 / 52 | 34 / 37 | 36 / 55 | 35 / 53 |
| Net bb/100 | -190 | +9 | +69 | -32 | +56 | +87 |

## Deviations, ranked by how much they hurt the "practice exploiting this type" goal

**1. Nit, solid and LAG play the same postflop game (high).** AF 2.1 to 2.4, AFq 46 to 48, WTSD 34 to 36 for all
three. The LAG and the solid regular have the identical `biases` block (`aggression: 0.5`, nothing else), so the
only thing that separates them is preflop. Real LAGs run AF near 4 and c-bet and barrel far more than a TAG; real
nits are passive and fold to pressure. A learner cannot practise "attack the nit's c-bet fold, call the LAG down
light" because the postflop tendencies are not there. *Fix:* give each persona its own postflop bias block
(LAG aggression about 0.8 and positive looseness, nit negative aggression and high riskAversion, solid in between).
Data only, in `data/personas/*.json`.

**2. Showdown frequency is station-level for everyone, and explodes at bigger tables (high).** WTSD: nit 36 (target
22-30, real 22-28), solid 35 (real about 27), LAG 34, maniac 34. Published flag for a calling station is 32+.
With more seats it gets worse: at 10 seats the nit is at 47, Dave 52, solid 43, LAG 41, versus real full-ring
17-25 (PokerTraining). Dave and the nit are separated by 4 points where real life has 15+. There is also a cliff
by street: LAG folds 73% to a flop c-bet but only 20% to a turn barrel, solid 69% then 25%. Bots give up easily on
the flop and then call down whatever survived. *Fix:* make fold propensity depend on street (more folding to turn
and river bets for nit, solid and fit-or-fold) and tie WTSD targets to table size. Needs a small code change in
scoring or biases, plus data.

**3. Fold to c-bet is far too high for everyone (high).** 61 to 73% for every persona but Dave. Sources put the
population at about 40 to 55% (PokerTraining says defend at least 55%, BlackRain79's own TAG folds 60%). The maniac
folds 56% to any flop bet and 61% to a c-bet, where a real maniac stays under about 40%. This makes every c-bet
profitable, which trains the wrong habit. *Fix:* `callBonus` in `data/presets.json` is -0.15, but the comment in
`decision_engine/scoring.py` says it exists to stop bots over-folding. That is a doc/code disagreement worth
resolving first: try 0 to +0.05 and re-run, then add persona `looseness` for maniac and LAG.

**4. C-bet / barrel shape is inverted (medium-high).** Flop c-bet is low (solid 48, LAG 42; sources say 55 to 70
and up to 88 for winners) and collapses at 7+ seats (solid 32, LAG 24 to 28), while the turn barrel after a
c-bet is very high (solid 77, LAG 73, maniac 87; sources say about 40 to 50). So when a bot does c-bet it almost
always has it, and a learner can fold to every second barrel. Solo 6-max tables show 54 to 63% c-bets, so the cause
is multiway pots plus a value-only c-bet range. *Fix:* a c-bet frequency dial for heads-up pots and a lower
barrel rate for non-maniacs. Needs code.

**5. Nit continues too often against a 3-bet (medium).** Folds to a 3-bet 32% at 6 seats (21% at 10), 4-bets 37 to
42%. Real nits and the population fold 55 to 70%. Solid folds 51 against a TAG reference of 65 and a population
55 to 62. *Fix:* narrow the nit's and solid's `vs_3bet` rules in the chart generator.

**6. Fit-or-fold is aggressive and trappy, not passive (medium).** AF 4.9 to 6.9 (its own target is 1 to 3,
Hand2Note says "low"), check-raise 17 to 19% (maniac 6 to 11%, everyone else 5% or less), because
`stickiness: -0.4` makes it raise or fold and never call. WTSD swings between 14% (solo table) and 39% (7 seats).
*Fix:* drop the negative stickiness, give it a small negative `aggression`, and lower raise propensity for weak and
medium holdings.

**7. Maniac is right preflop, wrong in places postflop (medium).** VPIP 55, PFR 32, 3-bet 20, AF 5.5, c-bet 76 all
fit the sources. But AF falls to 2.2 at a solo table and 4.1 at 10 seats, it limps 15.6% (real maniacs almost
never limp, and 15% is the fish flag), folds 56% to flop bets, and PFR slides to 26.5 at 10 seats (sources say
30+). *Fix:* remove limp from the maniac chart, raise `stickiness` or `looseness`, keep the aggression.

**8. Preflop drift with table size (medium-low).** Everyone tightens as seats are added: solid 23 to 19 VPIP, LAG
35.5/28.5 to 29.9/22.0, nit 12/7.8 to 10.4/6.2, maniac PFR 32 to 26.5, Dave 60 to 55. Some tightening is
realistic (full-ring reference VPIP 15 to 27), but the nit's PFR drops under its 8 to 11 target and the maniac's under
30. This is the known spot-mix issue in `docs/preflop_simulation.md`. *Fix:* refit charts to a measured spot mix
for 9-max, or add a per-table-size looseness offset for LAG, maniac and nit.

**9. LAG preflop is a bit extreme (low-medium).** VPIP 35.5 is above the 27 to 35 band, PFR/VPIP is 80%, 3-bet
13% (high end of anything cited), folds 52% to a 3-bet and 69% in the BB against a steal (a LAG should defend more
than a TAG, about 55 to 60).

**10. Calling station is mostly right, one flag (low).** AF 0.6, PFR 4.2, fold to 3-bet 1%, BB fold vs steal 7.5%,
W$SD 38 to 44, WTSD 40+ all match. VPIP 60 is above the cited 35 to 55 but inside the persona's own 50 to 70 target.
It loses 190 to 230 bb/100, which I could not benchmark against any published figure. Decide whether that is too
generous a target for a learner.

**11. Not checkable from citable sources (low).** Postflop bet sizes (nit and solid bet pot or larger about 46% and 36%
of the time, with 11 to 18% overbets), and 3-bet sizing (3.6 to 3.8x for every persona, including maniac and Dave).

## What already matches

Preflop VPIP and PFR for all six at 6-max sit inside the cited bands. Maniac 3-bet and AF, station AF and
fold-to-3-bet, TAG steal (37 vs 35) and BB fold vs steal (77 vs 70), and the nit's 12/7.8 are all close.
Win-rate order is plausible (solid, LAG and nit win, maniac loses a little, Dave loses a lot). Stakes make no
difference.

## Caveats

Sources are rules of thumb, not a data set. Live and online populations differ (about 4% vs 8% 3-bet). A mixed
bot table is not a real population: results depend on who sits there, as the solo-table runs show (maniac AF 5.5
mixed vs 2.2 solo; fit-or-fold WTSD 31 vs 14.5). The existing persona `targetStats` are the author's estimates,
and several are far from the published numbers above (nit WTSD 22-30, TAG c-bet 50-70).

## Suggested follow-up PR (not started)

In order: (1) per-persona postflop biases and the `callBonus` fix, data only; (2) nit and solid `vs_3bet`
and maniac limp chart edits; (3) fit-or-fold stickiness; (4) the street-dependent folding and c-bet dial, which
need code. After each step, re-run `python tools/hud_stats.py --hands 100000 --seats 6` and the 9-seat run.
