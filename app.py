"""Read-only XAUUSD signal dashboard for a running MetaTrader 5 terminal."""

from __future__ import annotations

import queue
import threading
import time
import tkinter as tk
from tkinter import ttk

import MetaTrader5 as mt5
import pandas as pd

APP_TITLE = "XAUUSD Signal Desk"
DEFAULT_SYMBOL = "XAUUSD"
POLL_SECONDS = 5
BARS_TO_LOAD = 250

TIMEFRAMES = {
    "M5": mt5.TIMEFRAME_M5,
    "M15": mt5.TIMEFRAME_M15,
    "M30": mt5.TIMEFRAME_M30,
    "H1": mt5.TIMEFRAME_H1,
    "H4": mt5.TIMEFRAME_H4,
}


def indicators(rates: list) -> pd.DataFrame:
    """Return closed-candle data with a small set of transparent indicators."""
    frame = pd.DataFrame(rates)
    frame["ema20"] = frame["close"].ewm(span=20, adjust=False).mean()
    frame["ema50"] = frame["close"].ewm(span=50, adjust=False).mean()

    delta = frame["close"].diff()
    gains = delta.clip(lower=0)
    losses = -delta.clip(upper=0)
    avg_gain = gains.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    avg_loss = losses.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    relative_strength = avg_gain / avg_loss.replace(0, float("nan"))
    frame["rsi"] = (100 - (100 / (1 + relative_strength))).fillna(50)

    macd = frame["close"].ewm(span=12, adjust=False).mean() - frame["close"].ewm(span=26, adjust=False).mean()
    frame["macd_hist"] = macd - macd.ewm(span=9, adjust=False).mean()

    previous_close = frame["close"].shift(1)
    true_range = pd.concat(
        [frame["high"] - frame["low"], (frame["high"] - previous_close).abs(), (frame["low"] - previous_close).abs()],
        axis=1,
    ).max(axis=1)
    frame["atr"] = true_range.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    return frame


def make_signal(frame: pd.DataFrame, entry: float, point: float, digits: int) -> dict:
    """Build a rule-based setup; confidence means indicator agreement, not win odds."""
    candle = frame.iloc[-1]
    bullish_votes = [
        candle["close"] > candle["ema20"] > candle["ema50"],
        50 <= candle["rsi"] <= 70,
        candle["macd_hist"] > 0,
    ]
    bearish_votes = [
        candle["close"] < candle["ema20"] < candle["ema50"],
        30 <= candle["rsi"] <= 50,
        candle["macd_hist"] < 0,
    ]
    buy_score = sum(bullish_votes)
    sell_score = sum(bearish_votes)
    signal = "BUY" if buy_score >= 2 and buy_score > sell_score else "SELL" if sell_score >= 2 and sell_score > buy_score else "WAIT"
    score = max(buy_score, sell_score) * 100 // len(bullish_votes)

    atr = float(candle["atr"])
    if signal == "BUY":
        stop_loss, take_profit = entry - atr, entry + (1.5 * atr)
    elif signal == "SELL":
        stop_loss, take_profit = entry + atr, entry - (1.5 * atr)
    else:
        stop_loss = take_profit = None

    target_move_pct = (abs(take_profit - entry) / entry * 100) if take_profit is not None and entry else None
    spread = (mt5.symbol_info_tick(DEFAULT_SYMBOL).ask - mt5.symbol_info_tick(DEFAULT_SYMBOL).bid) if mt5.symbol_info_tick(DEFAULT_SYMBOL) else None
    return {
        "signal": signal,
        "confidence": score,
        "entry": entry,
        "stop_loss": stop_loss,
        "take_profit": take_profit,
        "target_move_pct": target_move_pct,
        "rsi": float(candle["rsi"]),
        "ema20": float(candle["ema20"]),
        "ema50": float(candle["ema50"]),
        "atr": atr,
        "spread": spread,
        "digits": digits,
        "bar_time": pd.to_datetime(int(candle["time"]), unit="s").strftime("%Y-%m-%d %H:%M UTC"),
    }


class SignalDesk(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("760x620")
        self.minsize(680, 560)
        self.configure(bg="#0b1220")

        self.symbol_var = tk.StringVar(value=DEFAULT_SYMBOL)
        self.timeframe_var = tk.StringVar(value="M15")
        self.status_var = tk.StringVar(value="Connecting to MetaTrader 5…")
        self.result_queue: queue.Queue = queue.Queue()
        self.stop_event = threading.Event()
        self._build_ui()
        self.worker = threading.Thread(target=self._mt5_worker, daemon=True)
        self.worker.start()
        self.after(200, self._consume_results)
        self.protocol("WM_DELETE_WINDOW", self._close)

    def _build_ui(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TCombobox", fieldbackground="#172235", background="#172235", foreground="#e5e7eb")

        header = tk.Frame(self, bg="#0b1220")
        header.pack(fill="x", padx=26, pady=(22, 14))
        tk.Label(header, text="XAUUSD SIGNAL DESK", bg="#0b1220", fg="#f8fafc", font=("Segoe UI", 20, "bold")).pack(anchor="w")
        tk.Label(header, text="Live market data · rule-based analysis · signals only", bg="#0b1220", fg="#94a3b8", font=("Segoe UI", 10)).pack(anchor="w", pady=(4, 0))

        controls = tk.Frame(self, bg="#111c2e", padx=16, pady=14)
        controls.pack(fill="x", padx=26)
        tk.Label(controls, text="Symbol", bg="#111c2e", fg="#cbd5e1", font=("Segoe UI", 10)).grid(row=0, column=0, sticky="w")
        symbol_entry = tk.Entry(controls, textvariable=self.symbol_var, width=17, bg="#172235", fg="#f8fafc", insertbackground="white", relief="flat")
        symbol_entry.grid(row=1, column=0, padx=(0, 18), pady=(6, 0), ipady=7)
        tk.Label(controls, text="Timeframe", bg="#111c2e", fg="#cbd5e1", font=("Segoe UI", 10)).grid(row=0, column=1, sticky="w")
        timeframe = ttk.Combobox(controls, textvariable=self.timeframe_var, values=list(TIMEFRAMES), width=10, state="readonly")
        timeframe.grid(row=1, column=1, padx=(0, 18), pady=(6, 0), ipady=4)
        tk.Label(controls, text="Refreshes every 5 seconds · uses closed candles", bg="#111c2e", fg="#94a3b8", font=("Segoe UI", 9)).grid(row=1, column=2, sticky="w")

        self.card = tk.Frame(self, bg="#111c2e", padx=22, pady=20)
        self.card.pack(fill="both", expand=True, padx=26, pady=16)
        self.signal_label = tk.Label(self.card, text="WAIT", bg="#111c2e", fg="#fbbf24", font=("Segoe UI", 30, "bold"))
        self.signal_label.pack(anchor="w")
        self.confidence_label = tk.Label(self.card, text="Indicator agreement: —", bg="#111c2e", fg="#cbd5e1", font=("Segoe UI", 11))
        self.confidence_label.pack(anchor="w", pady=(2, 14))
        self.details_label = tk.Label(self.card, text="Waiting for live data…", justify="left", anchor="nw", bg="#111c2e", fg="#e2e8f0", font=("Consolas", 11), line spacing=9)
        self.details_label.pack(fill="both", expand=True, anchor="nw")

        tk.Label(self, textvariable=self.status_var, bg="#0b1220", fg="#94a3b8", font=("Segoe UI", 9)).pack(anchor="w", padx=28, pady=(0, 6))
        warning = "For information only—not financial advice. Target move % is not account return or probability of profit. No trades are placed."
        tk.Label(self, text=warning, wraplength=700, justify="left", bg="#0b1220", fg="#fca5a5", font=("Segoe UI", 9)).pack(fill="x", padx=26, pady=(0, 16))

    def _mt5_worker(self) -> None:
        initialized = False
        while not self.stop_event.is_set():
            try:
                if not initialized:
                    initialized = bool(mt5.initialize())
                    if not initialized:
                        raise RuntimeError(f"MT5 initialize failed: {mt5.last_error()}. Open and sign in to the MT5 desktop terminal.")
                symbol = self.symbol_var.get().strip() or DEFAULT_SYMBOL
                timeframe_name = self.timeframe_var.get()
                if not mt5.symbol_select(symbol, True):
                    raise RuntimeError(f"Could not select {symbol}: {mt5.last_error()}. Check broker symbol name (some use a suffix).")
                info = mt5.symbol_info(symbol)
                tick = mt5.symbol_info_tick(symbol)
                rates = mt5.copy_rates_from_pos(symbol, TIMEFRAMES[timeframe_name], 1, BARS_TO_LOAD)
                if info is None or tick is None or rates is None or len(rates) < 60:
                    raise RuntimeError(f"Not enough {symbol} data from MT5: {mt5.last_error()}")
                entry = float(tick.ask if timeframe_name in TIMEFRAMES else tick.ask)
                if tick.bid <= 0 or tick.ask <= 0:
                    raise RuntimeError("MT5 returned an invalid bid/ask price.")
                result = make_signal(indicators(rates), entry, float(info.point), int(info.digits))
                result["symbol"] = symbol
                result["timeframe"] = timeframe_name
                result["bid"] = float(tick.bid)
                result["ask"] = float(tick.ask)
                account = mt5.account_info()
                result["account"] = f"Connected · {account.server}" if account else "Connected"
                self.result_queue.put(("ok", result))
            except Exception as exc:  # Keep the dashboard alive and show connection/data errors.
                self.result_queue.put(("error", str(exc)))
                if not initialized:
                    time.sleep(3)
            self.stop_event.wait(POLL_SECONDS)
        if initialized:
            mt5.shutdown()

    def _consume_results(self) -> None:
        try:
            while True:
                kind, payload = self.result_queue.get_nowait()
                if kind == "error":
                    self.status_var.set(f"MT5: {payload}")
                    continue
                self._render(payload)
        except queue.Empty:
            pass
        if not self.stop_event.is_set():
            self.after(200, self._consume_results)

    def _render(self, data: dict) -> None:
        color = {"BUY": "#34d399", "SELL": "#fb7185", "WAIT": "#fbbf24"}[data["signal"]]
        self.signal_label.configure(text=data["signal"], fg=color)
        self.confidence_label.configure(text=f"Indicator agreement: {data['confidence']}%  (not a probability of profit)")
        digits = data["digits"]
        fmt = lambda value: "—" if value is None else f"{value:.{digits}f}"
        target = "—" if data["target_move_pct"] is None else f"{data['target_move_pct']:.3f}% price move to target"
        spread = "—" if data["spread"] is None else f"{data['spread']:.{digits}f}"
        lines = [
            f"{data['symbol']}  |  {data['timeframe']}  |  Updated from candle: {data['bar_time']}",
            "",
            f"Bid / Ask:             {fmt(data['bid'])} / {fmt(data['ask'])}",
            f"Indicative entry:       {fmt(data['entry'])}  (ask; signal-only)",
            f"Stop loss (1 × ATR):    {fmt(data['stop_loss'])}",
            f"Take profit (1.5 × ATR): {fmt(data['take_profit'])}",
            f"Target move:            {target}",
            f"Spread:                 {spread}",
            "",
            f"RSI (14): {data['rsi']:.1f}    EMA20: {fmt(data['ema20'])}    EMA50: {fmt(data['ema50'])}",
            f"ATR (14): {fmt(data['atr'])}",
        ]
        self.details_label.configure(text="\n".join(lines))
        self.status_var.set(f"{data['account']} · Live MT5 quotes · Last refresh {time.strftime('%H:%M:%S')}")

    def _close(self) -> None:
        self.stop_event.set()
        self.destroy()


if __name__ == "__main__":
    SignalDesk().mainloop()
