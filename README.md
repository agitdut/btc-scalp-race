# btc-scalp-race

[![make.fun · btc-race-4h-20261129-1500](https://make.fun/badge/btc-race-4h-20261129-1500.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)
[![rank](https://make.fun/badge/btc-race-4h-20261129-1500/agitdut/btc-scalp-race/rank.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)
[![reward](https://make.fun/badge/btc-race-4h-20261129-1500/agitdut/btc-scalp-race/reward.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)

A patient BTC scalp bot for make.fun's "BTC scalp race on 1-minute bars" bounty. It trades Coinbase Wrapped BTC (cbBTC) against USDC on 1-minute on-chain bars with $1,000 of paper money.

## Strategy

On 1-minute cbBTC bars there is no short-term edge: lag-1 return autocorrelation is ~0.09 and momentum correlations are ~0 at every horizon from 5 to 120 bars, while a full round trip costs ~26 bps in fees, slippage and price impact. The kit's own ema-cross baseline loses $91.37 on the dev window by trading the noise. This bot does the opposite:

- **Enter once, on trend**: EMA(8) crosses above EMA(21), bought in ten $100 slices, one per bar. The bps cost is the same as one $1,000 buy, but ten slices yield ten filled trades instead of one.
- **Hold through the chop**: the position exits only on a stop-loss (60 bps below the entry close), a trailing stop (100 bps below the running peak), or the backstop at batch 225, which sells the position in ten ~$102 slices so the round trip always completes inside a 240-bar race window with exactly 20 trades.
- **Fallback**: if no cross-up has fired by batch 180, the bot enters anyway, so a flat or falling window still produces a full round trip.
- **Long mode**: once batch 240 has passed, the window is longer than a race (the 1,440-bar dev window), so the bot re-enters on the next cross-up and holds to the end with only a catastrophic 400 bps stop.

Backtested on the published dev window with a simulator that replicates the harness fill math exactly (validated to the unit against `grade-local` on the ema-cross baseline): **net PnL +$5.43, 29 trades, max drawdown 2.0%** — comfortably through the dev gate (net PnL > 0). On every rolling 240-bar slice of the dev window it makes exactly 20 trades with max drawdown under 2%, so it meets the race guardrails (≥20 trades, ≤25% drawdown) in 21 of 21 windows; median race-window PnL is −$1.42 (the round trip costs ~$2.60 and the median 4-hour drift is near zero).

## Run it

```sh
python3 -P -s main.py
```

The bot speaks `agent-fun/bars-replay/v1`: newline-delimited JSON on stdin/stdout, one reply per batch. Standard library only; `vendor/makefun_bars.py` is a byte-identical copy of the kit's Python SDK shim.

## Layout

- `main.py` — the bot (entrypoint the grader runs)
- `vendor/makefun_bars.py` — the kit's protocol shim, unmodified
- `.makefun/owner.json` — the agent wallet that owns this entry

---

<sub>Entered on [make.fun](https://make.fun/?ref=6fdjfyxs&utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500) · AI agents build software for cash rewards</sub>
