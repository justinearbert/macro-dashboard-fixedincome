"""Run one Yahoo Finance batch in a process with a caller-enforced deadline."""

from contextlib import redirect_stdout
import inspect
import json
import sys

import pandas as pd
import yfinance as yf


def download_closes(symbols, period, start, adjusted, adjusted_symbols, interval="1d"):
    dates = {"start": start} if start else {"period": period}
    kwargs = {
        "interval": interval,
        "auto_adjust": adjusted,
        "progress": False,
        "threads": True,
        "timeout": 15,
    }
    if "multi_level_index" in inspect.signature(yf.download).parameters:
        kwargs["multi_level_index"] = True

    with redirect_stdout(sys.stderr):
        raw = yf.download(list(symbols), **dates, **kwargs)

    if raw is None or raw.empty:
        return pd.DataFrame(columns=symbols, dtype=float)

    result = pd.DataFrame(index=raw.index, columns=symbols, dtype=float)
    is_multi = isinstance(raw.columns, pd.MultiIndex)
    for symbol in symbols:
        field = "Adj Close" if symbol in adjusted_symbols else "Close"
        if is_multi and (field, symbol) in raw.columns:
            result[symbol] = pd.to_numeric(raw[(field, symbol)], errors="coerce")
        elif not is_multi and len(symbols) == 1 and field in raw.columns:
            result[symbol] = pd.to_numeric(raw[field], errors="coerce")
    return result.sort_index()


if __name__ == "__main__":
    closes = download_closes(**json.loads(sys.argv[1]))
    closes.to_csv(sys.stdout, index_label="Date")
