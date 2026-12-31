# Scorecard 2026-12-31

## Bot vs S&P 500 ($75 since 2026-10-13 12:40 ET)
**Bot $66.78 (-10.96%) vs S&P 500 $69.66 (-7.12%): the bot is behind by $2.88.**
Same money in the Nasdaq 100 (QQQ): $66.79 (-10.95%).
Core rule on paper (TQQQ/SPY rule at official closes from the go-live day's close, no picks): $54.82 (-26.90%). The gap between this and the account is the picks plus execution slippage.

| day | bot $ | $ in S&P 500 (SPY) | $ in QQQ | core rule $ |
|---|---|---|---|---|
| 2026-12-18 | 69.02 | 70.13 | 68.36 | 56.71 |
| 2026-12-21 | 69.41 | 70.59 | 68.38 | 57.08 |
| 2026-12-22 | 69.25 | 70.27 | 67.62 | 56.83 |
| 2026-12-23 | 69.70 | 70.83 | 68.45 | 57.28 |
| 2026-12-24 | 69.71 | 71.37 | 68.59 | 57.72 |
| 2026-12-25 | 69.69 | 71.37 | 68.59 | 57.72 |
| 2026-12-28 | 69.08 | 71.24 | 68.50 | 57.61 |
| 2026-12-29 | 68.73 | 70.99 | 68.02 | 57.41 |
| 2026-12-30 | 68.54 | 70.37 | 67.56 | 56.90 |
| 2026-12-31 | 66.78 | 69.66 | 66.79 | 54.82 |
(Deposits or withdrawals would distort this; reset benchmark.since in config.json after one.)

## Scalper, last 5 sessions
| day | trips | winners | P&L $ |
|---|---|---|---|
| 2026-10-26 | 1 | 0 | -0.04 |
| 2026-10-27 | 1 | 0 | -0.03 |
| 2026-10-28 | 1 | 0 | -0.04 |
| 2026-10-29 | 1 | 1 | 0.02 |
| 2026-10-30 | 1 | 0 | -0.04 |

| symbol | trips | winners | P&L $ |
|---|---|---|---|
| SQQQ | 5 | 1 | -0.12 |

| exit reason | trips | winners | P&L $ |
|---|---|---|---|
| end of session | 1 | 1 | 0.02 |
| stop | 4 | 0 | -0.14 |

## Research picks, all closed
| closed | pick | P&L $ | P&L % | why closed |
|---|---|---|---|---|
| 2026-10-08 | 2026-10-07-CEG | -0.74 | -5.0% | Claude asked to close |
| 2026-10-09 | 2026-10-07-SH | 0.03 | 0.2% | Claude asked to close |
| 2026-10-09 | 2026-10-08-1420-SOXS | -0.11 | -0.7% | Claude asked to close |
| 2026-10-09 | 2026-10-09-HUM | -0.32 | -1.3% | Claude asked to close |
| 2026-10-13 | 2026-10-07-1420-PENG | 2.07 | 8.3% | Claude asked to close |
| 2026-10-13 | 2026-10-13-UNH | 0.42 | 1.7% | Claude asked to close |
| 2026-10-15 | 2026-10-15-1020-SQQQ | -0.25 | -1.3% | Claude asked to close |
| 2026-10-15 | 2026-10-14-AZZ | -0.82 | -4.3% | Claude asked to close |
| 2026-10-16 | 2026-10-16-1320-SQQQ | 0.11 | 1.0% | day trade: end of day |
| 2026-10-19 | 2026-10-19-1120-TQQQ | -0.15 | -1.4% | Claude asked to close |
| 2026-10-20 | 2026-10-20-1120-TQQQ | -0.11 | -1.0% | day trade: end of day |
| 2026-10-22 | 2026-10-20-HAL | -0.55 | -3.0% | Claude asked to close |
| 2026-10-26 | 2026-10-23-1120-TQQQ | 0.12 | 1.1% | day trade: end of day |
| 2026-10-27 | 2026-10-20-MMM | 0.14 | 1.2% | max hold of 7 days |
| 2026-10-29 | 2026-10-23-LMT | 1.1 | 10.1% | profit target (10.1%) |
| 2026-10-30 | 2026-10-27-1020-CLS | -0.76 | -6.9% | Claude asked to close |
| 2026-11-03 | 2026-10-26-1020-TSLA | 0.2 | 1.8% | max hold of 8 days |
| 2026-11-20 | 2026-11-10-SANM | -1.07 | -15.6% | stop loss (-15.6%) |
| 2026-11-25 | 2026-11-23-1020-NVDA | -1.0 | -17.1% | stop loss (-17.0%) |
| 2026-11-30 | 2026-11-02-EL | 0.28 | 2.6% | max hold of 28 days |
| 2026-11-30 | 2026-11-02-IDXX | 1.61 | 8.8% | max hold of 28 days |
| 2026-12-01 | 2026-11-03-RVTY | -1.81 | -9.9% | max hold of 28 days |
| 2026-12-02 | 2026-12-02-GTLB | 0.45 | 4.2% | Claude asked to close |
| 2026-12-07 | 2026-12-03-FIVE | -1.67 | -14.9% | Claude asked to close |
| 2026-12-08 | 2026-12-01-1420-AMD | -0.66 | -9.2% | Claude asked to close |
| 2026-12-11 | 2026-12-08-1020-SAIL | -0.5 | -7.2% | Claude asked to close |
| 2026-12-11 | 2026-12-01-1420-HUT | -1.11 | -15.4% | Claude asked to close |
| 2026-12-28 | 2026-11-30-SMMT | 1.26 | 18.0% | max hold of 28 days |
| 2026-12-30 | 2026-12-02-1420-ARGX | -0.02 | -0.2% | max hold of 28 days |

Picks: 29 closed, 12 winners, $-3.86 total.

## Claude's direction calls (scalp_bias vs QQQ 9:35-15:15)
| day | bias | QQQ move | right? |
|---|---|---|---|
| 2026-12-17 | neutral | +2.05% | - |
| 2026-12-18 | neutral | +1.66% | - |
| 2026-12-21 | neutral | -0.41% | - |
| 2026-12-22 | neutral | -0.30% | - |
| 2026-12-23 | neutral | +1.16% | - |
| 2026-12-24 | neutral | -0.10% | - |
| 2026-12-28 | neutral | +0.42% | - |
| 2026-12-29 | neutral | -0.57% | - |
| 2026-12-30 | neutral | -1.23% | - |
| 2026-12-31 | neutral | -0.55% | - |

Bull/bear calls: 8 of 10 right.

## Tuner
Learning is off in config.json; nothing changed.
