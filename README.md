# XAUUSD Signal Desk

An English-language desktop dashboard that reads live quotes and completed candles from a locally running MetaTrader 5 terminal and displays a simple XAUUSD BUY / SELL / WAIT signal.

## What it does

- Connects to the MetaTrader 5 terminal already installed on your Windows computer and signed in to your broker account.
- Reads live bid/ask prices and closed candles for M5, M15, M30, H1, or H4. Change the symbol if your broker uses a suffix such as `XAUUSD.a`.
- Uses EMA 20/50, RSI 14, MACD histogram, and ATR 14 as transparent rule-based indicators.
- Shows indicative entry, ATR-based stop-loss/take-profit, spread, and the target's percentage price move.
- Places **no orders** and never asks for or stores your broker password.

## Setup (Windows)

1. Install Python 3.10+ and MetaTrader 5 for Windows.
2. Open MT5, sign in to your broker account (demo is recommended for initial testing), and make sure XAUUSD is visible in Market Watch.
3. In a terminal in this project folder, run:

   ```powershell
   py -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   python app.py
   ```

If PowerShell prevents environment activation, run `.venv\Scripts\python.exe -m pip install -r requirements.txt` and then `.venv\Scripts\python.exe app.py`.

## How to interpret the percentages

- **Indicator agreement** is the share of three indicator checks aligned with the stronger BUY or SELL direction. It is not a backtested win rate, a probability of profit, or a promise of return.
- **Target move** is the absolute distance from the indicative entry to the ATR-based take-profit, divided by entry price. It is a price-movement percentage, not a percentage return on account balance or margin. Costs, spread, slippage, leverage, and execution can change outcomes.
- A `WAIT` means the current checks do not agree sufficiently. The app does not predict guaranteed entries and cannot guarantee breakeven or zero loss.

This is educational software, not financial advice. Verify signals independently; live trading involves substantial risk. The dashboard is read-only and does not execute trades.
