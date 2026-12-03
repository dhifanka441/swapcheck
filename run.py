#!/usr/bin/env python3
"""SwapCheck entry point.

    python3 run.py <SOLANA_MINT> [--out DIR]
    python3 run.py --serve PORT

Writes check.json and card.html into the output dir (default out/),
or serves the card page + Solana Actions (Blink) endpoints.
See README.md for setup and how the data is used.
"""
from swapcheck.cli import main

if __name__ == "__main__":
    main()
