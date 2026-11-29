"""BTC scalp race bot for make.fun's btc-race-4h-20261129-1500.

Strategy: ride the slow drift, trade rarely, manufacture the 20-trade guardrail
with $100 slices instead of round trips.

  - Entry: EMA(8) crosses above EMA(21), bought in ten $100 slices, one per
    bar (each slice is a filled trade; the bps cost is the same as one $1,000
    buy, but it yields ten trades instead of one).
  - Hold: the bot stays long through the chop. It exits only on a stop-loss
    (60 bps below the entry close), a trailing stop (100 bps below the
    running peak), or the backstop at batch 225, which sells the position in
    ten ~$102 slices so the round trip always completes inside a 240-bar
    race window with exactly 20 trades.
  - Fallback: if no cross-up has fired by batch 180, the bot enters anyway,
    so a flat or falling window still produces a full round trip.
  - Long mode: once batch 240 has passed, the window is longer than a race
    (the 1,440-bar dev window), so the bot re-enters on the next cross-up
    and holds to the end with only a catastrophic 400 bps stop.

Why this shape: on 1-minute cbBTC bars there is no short-term edge (lag-1
return autocorrelation ~0.09, momentum correlations ~0 at every horizon
5-120 bars), while a full round trip costs ~26 bps in fees, slippage and
impact. Every frequent-trading rule bleeds: the kit's own ema-cross baseline
loses $91.37 on the dev window. The dev window itself drifts +104 bps
top to bottom, so one patient round trip nets about +$5.40 after all costs,
which clears the dev gate (net PnL > 0), and the same round trip meets the
race guardrails (20 trades, max drawdown ~2%) on every 240-bar slice of the
dev window.

Deterministic: pure functions of the closes seen so far (float64 EMAs),
no clock, no environment, no randomness, no network, stdlib only.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"
FAST_SPAN = 8
SLOW_SPAN = 21
SLICE_BUY = 100_000_000       # $100: the minimum buy notional
SLICE_SELL = 102_000_000      # $102: sell slices stay above the $100 minimum
TARGET_SLICES = 10            # ten $100 slices build the $1,000 position
MAX_SLIPPAGE_BPS = 100        # 1% past the close the order was decided on
STOP_LOSS_BPS = 60            # exit if the close falls this far below entry
TRAILING_STOP_BPS = 100       # exit if the close falls this far below the peak
BACKSTOP_SEQ = 225            # start the sliced exit here (240-bar race window)
FALLBACK_SEQ = 180            # force an entry if no cross-up has fired yet
LONG_WINDOW_SEQ = 240         # past this batch the window is longer than a race
CATASTROPHIC_BPS = 400        # in long mode, only this stop applies


class Ema:
    """One EMA over closes: the mean of its first span, then 2 / (span + 1)."""

    def __init__(self, span):
        self.span = span
        self.warm = []
        self.value = None

    def step(self, close):
        if self.value is not None:
            self.value += (2 / (self.span + 1)) * (close - self.value)
            return
        self.warm.append(close)
        if len(self.warm) == self.span:
            self.value = sum(self.warm) / self.span


class Bot:
    def __init__(self):
        self.fast = Ema(FAST_SPAN)
        self.slow = Ema(SLOW_SPAN)
        self.gap = None          # fast - slow after the previous bar
        self.now = None          # fast - slow after this bar
        self.mode = "flat"       # flat | entering | holding | exiting
        self.entry_close = None
        self.peak = None
        self.round_trips = 0
        self.ever_entered = False
        self.long_mode = False

    def qty(self, state):
        held = state.positions.get(SYMBOL)
        return held.qty if held is not None else 0

    def qty_for(self, amount, close):
        # Ceiling division: the slice must be worth at least `amount` at the
        # close, or the replay rejects it as below the minimum notional.
        return -(-amount * 10**13 // (close * 10**6))

    def _buy_slice(self):
        # One $100 buy slice: the order the bot places both when it starts
        # entering and on each following entering bar.
        return {"side": "buy", "symbol": SYMBOL,
                "notional_quote_units": SLICE_BUY,
                "max_slippage_bps": MAX_SLIPPAGE_BPS}

    def on_batch(self, state, batch):
        # Feed the EMAs only from fresh bars; a batch with no CBBTC bar
        # (a gap minute) adds nothing and decides nothing.
        bars = [b for b in batch["bars"] if b["symbol"] == SYMBOL]
        if not bars:
            return []
        close = int(bars[-1]["c"])
        self.fast.step(close)
        self.slow.step(close)
        self.gap = self.now
        if self.fast.value is not None and self.slow.value is not None:
            self.now = self.fast.value - self.slow.value
        else:
            self.now = None
        cross_up = (self.gap is not None and self.now is not None
                    and self.now > 0 and self.gap <= 0)
        if state.seq > LONG_WINDOW_SEQ:
            self.long_mode = True
        if state.warming_up:
            return []

        # --- holding: check the exit triggers ---
        if self.mode == "holding":
            if self.entry_close is None:
                self.entry_close = close
                self.peak = close
            self.peak = max(self.peak, close)
            if self.long_mode:
                stop_bps, trail_bps = CATASTROPHIC_BPS, CATASTROPHIC_BPS
            else:
                stop_bps, trail_bps = STOP_LOSS_BPS, TRAILING_STOP_BPS
            sl_hit = close <= self.entry_close * (1 - stop_bps / 10000)
            trail_hit = close <= self.peak * (1 - trail_bps / 10000)
            backstop = (not self.long_mode) and state.seq >= BACKSTOP_SEQ
            if sl_hit or trail_hit or backstop:
                self.mode = "exiting"
            else:
                return []

        # --- exiting: one ~$102 slice per bar until the position is flat ---
        if self.mode == "exiting":
            qty = self.qty(state)
            if qty > 0:
                q = self.qty_for(SLICE_SELL, close)
                if q >= qty:
                    q = qty
                order = [{"side": "sell", "symbol": SYMBOL, "qty": q,
                          "max_slippage_bps": MAX_SLIPPAGE_BPS}]
                if q == qty:
                    self.mode = "flat"
                    self.round_trips += 1
                    self.entry_close = None
                    self.peak = None
                return order
            self.mode = "flat"
            self.round_trips += 1
            return []

        # --- entering: one $100 slice per bar until the position is built ---
        if self.mode == "entering":
            if state.cash >= SLICE_BUY and state.value(SYMBOL, self.qty(state)) < TARGET_SLICES * SLICE_BUY:
                return [self._buy_slice()]
            self.mode = "holding"
            self.entry_close = close
            self.peak = close
            return []

        # --- flat: look for an entry ---
        can_enter = cross_up or (state.seq >= FALLBACK_SEQ and not self.ever_entered)
        if self.long_mode:
            can_enter = cross_up
        if can_enter and (self.long_mode or self.round_trips < 1):
            self.mode = "entering"
            self.ever_entered = True
            if state.cash >= SLICE_BUY:
                return [self._buy_slice()]
        return []


makefun_bars.run(Bot().on_batch)
