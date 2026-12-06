# Postflop simulation

Six starter personas at a six-handed table, 100 big blind stacks, 30,000 hands, each persona using its own
`chartAdherence`. Run with `python tools/simulate_preflop.py --hands 30000 --adherence preset`.

```
30000 hands, 6 seats, 91s (331 hands/s)

persona            hands    VPIP    target     PFR    target  ok
dave_station       30000   60.3%     50-70    4.1%       2-8  yes
fit_or_fold        30000   26.4%     20-28    4.5%       4-9  yes
lag_regular        30000   35.7%     30-38   28.5%     24-30  yes
maniac             30000   55.5%     50-70   31.9%     30-45  yes
nit                30000   12.3%     10-14    8.2%      8-11  yes
solid_regular      30000   23.1%     20-26   17.6%     15-20  yes

Postflop (the full decision pipeline)
persona             AF   WTSD%   cbet%  fold to bet%  saw flop%  outside target
dave_station      0.57    38.6    55.9          34.3       55.4  wtsd
fit_or_fold       5.44    29.8    55.8          57.0       20.5  af
lag_regular       2.21    30.4    41.8          61.1       27.6  cbet, foldToBet
maniac            5.44    31.6    75.0          57.5       46.0  foldToBet
nit               2.30    32.0    50.2          54.4       12.5  wtsd, cbet
solid_regular     2.07    31.9    46.0          59.2       19.9  wtsd, cbet, foldToBet
```

AF is bets and raises divided by calls. WTSD is the share of flops seen that reached showdown. C-bet is a flop
bet by the preflop aggressor when checked to. Fold to bet is a fold when facing a flop bet. The target ranges
for these four stats in `data/personas/*.json` are my estimates of plausible $1/$2 behavior, not measured data.
Review them.

## Facing an all-in

`python tools/simulate_shoves.py flop 300` (or `preflop`). A scripted player shoves 100 big blinds at its first
chance and five copies of one persona respond. Hands are random, so this is the call rate against a very wide
shoving range. My rough targets are my estimates, to review.

```
call rate facing a shove on flop
dave_station     1096 decisions   call  42.0%
fit_or_fold       482 decisions   call  12.2%
lag_regular       396 decisions   call  30.3%
maniac            646 decisions   call  37.2%
nit               336 decisions   call  11.0%
solid_regular     375 decisions   call  30.4%
```
Targets, flop: Dave 50, fit-or-fold 12, LAG 30, maniac 40, nit 8, solid 22.

```
call rate facing a shove on preflop
dave_station     1218 decisions   call  56.4%
fit_or_fold       892 decisions   call   7.7%
lag_regular       973 decisions   call  16.1%
maniac           1110 decisions   call  42.2%
nit               836 decisions   call   9.6%
solid_regular     909 decisions   call  11.3%
```
Targets, preflop: Dave 45, fit-or-fold 8, LAG 18, maniac 40, nit 7, solid 12.

Before slice 7 the flop table was 0 to 7 percent for everyone, Dave included.

## Where the bots miss their (estimated) targets

- **Fold to a flop bet** is a little above target for the LAG, the maniac and the solid regular, and the LAG and
  nit c-bet a bit less than their targets. One knob moves most of it: `callBonus` in `data/presets.json` (lower
  makes bots fold more, higher call more).
- **Fit-or-fold** has an aggression factor of 5.4 against a target of 1 to 3, because it calls so rarely (its
  stickiness is -0.4, which also keeps its VPIP in range after a forgotten chart).
- **Dave and the nit** go to showdown a few points off their targets. The targets are guesses.
