# Postflop simulation

Six starter personas at a six-handed table, 100 big blind stacks, 30,000 hands, each persona using its own
`chartAdherence`. Run with `python tools/simulate_preflop.py --hands 30000 --adherence preset`.

```
30000 hands, 6 seats, 77s (390 hands/s)

persona            hands    VPIP    target     PFR    target  ok
dave_station       30000   52.2%     50-70    4.0%       2-8  yes
fit_or_fold        30000   16.0%     20-28    4.2%       4-9  NO
lag_regular        30000   36.1%     30-38   29.4%     24-30  yes
maniac             30000   52.5%     50-70   31.4%     30-45  yes
nit                30000   10.8%     10-14    8.2%      8-11  yes
solid_regular      30000   23.1%     20-26   17.7%     15-20  yes

Postflop (the full decision pipeline)
persona             AF   WTSD%   cbet%  fold to bet%  saw flop%  outside target
dave_station      0.55    41.5    57.5          28.2       46.4  wtsd
fit_or_fold       2.93    33.4    59.7          47.6       13.5  wtsd
lag_regular       2.08    32.0    47.0          56.7       26.2  cbet, foldToBet
maniac            4.97    32.9    77.0          55.4       40.8  wtsd, foldToBet
nit               2.25    32.3    51.9          52.9       10.2  wtsd, cbet
solid_regular     1.96    35.3    49.8          52.5       18.5  wtsd, cbet
```

AF is bets and raises divided by calls. WTSD is the share of flops seen that reached showdown. C-bet is a flop
bet by the preflop aggressor when checked to. Fold to bet is a fold when facing a flop bet. The target ranges
for these four stats in `data/personas/*.json` are my estimates of plausible $1/$2 behavior, not measured data.
Review them.

## Facing an all-in (slice 7)

`python tools/simulate_shoves.py flop 300` (or `preflop`). A scripted player shoves 100 big blinds at its first
chance and five copies of one persona respond. Hands are random, so this is the call rate against a very wide
shoving range. My rough targets are in brackets (estimates, to review).

```
call rate facing a shove on flop
dave_station      973 decisions  call  37.0%
fit_or_fold       418 decisions  call  17.0%
lag_regular       393 decisions  call  30.3%
maniac            634 decisions  call  38.8%
nit               307 decisions  call   9.4%
solid_regular     374 decisions  call  30.5%
```
Targets, flop: Dave 50, fit-or-fold 12, LAG 30, maniac 40, nit 8, solid 22.

```
call rate facing a shove on preflop
dave_station     1140 decisions  call  28.3%
fit_or_fold       857 decisions  call   6.2%
lag_regular       973 decisions  call  16.0%
maniac           1091 decisions  call  40.1%
nit               827 decisions  call   9.1%
solid_regular     909 decisions  call  11.2%
```
Targets, preflop: Dave 45, fit-or-fold 8, LAG 18, maniac 40, nit 7, solid 12.

Before slice 7 the flop table was 0 to 7 percent for everyone, Dave included.

## Where the bots miss their (estimated) targets

- **Showdown rate** is a few points above target for four bots and fold to a bet is a little high for the LAG
  and the maniac. Both come from one knob (`callBonus` in `data/presets.json`); lower makes bots fold more.
- **Fit-or-fold** VPIP is below target because the chart-adherence fallback is still check or fold.
- **Dave** still calls a preflop shove less than a station would (28 against 45), because the call range comes
  from his chart's `vs_3bet` and `vs_4bet` spots. Widen those two spots in his chart to change it.
- **LAG and solid regular** c-bet 47 and 50 percent, a little under target.
