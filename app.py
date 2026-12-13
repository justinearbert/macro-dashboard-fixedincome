"""Fixed income and global macro desk monitor."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date, datetime, timezone
import inspect
from io import BytesIO
import json
import logging
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import market_terminal as terminal
from structured_products import CallableNote, cms_coupon, price_note

FONT = '"Helvetica Neue", Arial, sans-serif'
BLUE, CYAN, TURQUOISE = "#819FE2", "#81BBDB", "#75BAAD"
GREEN, RED = "#74C3A4", "#E68C97"
COLORS = (CYAN, BLUE, TURQUOISE, "#AF9BCC")
SURFACE, TEXT, GRID = "#151F30", "#F8FAFC", "#334155"
WINDOWS = {"1Y": 252, "3Y": 756, "10Y": 2520}
HORIZONS = {"1D": 1, "1M": 21, "3M": 63, "1Y": 252}
YIELDS = {"DGS2": "2Y", "DGS5": "5Y", "DGS10": "10Y", "DGS30": "30Y"}
ETFS = {
    "IEF": "Treasury 7–10Y",
    "TLT": "Treasury 20Y+",
    "LQD": "Investment grade",
    "HYG": "High yield",
}
FUTURES = {"ES=F": "Equity · ES", "ZN=F": "Treasury · ZN"}
WORLD_EQUITIES = {
    "^GSPC": ("USA", "S&P 500"),
    "^GSPTSE": ("CAN", "S&P/TSX Composite"),
    "^BVSP": ("BRA", "Ibovespa"),
    "^MXX": ("MEX", "IPC"),
    "^FTSE": ("GBR", "FTSE 100"),
    "^FCHI": ("FRA", "CAC 40"),
    "^GDAXI": ("DEU", "DAX"),
    "^N225": ("JPN", "Nikkei 225"),
    "000001.SS": ("CHN", "Shanghai Composite"),
    "^NSEI": ("IND", "Nifty 50"),
    "^AXJO": ("AUS", "S&P/ASX 200"),
    "^KS11": ("KOR", "KOSPI"),
    "^TWII": ("TWN", "TAIEX"),
    "^J203.JO": ("ZAF", "FTSE/JSE All Share"),
}
COMMODITIES = {"BZ=F": "Brent", "CL=F": "WTI", "GC=F": "Gold"}
FX = {
    "EUR": "EURUSD=X",
    "GBP": "GBPUSD=X",
    "JPY": "USDJPY=X",
    "CHF": "USDCHF=X",
    "CAD": "USDCAD=X",
    "AUD": "AUDUSD=X",
    "NZD": "NZDUSD=X",
}
INVERT = {"EUR", "GBP", "AUD", "NZD"}
FLAGS = dict(zip(("USD", *FX), (
    "🇺🇸 USD", "🇪🇺 EUR", "🇬🇧 GBP", "🇯🇵 JPY",
    "🇨🇭 CHF", "🇨🇦 CAD", "🇦🇺 AUD", "🇳🇿 NZD",
)))
TIMEOUT = 6
LOGGER = logging.getLogger(__name__)

STYLE = """
<style>
:root {
  color-scheme: dark;
  --desk-bg: #0b1120;
  --desk-panel: #151f30;
  --desk-input: #202936;
  --desk-edge: #334155;
  --desk-text: #f8fafc;
  --desk-muted: #cbd5e1;
  --desk-accent: #38bdf8;
  --desk-font: "Helvetica Neue", Arial, sans-serif;
}
[data-testid="stApp"], [data-testid="stApp"] :is(h1, h2, h3, input, button),
[data-baseweb="select"], [data-baseweb="popover"] {
  font-family: var(--desk-font);
}
body, [data-testid="stAppViewContainer"], [data-testid="stMain"] {
  background: var(--desk-bg) !important;
  color: var(--desk-text) !important;
}
[data-testid="stHeader"] {
  background: rgba(11, 17, 32, .96) !important;
  color: var(--desk-text) !important;
}
[data-testid="stSidebar"] {
  background: #0f172a !important;
  border-right: 1px solid #303a48;
  color: var(--desk-text) !important;
}
[data-testid="stMainBlockContainer"] {
  max-width: 1440px;
  padding-top: 2.4rem;
  padding-bottom: 2rem;
}
[data-testid="stApp"] h1,
[data-testid="stApp"] h2,
[data-testid="stApp"] h3 {
  color: var(--desk-text) !important;
  letter-spacing: -.018em;
}
[data-testid="stApp"] h1 {
  font-size: clamp(1.25rem, 2.3vw, 1.95rem);
  font-weight: 600;
  margin-bottom: .35rem;
}
[data-testid="stApp"] h2, [data-testid="stApp"] h3 {
  font-size: 1.18rem;
  font-weight: 600;
}
[data-testid="stApp"] p,
[data-testid="stWidgetLabel"],
[data-testid="stRadio"] label,
[data-testid="stSlider"] [role="slider"] {
  color: var(--desk-text) !important;
}
[data-testid="stCaptionContainer"],
[data-testid="stCaptionContainer"] p {
  color: var(--desk-muted) !important;
  opacity: 1 !important;
}
[data-testid="stSidebar"] [data-testid="stRadio"] label {
  border-radius: 7px;
  padding: .36rem .45rem;
}
[data-testid="stRadio"] label:hover {
  background: var(--desk-input);
}
[data-testid="stRadio"] label:has(input:checked) {
  background: #243444;
  box-shadow: inset 0 0 0 1px #3a5268;
  border-radius: 6px;
}
[data-testid="stRadio"] [data-baseweb="radio"] > div:first-child {
  background-color: #6984a6;
}
[data-testid="stRadio"] [data-baseweb="radio"]:has(input:checked)
  > div:first-child {
  background-color: var(--desk-accent);
}
[data-testid="stApp"] button {
  color: var(--desk-text) !important;
}
[data-testid="stButton"] button {
  background: var(--desk-input) !important;
  border: 1px solid var(--desk-edge) !important;
}
[data-testid="stButton"] button:hover {
  border-color: var(--desk-accent) !important;
  background: #243444 !important;
}
[data-testid="stApp"] button:focus-visible,
[data-testid="stApp"] input:focus-visible,
[role="option"]:focus-visible {
  outline: 2px solid var(--desk-accent) !important;
  outline-offset: 2px;
}
[data-testid="stApp"] [data-baseweb="select"] > div,
[data-testid="stApp"] [data-baseweb="input"],
[data-testid="stApp"] [data-baseweb="base-input"],
[data-testid="stApp"] [data-baseweb="input"] input,
[data-testid="stNumberInput"] button {
  background: var(--desk-input) !important;
  border-color: var(--desk-edge) !important;
  color: var(--desk-text) !important;
}
[data-testid="stApp"] input {
  caret-color: var(--desk-accent);
}
[data-baseweb="popover"] [role="listbox"],
[data-baseweb="popover"] [role="menu"],
[data-baseweb="popover"] [role="menuitem"],
[data-baseweb="popover"] [role="option"] {
  background: var(--desk-input) !important;
  color: var(--desk-text) !important;
}
[data-baseweb="popover"] [role="option"]:hover,
[data-baseweb="popover"] [role="menuitem"]:hover,
[data-baseweb="popover"] [aria-selected="true"] {
  background: #30455a !important;
}
[data-testid="stApp"] [data-testid="stSliderTickBarMin"],
[data-testid="stApp"] [data-testid="stSliderTickBarMax"],
[data-testid="stApp"] [data-testid="stThumbValue"] {
  color: var(--desk-muted) !important;
}
[data-testid="stAlertContainer"] {
  background: #243444 !important;
  color: var(--desk-text) !important;
}
[data-testid="stAlertContainer"] svg {
  color: #7dd3fc !important;
}
[data-testid="stApp"] hr {
  border-color: #303a48 !important;
}
[data-testid="stMetric"] {
  min-width: 0;
  min-height: 100px;
  padding: 13px 15px;
  background: var(--desk-panel);
  border: 1px solid #303a48;
  border-radius: 6px;
}
[data-testid="stMetricLabel"],
[data-testid="stMetricLabel"] p {
  color: var(--desk-muted) !important;
  white-space: normal;
  font-size: .79rem;
}
[data-testid="stMetricValue"],
[data-testid="stMetricValue"] > div {
  color: #f8fafc !important;
  font-size: clamp(1.05rem, 2.1vw, 1.8rem);
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  white-space: normal;
  overflow-wrap: anywhere;
}
[data-testid="stMetricDelta"] svg {
  flex-shrink: 0;
}
[data-testid="stPlotlyChart"] {
  background: var(--desk-panel);
  border: 1px solid #303a48;
  border-radius: 6px;
  overflow: hidden;
}
.desk-regime-map {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: .55rem;
}
.desk-regime {
  padding: .8rem;
  border: 1px solid var(--desk-edge);
  border-radius: 6px;
  background: var(--desk-panel);
  color: var(--desk-text);
}
.desk-regime[data-selected="true"] {
  border-color: var(--desk-accent);
  background: #193449;
}
.desk-regime small { display: block; color: var(--desk-muted); }
.desk-brand {
  color: var(--desk-text);
  font-weight: 600;
  font-size: 1.16rem;
}
</style>
"""


def download_yahoo(symbols, period="2y", start=None, adjusted=False,
                   adjusted_symbols=(), interval="1d"):
    request = json.dumps({
        "symbols": symbols, "period": period, "start": start, "adjusted": adjusted,
        "adjusted_symbols": adjusted_symbols, "interval": interval,
    })
    worker = Path(__file__).with_name("yahoo_feed.py")
    try:
        # yfinance may retry cookie and chart requests. Bound the total batch wait.
        result = subprocess.run(
            [sys.executable, str(worker), request],
            capture_output=True, timeout=25 if interval == "1d" else 10, check=True,
        )
        data = pd.read_csv(BytesIO(result.stdout), index_col="Date")
        data.index = pd.to_datetime(data.index, utc=interval != "1d")
        return data.reindex(columns=symbols)
    except subprocess.TimeoutExpired:
        LOGGER.warning("Yahoo Finance %s batch timed out: %s", interval, symbols)
    except (OSError, ValueError, subprocess.CalledProcessError):
        LOGGER.exception("Yahoo Finance batch failed for %s", symbols)
    return pd.DataFrame(columns=symbols, dtype=float)


yahoo = st.cache_data(ttl=900, max_entries=32, show_spinner=False)(download_yahoo)


def download_fred(symbols, start):
    query = urlencode({"id": ",".join(symbols), "cosd": start.date().isoformat()})
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?{query}"
    req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urlopen(req, timeout=max(TIMEOUT, 10)) as response:
            data = pd.read_csv(BytesIO(response.read()))
        if data.empty:
            return pd.DataFrame(columns=symbols, dtype=float)
        dates = pd.to_datetime(data.pop(data.columns[0]), errors="raise")
        data.index = dates
        data = data.reindex(columns=symbols).apply(pd.to_numeric, errors="coerce")
        return data.loc[data.index >= start].sort_index()
    except (OSError, ValueError, KeyError, IndexError):
        LOGGER.exception("FRED series request failed: %s", symbols)
        return pd.DataFrame(columns=symbols, dtype=float)


@st.cache_data(ttl=900, max_entries=1, show_spinner=False)
def market_snapshot():
    start = date.today() - pd.DateOffset(years=2)
    with ThreadPoolExecutor(max_workers=3) as pool:
        prices = pool.submit(download_yahoo, terminal.PRICE_SYMBOLS)
        yields = pool.submit(download_fred, terminal.YIELD_SYMBOLS, start)
        credit = pool.submit(download_fred, terminal.CREDIT_SYMBOLS, start)
        data = terminal.market_series(prices.result(), yields.result(), credit.result())
    return data, datetime.now(timezone.utc)


def load_yahoo(symbols, **kwargs):
    with st.spinner("Fetching Yahoo Finance daily data…"):
        data = yahoo(tuple(symbols), **kwargs)
    missing = list(data.columns[data.isna().all()])
    if missing:
        st.warning(
            f"Yahoo Finance unavailable for {', '.join(missing)}. "
            "Use Refresh data to retry."
        )
    return data


def load_yields():
    snapshot, _ = market_snapshot()
    data = pd.DataFrame({tenor: snapshot[symbol] for symbol, tenor in YIELDS.items()})
    if not data.empty:
        data = data.loc[date.today() - pd.DateOffset(years=1):].sort_index()
    if data.dropna(how="all").empty:
        st.warning("FRED Treasury yields are unavailable. Use Refresh data to retry.")
    return data


def last(series):
    series = series.dropna()
    return series.iloc[-1] if len(series) else np.nan


def trailing(series, sessions):
    series = series.dropna()
    if len(series) <= sessions or series.iloc[-sessions - 1] == 0:
        return np.nan
    return series.iloc[-1] / series.iloc[-sessions - 1] - 1


def daily_bp(series):
    series = series.dropna()
    return (series.iloc[-1] - series.iloc[-2]) * 100 if len(series) > 1 else np.nan


def date_label(timestamp):
    return timestamp.strftime("%d %b %Y") if pd.notna(timestamp) else "Unavailable"


def date_range(data):
    dates = [s.last_valid_index() for _, s in data.items() if s.notna().any()]
    if not dates:
        return "Unavailable"
    if min(dates) == max(dates):
        return date_label(max(dates))
    return f"{date_label(min(dates))} to {date_label(max(dates))}"


def fmt(value, spec, prefix="", suffix=""):
    return f"{prefix}{value:{spec}}{suffix}" if pd.notna(value) else "—"


def metrics(items):
    for col, item in zip(st.columns(len(items)), items):
        label, value, *delta = item
        col.metric(label, value, delta[0] if delta else None)


def selector(label, options, key):
    # Radios mount only the selected view and preserve keyboard navigation.
    return st.radio(label, options, horizontal=True, key=key)


def render(fig, title, ylabel=None, height=322, xlabel=None, hovermode="x unified"):
    fig.update_layout(
        title=dict(text=title, font=dict(size=16), x=0.035, y=0.965),
        template="plotly_dark",
        paper_bgcolor=SURFACE,
        plot_bgcolor=SURFACE,
        font=dict(color=TEXT, size=12, family=FONT),
        height=height,
        margin=dict(l=58, r=23, t=77, b=62),
        legend=dict(
            orientation="h", y=1.02, x=0, xanchor="left",
            yanchor="bottom", font=dict(size=11),
        ),
        hovermode=hovermode,
        hoverlabel=dict(bgcolor="#142238", font_color=TEXT),
    )
    fig.update_xaxes(
        title_text=xlabel, gridcolor=GRID, zerolinecolor=GRID,
        tickfont=dict(color="#C6D4E7"), automargin=True,
    )
    fig.update_yaxes(
        title_text=ylabel, gridcolor=GRID, zerolinecolor="#536985",
        tickfont=dict(color="#C6D4E7"), automargin=True,
    )
    chart_size = (
        {"width": "stretch"}
        if "width" in inspect.signature(st.plotly_chart).parameters
        else {"use_container_width": True}
    )
    st.plotly_chart(
        fig, **chart_size, theme=None,
        config={"displaylogo": False, "scrollZoom": False},
    )


def line(data, title, ylabel=None, height=322, y_range=None, event_years=()):
    data = data.dropna(how="all", axis=1)
    if data.empty:
        st.info("Insufficient observations for this chart.")
        return
    fig = go.Figure()
    for i, (name, series) in enumerate(data.items()):
        fig.add_scatter(
            x=data.index, y=series.to_numpy(dtype=float), name=name, mode="lines",
            line=dict(color=COLORS[i % len(COLORS)], width=1.8),
            hovertemplate="%{y:,.3f}<extra></extra>",
        )
    if y_range:
        fig.update_yaxes(range=y_range)
    for year in event_years:
        start, end = pd.Timestamp(year, 1, 1), pd.Timestamp(year + 1, 1, 1)
        if start <= data.index[-1] and end > data.index[0]:
            fig.add_vrect(
                x0=max(start, data.index[0]), x1=min(end, data.index[-1]),
                fillcolor=BLUE, opacity=0.15, line_width=0, layer="below",
                annotation_text=str(year), annotation_position="top left",
            )
    fig.update_layout(showlegend=len(data.columns) > 1)
    render(fig, title, ylabel, height)


def bars(values, title, ylabel=None):
    values = values.dropna()
    if values.empty:
        st.info("Insufficient observations for this chart.")
        return
    fig = go.Figure(go.Bar(
        x=values.index, y=values.values,
        marker_color=[GREEN if v >= 0 else RED for v in values],
        text=[f"{v:+.2f}" for v in values],
        textposition="outside", cliponaxis=False,
        hovertemplate="%{x}: %{y:+.2f}<extra></extra>",
    ))
    render(fig, title, ylabel)


def normalized(data):
    # Rebase together so all displayed series start from the same observation.
    shared = data.dropna(how="all", axis=1).dropna()
    return shared.div(shared.iloc[0]) * 100 if not shared.empty else shared


def overview():
    snapshot, retrieved = market_snapshot()
    index = terminal.sp500_completed_closes(snapshot["^GSPC"], retrieved)
    if index.empty:
        st.warning("Yahoo Finance unavailable for ^GSPC. Use Refresh market data to retry.")
    etfs = load_yahoo(tuple(ETFS), adjusted_symbols=tuple(ETFS))
    metrics([
        ("S&P 500", fmt(last(index), ",.2f"), fmt(trailing(index, 1), "+.2%")),
        *((f"S&P 500 · {label}", fmt(trailing(index, days), "+.2%"))
          for label, days in list(HORIZONS.items())[1:]),
    ])
    st.caption(
        f"S&P 500 close · {date_label(index.last_valid_index())}. "
        "Trailing simple returns use 21, 63 and 252 sessions."
    )
    st.subheader("US Treasury yields")
    yields = load_yields()
    metrics([
        (f"{tenor} Treasury", fmt(last(yields[tenor]), ".2f", suffix="%"),
         fmt(daily_bp(yields[tenor]), "+.1f", suffix=" bp"))
        for tenor in YIELDS.values()
    ])
    st.caption(f"FRED constant-maturity yields · {date_range(yields)}. The cards show the latest yield and its change from the preceding observation.")
    a, b = st.columns(2)
    with a:
        line(index.to_frame("S&P 500"), "S&P 500 daily close", "Index points")
        st.caption("The line follows completed daily S&P 500 index closes.")
    with b:
        line(yields, "Treasury yield history", "Yield (%)")
        st.caption("The lines compare daily Treasury yields by maturity over the past year.")

    st.subheader("Government bonds and corporate credit")
    metrics([
        (symbol, fmt(last(etfs[symbol]), ",.2f", "$"),
         fmt(trailing(etfs[symbol], 1), "+.2%"))
        for symbol in ETFS
    ])
    horizon = selector("ETF performance horizon", list(HORIZONS), "market_horizon")
    a, b = st.columns(2)
    with a:
        line(normalized(etfs), "Bond ETF adjusted performance", "Rebased to 100")
        st.caption("Each ETF is rebased to 100 on the first shared observation.")
    with b:
        bars(etfs.apply(trailing, sessions=HORIZONS[horizon]) * 100,
             f"Bond ETF performance · {horizon}", "Return (%)")
    st.caption(
        f"Yahoo Finance adjusted-price proxies · {date_range(etfs)}. "
        f"Cards show the last adjusted close and one-session return. Bars compare "
        f"returns over {HORIZONS[horizon]} sessions. "
        "IEF and TLT hold Treasuries. LQD is investment grade and HYG is high yield."
    )


def curve_snapshots(data):
    complete = data.dropna()
    if complete.empty:
        return {}
    latest = complete.index[-1]
    snapshots = {"Latest": complete.iloc[-1]}
    for months, label in ((1, "1 month prior"), (3, "3 months prior")):
        eligible = complete.loc[:latest - pd.DateOffset(months=months)]
        if not eligible.empty:
            snapshots[label] = eligible.iloc[-1]
    return snapshots


def curve():
    data = load_yields()
    snapshots = curve_snapshots(data)
    if not snapshots:
        st.info("A curve comparison requires a common observation across all tenors.")
        return
    current = snapshots["Latest"]
    prior = data.dropna().iloc[:-1]
    spreads = {"2s10s": ("2Y", "10Y"), "5s30s": ("5Y", "30Y")}
    metrics([
        (name, fmt((current[long] - current[short]) * 100, "+.1f", suffix=" bp"),
         fmt(
             (current[long] - current[short] -
              (prior[long].iloc[-1] - prior[short].iloc[-1])) * 100
             if not prior.empty else np.nan,
             "+.1f", suffix=" bp",
         ))
        for name, (short, long) in spreads.items()
    ])
    st.caption(
        f"Common curve date · {date_label(current.name)}. "
        f"Previous common observation · "
        f"{date_label(prior.index[-1]) if len(prior) else 'Unavailable'}."
    )
    a, b = st.columns(2)
    with a:
        fig = go.Figure()
        for i, (label, row) in enumerate(snapshots.items()):
            fig.add_scatter(
                x=[2, 5, 10, 30], y=row.values,
                name=f"{label} · {date_label(row.name)}",
                mode="lines+markers", line=dict(color=COLORS[i % len(COLORS)], width=2),
                hovertemplate="%{y:.2f}%<extra></extra>",
            )
        fig.update_xaxes(tickvals=[2, 5, 10, 30], ticktext=list(YIELDS.values()))
        render(fig, "US Treasury curve", "Yield (%)", 365, "Maturity")
    with b:
        baselines = dict(snapshots)
        baselines.pop("Latest")
        if len(prior):
            baselines = {"Previous observation": prior.iloc[-1], **baselines}
        if baselines:
            label = st.selectbox("Compare with", list(baselines))
            baseline = baselines[label]
            bars((current - baseline) * 100,
                 f"Yield changes since {date_label(baseline.name)}", "Change (bp)")
        else:
            st.info("A second complete curve is needed to calculate changes.")
    slope = pd.DataFrame({
        name: (data[long] - data[short]) * 100
        for name, (short, long) in spreads.items()
    })
    line(slope, "Treasury curve spreads", "Spread (bp)")
    st.caption(
        "Source FRED DGS2, DGS5, DGS10 and DGS30. The month comparisons use "
        "the last complete curve on or before each calendar-month offset. Each spread "
        "subtracts the shorter yield from the longer yield. The curve shows yields by "
        "maturity and the bars subtract the selected baseline from the latest curve."
    )


def bond_price(cash_flows, times, ytm):
    return np.sum(cash_flows / (1 + ytm) ** times)


def bond_measures(face, coupon, years, ytm):
    times = np.arange(1, years + 1)
    cash_flows = np.full(years, face * coupon, dtype=float)
    cash_flows[-1] += face
    pv = cash_flows / (1 + ytm) ** times
    price = pv.sum()
    # Modified duration and convexity are scaled first and second derivatives.
    duration = np.sum(times * pv) / (price * (1 + ytm))
    convexity = np.sum(times * (times + 1) * pv) / (price * (1 + ytm) ** 2)
    return times, cash_flows, price, duration, convexity


def bond(face, coupon, ytm):
    years = st.number_input("Maturity (years)", 1, 50, 10)
    shock = st.slider("Parallel yield shock (bp)", -300, 300, 100, 25)
    times, cf, price, duration, convexity = bond_measures(face, coupon, years, ytm)
    metrics([
        ("Bond price", f"${price:,.2f}"),
        ("Modified duration", f"{duration:.2f} yr"),
        ("DV01", f"${price * duration / 10_000:,.4f}"),
        ("Convexity", f"{convexity:.2f} yr²"),
    ])

    st.subheader("Position stress test")
    a, b = st.columns(2)
    side = a.selectbox("Position side", ["Long", "Short"])
    notional = b.number_input(
        "Position face amount (USD)", min_value=100.0,
        value=1_000_000.0, step=100_000.0,
    )
    position_scale = (1 if side == "Long" else -1) * notional / face
    position_dv01 = position_scale * price * duration / 10_000

    def exact(bp):
        return position_scale * (bond_price(cf, times, ytm + bp / 10_000) - price)

    def approximate(bp):
        dy = bp / 10_000
        return position_scale * price * (-duration * dy + 0.5 * convexity * dy**2)

    metrics([
        ("Position DV01", f"{position_dv01:+,.2f} USD/bp"),
        ("DV01-only P&L", f"{-position_dv01 * shock:+z,.2f} USD"),
        ("Full repricing P&L", f"{exact(shock):+z,.2f} USD"),
    ])
    st.caption(
        f"YTM scenario: {ytm:.2%} → {ytm + shock / 10_000:.2%} ({shock:+d} bp). "
        f"Duration + convexity P&L: {approximate(shock):+z,.2f} USD. "
        f"Difference versus full repricing: {approximate(shock) - exact(shock):+z,.2f} USD. "
        "Position DV01 measures the estimated gain for a 1 bp fall in yield."
    )
    companion = selector(
        "Additional chart", ["Cash flows", "Price–yield curve"], "bond_chart",
    )
    shocks = np.arange(-300, 301, 25)
    a, b = st.columns(2)
    with a:
        pnl = [exact(bp) for bp in shocks]
        fig = go.Figure(go.Bar(
            x=shocks, y=pnl, name="Exact",
            marker_color=[GREEN if value >= 0 else RED for value in pnl],
        ))
        fig.add_scatter(
            x=shocks, y=approximate(shocks), name="Duration + convexity",
            line=dict(color=BLUE, width=2), mode="lines",
        )
        fig.add_vline(x=shock, line_dash="dot", line_color=TEXT)
        render(fig, "Position P&L by yield shock", "P&L (USD)", xlabel="Yield shock (bp)")
        st.caption("Bars reprice all cash flows after each yield shock, and the line estimates the same P&L using duration and convexity.")
    with b:
        if companion == "Cash flows":
            fig = go.Figure(go.Bar(x=times, y=cf, marker_color=CYAN))
            render(fig, "Annual cash flows", "Cash flow (USD)", xlabel="Year")
            st.caption("The bars show annual coupons and the principal repaid at maturity.")
        else:
            yields_pct = ytm * 100 + shocks / 100
            fig = go.Figure(go.Scatter(
                x=yields_pct, y=[bond_price(cf, times, yield_pct / 100) for yield_pct in yields_pct],
                mode="lines",
                line=dict(color=CYAN, width=2),
            ))
            fig.add_vline(x=ytm * 100, line_dash="dot", line_color=TEXT)
            render(fig, "Bond price by yield", "Price (USD)", xlabel="Yield (%)")
            st.caption("Each point discounts the same cash flows at the yield on the horizontal axis.")
    st.caption(
        "Fixed annual coupons and annual compounding. The model assumes settlement "
        "on a coupon date, par redemption, a flat YTM and no default. "
        "The scenario holds settlement fixed and changes only the bond's yield. "
        "DV01 is the positive first-order price sensitivity to one basis point."
    )


def bond_pricer(face, coupon, ytm):
    a, b, c = st.columns(3)
    frequencies = {"Annual": 1, "Semiannual": 2, "Quarterly": 4}
    frequency = frequencies[a.selectbox("Coupon frequency", list(frequencies), index=1)]
    payments = b.number_input("Remaining coupon dates", 1, 50 * frequency,
                              10 * frequency, key=f"pricer_payments_{frequency}")
    elapsed = c.number_input("Coupon period elapsed (%)", 0.0, 99.99, 50.0, 1.0,
                             help="Enter 0 immediately after a coupon payment.") / 100

    periods = np.arange(1, payments + 1) - elapsed
    payment = face * coupon / frequency
    cash_flows = np.full(payments, payment, dtype=float)
    cash_flows[-1] += face
    present_values = cash_flows / (1 + ytm / frequency) ** periods
    dirty = present_values.sum()
    accrued = payment * elapsed
    clean = dirty - accrued

    metrics([
        ("Clean price per $100", f"{clean / face * 100:,.4f}"),
        ("Dirty price per $100", f"{dirty / face * 100:,.4f}"),
        ("Accrued interest", f"${accrued:,.2f}"),
        ("Settlement amount", f"${dirty:,.2f}"),
    ])
    st.caption(
        "Regular fixed-rate coupons and par redemption. The annual yield compounds at "
        "the coupon frequency. Enter the elapsed fraction using the bond’s day-count convention."
    )
    st.caption(
        "Dirty price is the present value of remaining cash flows per $100 face, "
        "clean price deducts accrued coupon interest, and settlement amount applies "
        "the dirty price to the full face value."
    )
    st.subheader("Remaining cash flows")
    st.dataframe(
        pd.DataFrame({
            "Years from settlement": periods / frequency,
            "Cash flow ($)": cash_flows,
            "Present value ($)": present_values,
        }),
        hide_index=True,
        column_config={
            "Years from settlement": st.column_config.NumberColumn(format="%.4f"),
            "Cash flow ($)": st.column_config.NumberColumn(format="%.2f"),
            "Present value ($)": st.column_config.NumberColumn(format="%.2f"),
        },
    )


@st.cache_data(ttl=900, show_spinner=False)
def load_sovereign_spread():
    france, germany = "IRLTLT01FRM156N", "IRLTLT01DEM156N"
    start = date.today() - pd.DateOffset(years=5)
    yields = download_fred((france, germany), start)
    return ((yields[france] - yields[germany]) * 100).rename("Spread (bp)")


def sovereign_spreads():
    st.subheader("France–Germany 10Y sovereign spread")
    spread = load_sovereign_spread()
    common = spread.dropna()
    if common.empty:
        st.warning("No common monthly observations from FRED. Use Refresh data to retry.")
        return

    from matplotlib.figure import Figure

    latest = common.iloc[-1]
    month = common.index[-1]
    previous = spread.get(month - pd.DateOffset(months=1))
    st.metric(
        f"Latest spread · {month:%b %Y}", f"{latest:+.1f} bp",
        delta=f"{latest - previous:+.1f} bp vs prior month" if pd.notna(previous) else None,
        delta_color="off",
    )
    fig = Figure(figsize=(10, 3.2), layout="constrained")
    ax = fig.subplots()
    ax.plot(spread.index, spread, color="#166d99", linewidth=2)
    ax.scatter(month, latest, color="#166d99", zorder=3)
    ax.axhline(0, color="#667085", linewidth=0.8)
    ax.set_ylabel("Spread (bp)")
    ax.grid(axis="y", alpha=0.25)
    st.pyplot(fig)
    st.caption(
        "French 10-year government yield minus German 10-year government yield, "
        "using common monthly OECD observations over the past five years. "
        "A wider spread means French yields rose relative to German yields. "
        "Sources: [France](https://fred.stlouisfed.org/series/IRLTLT01FRM156N) and "
        "[Germany](https://fred.stlouisfed.org/series/IRLTLT01DEM156N), via FRED."
    )


def fixed_income():
    st.subheader("Shared bond inputs")
    a, b, c = st.columns(3)
    face = a.number_input("Face value ($)", 100.0, 10_000_000.0, 1000.0, 100.0)
    coupon = b.number_input("Annual coupon (%)", 0.0, 20.0, 4.0, 0.25) / 100
    ytm = c.number_input("Annual yield to maturity (%)", -10.0, 30.0, 4.5, 0.25) / 100

    curve_tab, sovereign_tab, risk_tab, pricer_tab = st.tabs([
        "Yield Curve", "Sovereign Spreads", "Rate Risk", "Bond Pricer",
    ])
    with curve_tab:
        curve()
    with sovereign_tab:
        sovereign_spreads()
    with risk_tab:
        bond(face, coupon, ytm)
    with pricer_tab:
        bond_pricer(face, coupon, ytm)


@st.cache_data(max_entries=8, show_spinner=False)
def futures_paths(prices):
    # Align closes before computing returns so both legs share each interval.
    common = prices.where(prices > 0).dropna()
    log_returns = np.log(common).diff().dropna()
    cumulative = log_returns.cumsum().reindex(common.index, fill_value=0.0)
    wealth = np.exp(cumulative)
    return common, log_returns, cumulative, wealth / wealth.cummax() - 1


@st.cache_data(max_entries=12, show_spinner=False)
def rolling_risk(returns, window):
    equity, treasury = (returns[name] for name in FUTURES.values())
    rolling = equity.rolling(window)
    return pd.DataFrame({
        "Equity return": rolling.mean() * 252,
        "Equity volatility": rolling.std(ddof=1) * np.sqrt(252),
        "Equity–Treasury correlation": rolling.corr(treasury),
    })


def event_comparison(returns):
    a, b = st.columns(2)
    for col, year in zip((a, b), (2008, 2022)):
        with col:
            event = returns.loc[returns.index.year == year]
            if event.empty:
                st.info(f"No common futures returns available for {year}.")
                continue
            path = np.exp(event.cumsum()) * 100
            starting_close = returns.index[returns.index < event.index[0]]
            if len(starting_close):
                start = pd.DataFrame(
                    100.0, index=starting_close[-1:], columns=event.columns,
                )
                path = pd.concat([start, path])
            line(path, f"{year} · Equity and Treasury futures", "Rebased to 100")
            eq, treasury = (event[name] for name in FUTURES.values())
            correlation = eq.corr(treasury) if len(event) > 1 else np.nan
            metrics([
                ("Equity return", fmt(np.expm1(eq.sum()), "+.1%")),
                ("Treasury return", fmt(np.expm1(treasury.sum()), "+.1%")),
                ("Daily correlation", fmt(correlation, "+.2f")),
            ])
            st.caption(
                f"Return dates · {date_label(event.index[0])} to "
                f"{date_label(event.index[-1])} · {len(event)} observations."
            )
            st.dataframe(
                pd.DataFrame({
                    "Mean daily log return": event.mean() * 100,
                    "Annualized volatility": event.std() * np.sqrt(252) * 100,
                }).rename_axis("Sleeve").reset_index(),
                hide_index=True,
                column_config={
                    "Mean daily log return": st.column_config.NumberColumn(format="%.3f%%"),
                    "Annualized volatility": st.column_config.NumberColumn(format="%.2f%%"),
                },
            )
    st.caption(
        "The 2008 financial crisis tested Treasuries as an equity hedge. "
        "In 2022, inflation and monetary tightening pressured both markets. "
        "The charts compare realized futures performance. Daily correlation "
        "measures co-movement between the two contracts. Mean and volatility use daily "
        "log returns within each calendar year, with volatility scaled by √252."
    )


def cross_asset():
    view = selector(
        "Risk view", ["Performance & drawdowns", "Rolling risk", "2008 vs 2022"],
        "risk_view",
    )
    raw = load_yahoo(FUTURES, start="2000-09-01", adjusted=True)
    data, returns, cumulative, drawdowns = futures_paths(
        raw.rename(columns=FUTURES)
    )
    if returns.empty:
        st.info("At least two common positive futures closes are needed.")
        return

    st.caption(
        f"Common daily history · {date_label(data.index[0])} to "
        f"{date_label(data.index[-1])}. Yahoo Finance continuous futures prices "
        "include contract roll effects and exclude collateral returns."
    )
    if view == "Performance & drawdowns":
        metrics([
            (f"{name} · Max drawdown", fmt(drawdowns[name].min(), ".1%"))
            for name in FUTURES.values()
        ])
        a, b = st.columns(2)
        with a:
            line(cumulative, "Cumulative log returns", "Log return", 375)
            st.caption("The chart sums daily log returns from the first common close.")
        with b:
            line(drawdowns * 100, "Drawdowns from rolling peak", "Drawdown (%)", 375)
            st.caption("Drawdown measures the loss from the running peak, and maximum drawdown is the deepest loss in the displayed history.")
    elif view == "Rolling risk":
        window = selector("Rolling window", list(WINDOWS), "risk_window")
        days = WINDOWS[window]
        rolling = rolling_risk(returns, days)
        metrics([
            (name, fmt(last(rolling[name]), spec))
            for name, spec in zip(rolling, ("+.2%", ".2%", "+.2f"))
        ])
        st.caption(
            f"{days:,} common trading observations per window. Annualized log "
            "return = daily mean × 252. Annualized volatility = sample standard "
            "deviation × √252. Correlation uses daily log returns."
        )
        a, b = st.columns(2)
        with a:
            line(rolling[["Equity return"]] * 100,
                 "Annualized equity log return", "Return (%)", 290)
        with b:
            line(rolling[["Equity volatility"]] * 100,
                 "Annualized equity volatility", "Volatility (%)", 290)
        correlation = "Equity–Treasury correlation"
        line(rolling[[correlation]], correlation, "Correlation", 285, [-1, 1], event_years=(2008, 2022))
        st.caption("Shaded bands mark 2008 and 2022 on the rolling equity–Treasury correlation chart.")
    else:
        event_comparison(returns)


def usd_rates(data):
    """Express each currency in units per USD, with missing legs preserved."""
    rates = pd.DataFrame({"USD": 1.0}, index=data.index)
    for currency, symbol in FX.items():
        if symbol in data:
            leg = data[symbol].where(data[symbol] > 0)
            rates[currency] = 1 / leg if currency in INVERT else leg
    return rates


def cross_matrix(usd_legs):
    # A/B means units of B per unit of A, so divide USD/B by USD/A.
    values = np.outer(1 / usd_legs, usd_legs)
    return pd.DataFrame(values, index=usd_legs.index, columns=usd_legs.index)


def fx_matrix():
    data = usd_rates(load_yahoo(FX.values(), period="1mo"))
    active = data.drop(columns="USD").dropna(how="all")
    if active.empty:
        return
    latest = active.index[-1]
    matrix = cross_matrix(data.loc[latest])
    # USD/USD and currency diagonals are conventionally left blank.
    matrix = matrix.mask(np.eye(len(matrix), dtype=bool))
    st.caption(
        f"Latest FX observation · {date_label(latest)}. "
        "Rows are base currencies. Columns are quote currencies. "
        "A blank cell indicates a diagonal or a missing same-date leg."
    )
    mode = selector("Matrix display", ["Cross-rates", "Daily changes"], "matrix_mode")
    if mode == "Daily changes":
        if len(active) < 2:
            st.info("Two FX observation dates are needed for daily changes.")
            return
        previous = active.index[-2]
        baseline = cross_matrix(data.loc[previous])
        matrix = (matrix / baseline - 1) * 100
        st.caption(f"Change versus {date_label(previous)}.")
        scale = np.nanmax(np.abs(matrix.values)) if matrix.notna().any().any() else 1
        zmax = max(float(scale), 0.01)
        colors = [[0, "#912849"], [0.5, SURFACE], [1, "#126755"]]
        text_format, hover_format = "+.2f", "%{z:+.2f}%"
        limits = dict(zmin=-zmax, zmax=zmax)
    else:
        colors = [[0, "#183251"], [1, "#183251"]]
        text_format, hover_format = ".5f", "%{z:.5f}"
        limits = {}
    labels = [FLAGS[currency] for currency in matrix]
    text = [
        [fmt(value, text_format, suffix="%" if mode == "Daily changes" else "")
         for value in row]
        for row in matrix.to_numpy()
    ]
    fig = go.Figure(go.Heatmap(
        x=labels, y=labels, z=matrix.values, text=text, texttemplate="%{text}",
        colorscale=colors, showscale=False, xgap=3, ygap=3, hoverongaps=False,
        textfont=dict(color=TEXT, size=12),
        hovertemplate=f"Base %{{y}} · Quote %{{x}}<br>{hover_format}<extra></extra>",
        **limits,
    ))
    fig.update_yaxes(autorange="reversed")
    fig.update_xaxes(fixedrange=True)
    render(fig, "Currency cross-rate matrix", "Base", 460, "Quote")
    st.caption("Each cell shows quote currency per unit of base currency or its one-observation percentage change.")


def fx_history():
    a, b, c = st.columns(3)
    base = a.selectbox("Base currency", list(FLAGS), index=1, format_func=FLAGS.get)
    quote = b.selectbox(
        "Quote currency", [currency for currency in FLAGS if currency != base],
        format_func=FLAGS.get,
    )
    label = c.selectbox("Chart horizon", ["3 months", "1 year", "2 years"], index=1)
    symbols = [symbol for c, symbol in FX.items() if c in (base, quote)]
    raw = load_yahoo(symbols)
    legs = usd_rates(raw)
    pair = (legs[quote] / legs[base]).dropna()
    name = f"{base}/{quote}"
    metrics([
        (name, fmt(last(pair), ".5f")),
        *((horizon, fmt(trailing(pair, days), "+.2%"))
          for horizon, days in HORIZONS.items() if horizon != "1Y"),
    ])
    observed = date_label(pair.last_valid_index())
    st.caption(
        f"Yahoo Finance daily FX observations · {observed}. "
        f"The chart shows {quote} per {base} across the selected horizon, and the cards "
        "show the latest rate and changes over 1, 21 and 63 sessions."
    )
    if not pair.empty:
        months = {"3 months": 3, "1 year": 12, "2 years": 24}[label]
        pair = pair.loc[pair.index[-1] - pd.DateOffset(months=months):]
    line(pair.to_frame(name), "FX daily history", f"{quote} per {base}", 390)


def commodities():
    data = load_yahoo(COMMODITIES, period="1y").rename(columns=COMMODITIES)
    metrics([
        (name, fmt(last(series), ",.2f", "$"), fmt(trailing(series, 1), "+.2%"))
        for name, series in data.items()
    ])
    a, b = st.columns(2)
    with a:
        line(normalized(data), "Commodity futures performance", "Rebased to 100")
    with b:
        bars(data.apply(trailing, sessions=21) * 100,
             "Commodity futures · 1M", "Return (%)")
    st.caption(
        f"Yahoo Finance daily observations · {date_range(data)}. "
        "Brent and WTI are quoted per barrel and gold per troy ounce. "
        "Continuous futures prices include contract roll effects. Cards show one-session "
        "changes, lines rebase to 100 on the first shared close, and bars show 21-session returns."
    )


def fx_page():
    views = {
        "FX matrix": fx_matrix, "FX history": fx_history, "Commodities": commodities,
    }
    view = selector("Market", list(views), "fx_view")
    views[view]()


def market_terminal(data, retrieved):
    view = st.segmented_control(
        "Market workspace", ("Market cards", "Market detail", "FX & Commodities"),
        default="Market cards", selection_mode="single", key="market_workspace",
    )
    if view == "Market detail":
        overview()
        return
    if view == "FX & Commodities":
        fx_page()
        return

    period = st.segmented_control(
        "Market period", terminal.PERIODS, default="1W",
        selection_mode="single", key="market_period",
    ) or "1W"
    st.caption(
        f"Snapshot retrieved {retrieved:%d %b %Y %H:%M UTC}. "
        "Observations are dated on each card. Longer periods use the last valid close "
        "at or before the period boundary."
    )
    if period == "1D":
        st.caption("Available US index intraday bars use the previous daily close. Other cards use daily observations.")
    intraday = yahoo(terminal.INTRADAY_SYMBOLS, period="5d", interval="30m") if period == "1D" else {}
    st.subheader("Trailing returns by asset sleeve")
    sleeves = {
        "US equities · S&P 500": "^GSPC",
        "US Treasuries · IEF": "IEF",
        "US investment-grade credit · LQD": "LQD",
        "US high-yield credit · HYG": "HYG",
    }
    windows = {f"{label} · {HORIZONS[label]} sessions": HORIZONS[label] for label in ("1M", "3M", "1Y")}
    etfs = tuple(symbol for symbol in sleeves.values() if symbol != "^GSPC")
    adjusted = yahoo(etfs, adjusted_symbols=etfs)
    rows = []
    for sleeve, symbol in sleeves.items():
        history = data[symbol] if symbol == "^GSPC" else adjusted[symbol]
        closes = terminal.sp500_completed_closes(history, retrieved)
        rows.append({
            "Sleeve": sleeve,
            "Observation": date_label(closes.last_valid_index()),
            **{label: 100 * trailing(closes, sessions) for label, sessions in windows.items()},
        })
    st.dataframe(
        pd.DataFrame(rows), hide_index=True,
        column_config={label: st.column_config.NumberColumn(format="%.2f%%") for label in windows},
    )
    st.caption("Yahoo Finance · Each return compares the latest completed observation with the close the stated number of sessions earlier, using S&P 500 index prices and adjusted ETF closes.")

    if any(not series.empty for series in data.values()):
        terminal.render_briefing(data, period)
        displayed = terminal.render_cards(data, period, intraday)
        if displayed:
            options = list(displayed)
            symbol = st.selectbox("Inspect an instrument", options, index=None,
                                  format_func=lambda key: terminal.INSTRUMENTS[key].label)
            if symbol:
                item = terminal.INSTRUMENTS[symbol]
                line(displayed[symbol].to_frame(item.label), item.label, item.units)
                st.caption(f"The line shows observed {item.label} levels over the selected {period} period.")
    else:
        st.warning("No market observations were returned. Use Refresh market data to retry.")


def world_equity_map():
    a, b = st.columns(2)
    window = a.selectbox("Lookback", ["1M · 21 sessions", "3M · 63 sessions", "1Y · 252 sessions"], index=1)
    sessions = HORIZONS[window.split()[0]]
    field = b.selectbox("Map color", ["Index return", "Drawdown from window high", "Annualized volatility"])
    prices = load_yahoo(WORLD_EQUITIES)
    cutoff = pd.Timestamp.now(tz="UTC").tz_localize(None).normalize()
    if not prices.empty:
        prices = prices.loc[prices.index < cutoff].sort_index()
    rows = []
    for symbol, (country, name) in WORLD_EQUITIES.items():
        history = prices[symbol].dropna()
        history = history[history > 0].tail(sessions + 1)
        if len(history) <= sessions:
            continue
        rows.append({
            "Country": country, "Benchmark": name, "Observation": date_label(history.index[-1]),
            "Index return": 100 * trailing(history, sessions),
            "Drawdown from window high": 100 * (history.iloc[-1] / history.max() - 1),
            "Annualized volatility": 100 * np.log(history).diff().std() * np.sqrt(252),
        })
    st.caption(
        "Yahoo Finance daily index closes through the previous UTC date. Each benchmark uses "
        "its own trading sessions and local currency. Index dividend conventions can differ."
    )
    if not rows:
        st.info("No benchmark has enough history for this lookback.")
        return
    stats = pd.DataFrame(rows)
    scale = {
        "Index return": [(0, RED), (0.5, SURFACE), (1, GREEN)],
        "Drawdown from window high": [(0, RED), (1, "#663743")],
        "Annualized volatility": [(0, "#22485b"), (1, CYAN)],
    }[field]
    limits = {}
    if field == "Index return":
        limit = max(1, stats[field].abs().max())
        limits = {"zmin": -limit, "zmax": limit}
    elif field == "Drawdown from window high":
        limits = {"zmin": min(-1, stats[field].min()), "zmax": 0}
    else:
        limits = {"zmin": 0, "zmax": max(1, stats[field].max())}
    fig = go.Figure(go.Choropleth(
        locations=stats["Country"], z=stats[field], colorscale=scale, **limits,
        colorbar=dict(title="%", ticksuffix="%"),
        customdata=stats[["Benchmark", "Observation", "Index return",
                          "Drawdown from window high", "Annualized volatility"]].to_numpy(),
        hovertemplate=(
            "<b>%{customdata[0]}</b> · %{customdata[1]}"
            "<br>Index return %{customdata[2]:+.2f}%"
            "<br>Drawdown %{customdata[3]:.2f}%"
            "<br>Annualized vol %{customdata[4]:.2f}%<extra></extra>"
        ),
    ))
    fig.update_geos(
        projection_type="natural earth", showframe=False, showcountries=True,
        showland=True, landcolor="#26364a", countrycolor="#526680",
        coastlinecolor="#526680", bgcolor=SURFACE,
    )
    render(fig, f"{field} · {window}", height=490, hovermode="closest")
    st.dataframe(
        stats.drop(columns="Country").sort_values(field, ascending=field == "Drawdown from window high"),
        hide_index=True,
        column_config={column: st.column_config.NumberColumn(format="%.2f%%")
                       for column in ("Index return", "Drawdown from window high", "Annualized volatility")},
    )
    st.caption(
        "Index return compares the two endpoint closes. Drawdown shows the latest close "
        "relative to the highest close in the window. Annualized volatility is the sample "
        "standard deviation of daily log returns multiplied by √252."
    )
    missing = [name for _, name in WORLD_EQUITIES.values() if name not in stats["Benchmark"].values]
    if missing:
        st.caption(f"Insufficient data for this window · {', '.join(missing)}.")


def macro_regimes(data):
    st.caption("Manual assessment · Compare each release with the previous comparable print.")
    directions = ("Accelerating", "Decelerating")
    growth_col, inflation_col = st.columns(2)
    growth = growth_col.segmented_control(
        "Growth", directions, default=st.session_state.get("macro_growth"),
        key="macro_growth_widget",
    )
    inflation = inflation_col.segmented_control(
        "Inflation", directions, default=st.session_state.get("macro_inflation"),
        key="macro_inflation_widget",
    )
    st.session_state["macro_growth"] = growth
    st.session_state["macro_inflation"] = inflation

    quadrants = (
        ("Decelerating", "Accelerating", "g_down__pi_up"),
        ("Accelerating", "Accelerating", "g_up__pi_up"),
        ("Decelerating", "Decelerating", "g_down__pi_down"),
        ("Accelerating", "Decelerating", "g_up__pi_down"),
    )
    cards = []
    for growth_direction, inflation_direction, code in quadrants:
        selected = (growth, inflation) == (growth_direction, inflation_direction)
        cards.append(
            f'<div class="desk-regime" data-selected="{str(selected).lower()}">'
            f'<strong>{code}</strong>{" · Selected" if selected else ""}'
            f'<small>Growth {growth_direction.lower()} · Inflation {inflation_direction.lower()}</small></div>'
        )
    st.html(f'<div class="desk-regime-map" aria-label="Growth–inflation map">{"".join(cards)}</div>')
    if growth is None or inflation is None:
        st.caption("Select both directions to classify the regime. Leave the direction unselected for an unchanged or missing print.")
        return

    desk_read = {
        ("Accelerating", "Accelerating"): (
            "Stronger demand and rising inflation can push Treasury yields higher. "
            "The 2s10s curve can flatten if policy-sensitive short yields rise faster. "
            "Watch whether high-yield spreads stay contained despite higher borrowing costs."
        ),
        ("Accelerating", "Decelerating"): (
            "Easing inflation can relieve front-end rate pressure while stronger activity supports credit. "
            "Watch for a steeper 2s10s curve if short yields fall faster, and whether high-yield spreads tighten."
        ),
        ("Decelerating", "Accelerating"): (
            "Rising inflation can keep policy rates elevated even as growth slows. "
            "Watch whether high-yield spreads widen and whether 10Y yields rise or fall. "
            "Inflation pressure and demand for safe assets can pull long yields in opposite directions."
        ),
        ("Decelerating", "Decelerating"): (
            "Slowing growth and easing inflation can support Treasury prices as expected policy rates fall. "
            "High-yield spreads can widen if investors become more concerned about defaults. "
            "Check both legs before drawing conclusions about corporate-bond performance."
        ),
    }
    st.subheader("Desk interpretation")
    st.caption("Possible market response to the selected regime")
    st.write(desk_read[growth, inflation])

    st.subheader("What markets actually did")
    period = st.segmented_control("Market comparison period", ("1W", "1M", "3M"),
                                  default="1M", key="macro_market_period") or "1M"
    symbols = ("DGS2", "DGS10", "DGS10 − DGS2", "BAMLH0A0HYM2")
    for column, symbol in zip(st.columns(len(symbols)), symbols):
        item = terminal.INSTRUMENTS[symbol]
        history, complete = terminal.period_history(data[symbol], period)
        change = terminal.period_change(item, history, complete)
        value = terminal.quote_value(item, history.iloc[-1]) if not history.empty else "—"
        move = f"{change:+.1f} bp" if change is not None else None
        column.metric(item.label, value, move, delta_color="off")
        if change is not None:
            column.caption(f"{history.index[0]:%d %b %Y} to {history.index[-1]:%d %b %Y}")
        elif not history.empty:
            column.caption(f"{history.index[-1]:%d %b %Y} · Insufficient period history")
        else:
            column.caption("FRED data unavailable")
    st.caption(
        "Source FRED. The window ends at each series’ latest observation. "
        "Historical performance by regime requires dated macro releases and asset histories."
    )


@st.cache_data(max_entries=256, show_spinner=False)
def callable_value(note, rate_shift=0.0):
    return price_note(note, rate_shift=rate_shift)


def callable_rate_risk(note, base, rate_shift=0.0):
    bump = 0.001
    down = callable_value(note, rate_shift - bump).callable
    up = callable_value(note, rate_shift + bump).callable
    duration = (down - up) / (2 * base * bump)
    dv01 = (down - up) / (2 * bump * 10_000)
    convexity = (down + up - 2 * base) / (base * bump**2)
    return duration, dv01, convexity


def callable_note_lab():
    st.caption("Issuer-callable fixed-rate debt · Hull–White one-factor model")
    saved = st.session_state.get("priced_note", CallableNote())
    frequencies = {1: "Annual", 2: "Semiannual", 4: "Quarterly"}
    with st.sidebar.form("callable_note_inputs"):
        st.subheader("Note terms")
        notional = st.number_input("Notional ($)", 1_000.0, 100_000_000.0, float(saved.notional), 10_000.0)
        years = st.number_input("Maturity (years)", 2, 15, saved.years)
        coupon = st.number_input("Annual coupon (%)", 0.0, 20.0, saved.coupon * 100, 0.25)
        frequency = st.selectbox("Coupon frequency", list(frequencies),
                                 index=list(frequencies).index(saved.frequency), format_func=frequencies.get)
        enable_calls = st.checkbox("Issuer can call the note", value=saved.first_call is not None)
        first_call = st.number_input("First call (year)", 1, 15, saved.first_call or 2)
        schedule = st.selectbox("Call schedule", ("Annual", "Every coupon date"),
                                index=int(saved.calls_per_year > 1))
        call_price = st.number_input("Call price (% of par)", 80.0, 120.0, saved.call_price * 100, 0.25)
        st.subheader("Model inputs")
        zero_1y = st.number_input("1Y zero rate (%)", -5.0, 25.0, saved.zero_1y * 100, 0.25)
        zero_10y = st.number_input("10Y zero rate (%)", -5.0, 25.0, saved.zero_10y * 100, 0.25)
        vol = st.number_input("Short-rate volatility (%)", 0.0, 5.0, saved.volatility * 100, 0.1)
        reversion = st.number_input("Mean reversion (% per year)", 0.0, 100.0, saved.mean_reversion * 100, 0.5)
        submitted = st.form_submit_button("Price note", type="primary")
    if submitted:
        if enable_calls and first_call >= years:
            st.error("The first call must be before maturity. Disable call rights for a straight note.")
            return
        st.session_state["priced_note"] = CallableNote(
            notional=notional, years=years, coupon=coupon / 100, frequency=frequency,
            first_call=first_call if enable_calls else None,
            calls_per_year=1 if schedule == "Annual" else frequency, call_price=call_price / 100,
            zero_1y=zero_1y / 100, zero_10y=zero_10y / 100,
            volatility=vol / 100, mean_reversion=reversion / 100,
        )
        st.session_state.pop("callable_scenarios", None)
    if "priced_note" not in st.session_state:
        st.info("Set the terms and select Price note in the sidebar.")
        return

    note = st.session_state["priced_note"]
    base = callable_value(note)
    vol_up = callable_value(replace(note, volatility=note.volatility + 0.001)).callable
    option = max(0.0, base.straight - base.callable)
    duration, dv01, convexity = callable_rate_risk(note, base.callable)
    st.caption(f"Priced terms · ${note.notional:,.0f} notional · {note.years}Y · {note.coupon:.2%} annual coupon")
    metrics([(label, f"{value / note.notional * 100:.3f}% of par", f"${value:,.2f}")
             for label, value in (("Straight bond", base.straight), ("Callable note", base.callable),
                                  ("Issuer call option", option))])
    metrics([
        ("Effective duration", f"{duration:.2f} yr"),
        ("DV01", f"${dv01:,.2f}"),
        ("Effective convexity", f"{convexity:.2f} yr²"),
        ("Value change for +10 vol bp", f"{vol_up - base.callable:+,.2f} USD"),
    ])
    st.caption("Rate risk uses parallel ±10 bp zero-curve shifts with the option repriced at each shock.")

    fig = go.Figure(go.Waterfall(
        x=["Straight bond", "Issuer call", "Callable note"], measure=["absolute", "relative", "total"],
        y=[base.straight / note.notional * 100, -option / note.notional * 100, 0],
        customdata=[base.straight, -option, base.callable],
        decreasing={"marker": {"color": RED}}, totals={"marker": {"color": BLUE}},
        hovertemplate="%{x}: %{y:.3f}% of par<br>%{customdata:,.2f} USD<extra></extra>",
    ))
    render(fig, "Value decomposition", "% of par")
    st.caption(
        "The chart subtracts the issuer’s call option from the straight bond value. "
        "The issuer may redeem at a scheduled call date after paying that date’s coupon. "
        "Lower rates can make a call more attractive and limit the investor’s upside, "
        "which can produce negative convexity. "
        "Higher volatility can increase the value of the issuer’s option."
    )

    if st.button("Run Scenario Analysis"):
        shocks = np.arange(-200, 201, 50)
        volatilities = np.unique(np.r_[np.linspace(0, max(0.03, note.volatility * 1.5), 7), note.volatility])
        with st.spinner("Repricing the note and embedded option…"):
            grid = [[callable_value(replace(note, volatility=float(sigma)), bp / 10_000).callable
                     for bp in shocks] for sigma in volatilities]
            base_values = grid[np.searchsorted(volatilities, note.volatility)]
            risk = [callable_rate_risk(note, value, bp / 10_000) for bp, value in zip(shocks, base_values)]
        st.session_state["callable_scenarios"] = (shocks, volatilities, np.asarray(grid), np.asarray(risk))
    if "callable_scenarios" in st.session_state:
        shocks, volatilities, values, risk = st.session_state["callable_scenarios"]
        fig = go.Figure(go.Heatmap(
            x=shocks, y=volatilities * 100, z=values - base.callable, zmid=0, colorscale="RdBu",
            colorbar={"title": "USD"},
            hovertemplate="Curve %{x:+} bp · Vol %{y:.2f}%<br>P&L %{z:,.0f} USD<extra></extra>",
        ))
        render(fig, "Callable note scenario P&L", "Short-rate volatility (%)", 375, "Parallel rate shock (bp)")
        st.caption("Each cell subtracts the base note value from its value at the selected rate and volatility shocks.")
        col_rate, col_vol = st.columns(2)
        bp = col_rate.selectbox("Inspect rate shock (bp)", shocks, index=len(shocks) // 2)
        sigma = col_vol.selectbox("Inspect volatility (%)", volatilities, format_func=lambda value: f"{value:.2%}",
                                  index=int(np.searchsorted(volatilities, note.volatility)))
        scenario = callable_value(replace(note, volatility=float(sigma)), bp / 10_000)
        metrics([
            ("Callable scenario value", f"${scenario.callable:,.2f}"),
            ("Issuer call scenario value", f"${max(0.0, scenario.straight - scenario.callable):,.2f}"),
            ("Investor P&L", f"{scenario.callable - base.callable:+,.2f} USD"),
        ])
        curve_values = np.array([callable_value(note, shift / 10_000).straight for shift in shocks])
        base_vol_values = values[np.searchsorted(volatilities, note.volatility)]
        view = selector("Sensitivity", ["Prices", "Issuer option", "Volatility", "Effective duration", "DV01"],
                        "callable_sensitivity")
        fig = go.Figure()
        if view == "Volatility":
            fig.add_scatter(x=volatilities * 100, y=values[:, len(shocks) // 2] / note.notional * 100)
            render(fig, "Callable note at the base zero curve", "% of par", 322, "Short-rate volatility (%)")
        else:
            units = "% of par"
            if view == "Prices":
                fig.add_scatter(x=shocks, y=curve_values / note.notional * 100, name="Straight bond")
                fig.add_scatter(x=shocks, y=base_vol_values / note.notional * 100, name="Callable note")
            elif view == "Issuer option":
                fig.add_scatter(x=shocks, y=np.maximum(0, curve_values - base_vol_values) / note.notional * 100)
            else:
                measure, units = (0, "Years") if view == "Effective duration" else (1, "USD per bp")
                fig.add_scatter(x=shocks, y=risk[:, measure])
            render(fig, f"{view} at base volatility", units, 322, "Parallel rate shock (bp)")
        st.caption("The sensitivity chart varies one input and holds the other at its base value.")
    st.caption(
        "The model fits each time step to discount factors built from manually entered, continuously compounded "
        "zero rates. Zero rates are interpolated linearly between 1Y and 10Y and held flat outside. "
        f"Maximum discount-factor fit error: {base.fit_error:.1e}. Volatility and mean reversion are scenario assumptions. "
        "The model excludes default risk, funding adjustments, hedging costs and commercial margins."
    )


def cms_steepener_lab():
    st.caption("Indicative coupon scenarios using manually entered CMS swap rates")
    a, b, c, d = st.columns(4)
    short_tenor = a.selectbox("Short CMS tenor", (2, 5, 10), format_func=lambda years: f"{years}Y")
    long_tenor = b.selectbox("Long CMS tenor", (15, 20, 30), index=2, format_func=lambda years: f"{years}Y")
    short = c.number_input(f"CMS {short_tenor}Y rate (%)", -5.0, 20.0, 3.5, .25)
    long = d.number_input(f"CMS {long_tenor}Y rate (%)", -5.0, 20.0, 4.25, .25)
    a, b, c, d = st.columns(4)
    multiple = a.number_input("Coupon multiplier", 0.0, 20.0, 4.0, .25)
    floor = b.number_input("Coupon floor (%)", 0.0, 20.0, 0.0, .25)
    cap = c.number_input("Coupon cap (%)", 0.0, 30.0, 8.0, .25)
    shock = d.number_input("Slope scenario (bp)", 0, 300, 50, 25) / 100
    if cap < floor:
        st.error("The coupon cap must be at or above the floor.")
        return
    current = cms_coupon(long, short, multiple, floor, cap)
    metrics([
        ("CMS spread", f"{(long - short) * 100:+.1f} bp"),
        ("Indicative annual coupon", f"{current:.2f}%"),
        ("Steepening coupon", f"{cms_coupon(long + shock, short, multiple, floor, cap):.2f}%"),
        ("Flattening coupon", f"{cms_coupon(long - shock, short, multiple, floor, cap):.2f}%"),
    ])
    st.caption(f"Slope scenarios move the long CMS rate by ±{shock * 100:.0f} bp with the short rate held fixed.")
    a, b = st.columns(2)
    with a:
        span = max(2.0, abs(long - short) + shock)
        spreads = np.linspace(-span, span, 121)
        fig = go.Figure(go.Scatter(x=spreads * 100, y=cms_coupon(spreads, 0, multiple, floor, cap),
                                   line={"color": CYAN}, mode="lines"))
        fig.add_vline(x=(long - short) * 100, line_dash="dot", line_color=TEXT)
        render(fig, "Coupon payoff by CMS spread", "Annual coupon (%)", 340, "Long minus short (bp)")
    with b:
        offsets = np.linspace(-max(1.0, shock), max(1.0, shock), 31)
        short_grid, long_grid = short + offsets, long + offsets
        fig = go.Figure(go.Heatmap(
            x=short_grid, y=long_grid, z=cms_coupon(long_grid[:, None], short_grid, multiple, floor, cap),
            colorscale="Blues", colorbar={"title": "%"},
            hovertemplate="Short %{x:.2f}% · Long %{y:.2f}%<br>Coupon %{z:.2f}%<extra></extra>",
        ))
        render(fig, "Coupon by long and short CMS rates", f"CMS {long_tenor}Y (%)", 340, f"CMS {short_tenor}Y (%)")
    st.caption(
        "Coupon = multiplier × CMS spread, bounded by the floor and cap. "
        "For a nonnegative multiplier and floor, an inverted curve puts the coupon at the floor. "
        "This analysis shows coupon mechanics and scenarios using illustrative or manually supplied swap rates."
    )


def structured_products_lab():
    view = selector("Product", ["Callable Fixed-Rate Note", "CMS Steepener"], "structured_view")
    if view == "Callable Fixed-Rate Note":
        callable_note_lab()
    else:
        cms_steepener_lab()


def main():
    title = "FIXED INCOME & STRUCTURED PRODUCTS TERMINAL"
    st.set_page_config(
        page_title=title, layout="wide", initial_sidebar_state="expanded",
    )
    st.markdown(STYLE, unsafe_allow_html=True)
    st.html(terminal.TERMINAL_STYLE)
    pages = {
        "01 — Market Terminal": None,
        "02 — Fixed Income": fixed_income,
        "03 — Cross-Asset Risk": cross_asset,
        "04 — Structured Products Lab": structured_products_lab,
        "05 — Macro Regimes": None,
        "06 — World Equity Map": world_equity_map,
    }
    with st.sidebar:
        st.markdown(
            '<div class="desk-brand">Fixed Income &amp; Structured Products</div>',
            unsafe_allow_html=True,
        )
        st.divider()
        page = st.radio("Workspace", list(pages))
        st.divider()
        if st.button("Refresh market data"):
            yahoo.clear()
            market_snapshot.clear()
        st.caption("Yahoo Finance · FRED")
    st.title(title)
    st.html('<p class="desk-subtitle">Global Macro Intelligence, Rates Analytics &amp; Structured Products Pricing</p>')
    with st.spinner("Loading market snapshot…"):
        data, retrieved = market_snapshot()
    terminal.render_ticker(data)
    st.header(page.split(" — ", 1)[1])
    if page.startswith("01"):
        market_terminal(data, retrieved)
    elif page.startswith("05"):
        macro_regimes(data)
    else:
        pages[page]()


if __name__ == "__main__":
    main()
