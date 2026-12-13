"""Instrument definitions, period calculations and compact terminal components."""

from dataclasses import dataclass
from html import escape

import numpy as np
import pandas as pd
import streamlit as st


@dataclass(frozen=True)
class Instrument:
    label: str
    symbol: str
    source: str
    units: str
    kind: str


GROUPS = {
    "Government yields": (
        Instrument("US 3M", "DGS3MO", "FRED / U.S. Treasury", "%", "yield"),
        Instrument("US 2Y", "DGS2", "FRED / U.S. Treasury", "%", "yield"),
        Instrument("US 5Y", "DGS5", "FRED / U.S. Treasury", "%", "yield"),
        Instrument("US 10Y", "DGS10", "FRED / U.S. Treasury", "%", "yield"),
        Instrument("US 30Y", "DGS30", "FRED / U.S. Treasury", "%", "yield"),
    ),
    "Curve spreads": (
        Instrument("US 2s10s", "DGS10 − DGS2", "FRED / U.S. Treasury", "bp", "spread"),
        Instrument("US 5s30s", "DGS30 − DGS5", "FRED / U.S. Treasury", "bp", "spread"),
        Instrument("US 3m10y", "DGS10 − DGS3MO", "FRED / U.S. Treasury", "bp", "spread"),
    ),
    "Treasury futures & bond ETFs": (
        Instrument("US 2Y futures", "ZT=F", "Yahoo Finance", "points", "futures"),
        Instrument("US 5Y futures", "ZF=F", "Yahoo Finance", "points", "futures"),
        Instrument("US 10Y futures", "ZN=F", "Yahoo Finance", "points", "futures"),
        Instrument("Long bond futures", "ZB=F", "Yahoo Finance", "points", "futures"),
        Instrument("Treasury 7–10Y ETF", "IEF", "Yahoo Finance", "USD", "ETF"),
        Instrument("Treasury 20Y+ ETF", "TLT", "Yahoo Finance", "USD", "ETF"),
        Instrument("Investment grade ETF", "LQD", "Yahoo Finance", "USD", "ETF"),
        Instrument("High yield ETF", "HYG", "Yahoo Finance", "USD", "ETF"),
    ),
    "Credit spreads": (
        Instrument("US investment grade OAS", "BAMLC0A0CM", "FRED", "bp", "spread"),
        Instrument("US high yield OAS", "BAMLH0A0HYM2", "FRED", "bp", "spread"),
    ),
    "Equity indices & volatility": (
        Instrument("S&P 500", "^GSPC", "Yahoo Finance", "points", "index"),
        Instrument("Nasdaq 100", "^NDX", "Yahoo Finance", "points", "index"),
        Instrument("Euro Stoxx 50", "^STOXX50E", "Yahoo Finance", "points", "index"),
        Instrument("CAC 40", "^FCHI", "Yahoo Finance", "points", "index"),
        Instrument("VIX", "^VIX", "Yahoo Finance", "points", "index"),
    ),
    "FX & commodities": (
        Instrument("EUR/USD", "EURUSD=X", "Yahoo Finance", "USD per EUR", "FX"),
        Instrument("US Dollar Index", "DX-Y.NYB", "Yahoo Finance", "points", "index"),
        Instrument("Gold futures", "GC=F", "Yahoo Finance", "USD/oz", "futures"),
        Instrument("Brent futures", "BZ=F", "Yahoo Finance", "USD/bbl", "futures"),
        Instrument("Copper futures", "HG=F", "Yahoo Finance", "USD/lb", "futures"),
    ),
}

INSTRUMENTS = {item.symbol: item for group in GROUPS.values() for item in group}
PRICE_SYMBOLS = tuple(item.symbol for item in INSTRUMENTS.values() if item.source == "Yahoo Finance")
YIELD_SYMBOLS = tuple(item.symbol for item in GROUPS["Government yields"])
CREDIT_SYMBOLS = tuple(item.symbol for item in GROUPS["Credit spreads"])
TICKER_SYMBOLS = (*YIELD_SYMBOLS[1:], "DGS10 − DGS2", "DGS30 − DGS5",
                  "^GSPC", "^VIX", "EURUSD=X", "GC=F", "BZ=F")
INTRADAY_SYMBOLS = ("^GSPC", "^NDX", "^VIX")
PERIODS = ("1D", "1W", "1M", "3M", "6M", "YTD", "1Y")
OFFSETS = {
    "1W": pd.DateOffset(weeks=1),
    "1M": pd.DateOffset(months=1),
    "3M": pd.DateOffset(months=3),
    "6M": pd.DateOffset(months=6),
    "1Y": pd.DateOffset(years=1),
}

TERMINAL_STYLE = """
<style>
.desk-subtitle { margin: 0 0 .75rem; color: var(--desk-muted); font-size: .9rem; }
.desk-ticker {
  overflow: hidden; border-block: 1px solid var(--desk-edge);
  background: var(--desk-panel); margin-bottom: .35rem;
}
.desk-ticker-track {
  display: flex; width: max-content; min-width: 200%;
  animation: desk-scroll 55s linear infinite;
}
.desk-ticker:hover .desk-ticker-track, .desk-ticker:focus-within .desk-ticker-track {
  animation-play-state: paused;
}
.desk-ticker-sequence { display: flex; width: max-content; min-width: 50%; flex: 1 0 auto; }
.desk-quote { white-space: nowrap; padding: .55rem 1rem; border-right: 1px solid var(--desk-edge); }
.desk-quote strong, .desk-market-value {
  margin-inline: .35rem; font-variant-numeric: tabular-nums; color: var(--desk-text);
}
@keyframes desk-scroll { to { transform: translateX(-50%); } }
@media (prefers-reduced-motion: reduce) {
  .desk-ticker { overflow-x: auto; }
  .desk-ticker-track { animation: none; min-width: 0; }
  .desk-ticker-sequence[aria-hidden] { display: none; }
}
.desk-market-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 208px), 1fr)); gap: .55rem; }
.desk-market-card {
  display: grid; grid-template-columns: minmax(0, 1fr) 64px; align-items: center;
  min-height: 97px; padding: .6rem .65rem; border: 1px solid var(--desk-edge);
  background: var(--desk-panel); border-radius: 6px; color: var(--desk-text);
}
.desk-market-name { display: block; font-size: .79rem; font-weight: 600; }
.desk-market-value { display: block; font-size: 1.06rem; font-weight: 600; margin-inline: 0; }
.desk-market-meta { display: block; font-size: .68rem; color: var(--desk-muted); }
.desk-market-move { font-size: .78rem; font-variant-numeric: tabular-nums; }
</style>
"""


def market_series(prices, yields, credit):
    """Align the legs of each spread by date and keep rates in percent, spreads in bp."""
    series = {**{name: data for name, data in prices.items()},
              **{name: data for name, data in yields.items()},
              **{name: data * 100 for name, data in credit.items()}}
    for long, short in (("DGS10", "DGS2"), ("DGS30", "DGS5"), ("DGS10", "DGS3MO")):
        series[f"{long} − {short}"] = (yields[long] - yields[short]) * 100
    return {name: data.replace([np.inf, -np.inf], np.nan).dropna().sort_index()
            for name, data in series.items()}


def sp500_completed_closes(series, retrieved):
    """Skip a possible partial Yahoo daily bar before the usual NY cash close."""
    if series.empty:
        return series
    new_york = pd.Timestamp(retrieved).tz_convert("America/New_York")
    session = new_york.tz_localize(None).normalize()
    if new_york.hour < 16:
        return series.loc[series.index < session]
    return series


def period_history(series, period):
    """Use the last valid close at or before the period boundary as the baseline."""
    if series.empty:
        return series, False
    if period == "1D":
        return series.iloc[-2:], len(series) >= 2
    latest = series.index[-1]
    boundary = pd.Timestamp(latest.year - 1, 12, 31) if period == "YTD" else latest - OFFSETS[period]
    baseline = series.loc[:boundary]
    if baseline.empty:
        return series, False
    return series.loc[baseline.index[-1]:], True


def intraday_history(daily, intraday):
    """Compare US regular-session bars to a distinct preceding daily close."""
    if daily.empty or intraday.empty:
        return daily.iloc[-2:], False
    us_hours = intraday.dropna().tz_convert("America/New_York").between_time("09:30", "16:00", inclusive="left")
    if us_hours.empty:
        return daily.iloc[-2:], False
    session = us_hours.index[-1].normalize()
    previous = daily.loc[daily.index < session.tz_localize(None)]
    if previous.empty or session.date() < daily.index[-1].date():
        return daily.iloc[-2:], False
    bars = us_hours.loc[session:]
    baseline = pd.Series([previous.iloc[-1]], index=[session + pd.Timedelta(hours=9, minutes=29)])
    return pd.concat([baseline, bars]), True


def period_change(instrument, history, complete):
    if not complete or len(history) < 2:
        return None
    first, last = history.iloc[0], history.iloc[-1]
    if instrument.kind == "yield":
        return (last - first) * 100
    if instrument.kind == "spread":
        return last - first
    return (last / first - 1) * 100 if first != 0 else None


def quote_value(instrument, value):
    if instrument.units == "%":
        return f"{value:.2f}%"
    if instrument.units == "bp":
        return f"{value:,.1f} bp"
    if instrument.kind == "FX":
        return f"{value:,.4f}"
    return f"{value:,.2f}"


def quote_move(instrument, change):
    if change is None:
        return "—", "#CBD5E1"
    if abs(change) < (0.05 if instrument.kind in {"yield", "spread"} else 0.005):
        change = 0.0
    direction = "▲ " if change > 0 else "▼ " if change < 0 else "– "
    if instrument.kind in {"yield", "spread"}:
        return f"{direction}{change:+.1f} bp", "#7DD3FC"
    color = "#34D399" if change > 0 else "#F87171" if change < 0 else "#CBD5E1"
    return f"{direction}{change:+.2f}%", color


def sparkline(history, color):
    if len(history) < 2:
        return ""
    sample = history.iloc[np.linspace(0, len(history) - 1, min(len(history), 60), dtype=int)]
    moves = sample.to_numpy(dtype=float)
    span = np.ptp(moves)
    x = np.linspace(2, 70, len(sample))
    y = 31 - (moves - moves.min()) / span * 28 if span else np.full(len(sample), 17.0)
    points = " ".join(f"{a:.1f},{b:.1f}" for a, b in zip(x, y))
    return (f'<svg viewBox="0 0 72 34" width="64" aria-hidden="true">'
            f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="1.7" '
            'stroke-linecap="round" stroke-linejoin="round"/></svg>')


def render_ticker(data):
    quotes = []
    for symbol in TICKER_SYMBOLS:
        history = data[symbol].iloc[-2:]
        if history.empty:
            continue
        item = INSTRUMENTS[symbol]
        move, color = quote_move(item, period_change(item, history, True))
        value = quote_value(item, history.iloc[-1])
        tooltip = escape(f"{item.symbol} · {item.source} · {history.index[-1]:%d %b %Y}", quote=True)
        quotes.append(f'<span class="desk-quote" title="{tooltip}">{item.label}'
                      f'<strong>{value}</strong><span style="color:{color}">{move}</span></span>')
    if quotes:
        sequence = "".join(quotes)
        st.html(f'<div class="desk-ticker" tabindex="0" aria-label="Daily market ticker">'
                f'<div class="desk-ticker-track"><div class="desk-ticker-sequence">{sequence}</div>'
                f'<div class="desk-ticker-sequence" aria-hidden="true">{sequence}</div></div></div>')
    st.caption("Public data may be delayed. Ticker changes compare the last two daily observations.")


def render_briefing(data, period):
    statements = []
    for symbol in ("DGS10", "DGS10 − DGS2", "BAMLH0A0HYM2", "BZ=F"):
        item = INSTRUMENTS[symbol]
        history, complete = period_history(data[symbol], period)
        change = period_change(item, history, complete)
        if change is not None:
            move, _ = quote_move(item, change)
            statements.append(f"**{item.label}** {move} ({history.index[0]:%d %b}–{history.index[-1]:%d %b})")
    if statements:
        st.subheader(f"Morning briefing · {period}")
        st.markdown(" · ".join(statements))
        st.caption("Observed daily changes based on available closes, independent of intraday cards.")


def render_cards(data, period, intraday):
    displayed = {}
    for category, instruments in GROUPS.items():
        st.subheader(category)
        cards = []
        for item in instruments:
            series = data[item.symbol]
            if series.empty:
                continue
            history, complete = period_history(series, period)
            basis = ""
            if period == "1D":
                basis = "Daily bar fallback" if item.source == "Yahoo Finance" else "Daily observation"
            if period == "1D" and item.symbol in intraday:
                bars, available = intraday_history(series, intraday[item.symbol])
                if available:
                    history, complete, basis = bars, True, "30-min bars"
            displayed[item.symbol] = history
            change, color = quote_move(item, period_change(item, history, complete))
            value = quote_value(item, history.iloc[-1])
            date_format = "%d %b %Y %H:%M ET" if basis == "30-min bars" else "%d %b %Y"
            observed = history.index[-1].strftime(date_format)
            note = f" · {basis}" if basis else ""
            start = f" · Baseline {history.index[0]:%d %b %Y}" if complete else " · Insufficient period history"
            tooltip = escape(f"{item.symbol} · {item.source} · {item.kind} · {item.units}{start}", quote=True)
            cards.append(
                f'<div class="desk-market-card" title="{tooltip}"><div>'
                f'<span class="desk-market-name">{item.label}</span>'
                f'<strong class="desk-market-value">{value}</strong>'
                f'<span class="desk-market-move" style="color:{color}">{change}</span>'
                f'<span class="desk-market-meta">{observed}{note}</span>'
                f'</div>{sparkline(history, color)}</div>'
            )
        if cards:
            st.html(f'<div class="desk-market-grid">{"".join(cards)}</div>')
        else:
            st.caption("No valid observations returned for this group.")
    return displayed
