# Fixed Income & Structured Products Terminal

Global Macro Intelligence, Rates Analytics & Structured Products Pricing.

A Streamlit project for a fixed-income desk briefing and an MSc Global Macro course. The terminal brings together rates, spreads, futures and other market context, with separate workspaces for bond pricing and cross-asset risk.

## Run locally

Use Python 3.12 and uv.

```bash
uv sync --locked
uv run streamlit run app.py
```

Open the Local URL shown by Streamlit. The project uses the existing locked dependencies. The Mac launcher `sh run-dashboard.sh` can reuse the local environment set up outside a cloud-synced Desktop and reopen an existing terminal session.

## Phase 1–2 coverage

| Workspace | Current coverage | Later-phase work |
| --- | --- | --- |
| Market Terminal | Daily ticker, period controls, observation dates, rule-based briefing, comparable 1M/3M/1Y returns for equities, Treasuries and two credit sleeves, FX and commodities | Daily European sovereign observations |
| Fixed Income | US Treasury curves, monthly France–Germany 10Y spread chart in Matplotlib, bond position stress test and fractional-period clean/dirty pricer | International curves, key-rate risk and credit scenarios |
| Cross-Asset Risk | ES/ZN cumulative log returns, drawdowns, rolling equity–Treasury correlation with 2008/2022 highlights, and named stress windows with daily mean and annualized volatility for both sleeves | Historical filtering and a cross-asset correlation heatmap |
| Structured Products Lab | Hull–White callable note, rate and volatility sensitivities, CMS coupon scenarios | Market calibration and full CMS present-value pricing |
| Macro Regimes | Manual four-quadrant map, conditional desk interpretation and observed Treasury and credit moves | Publication-date regime history and Bloomberg CSV imports |
| World Equity Map | Interactive country benchmarks colored by local-currency index return, current drawdown from the window high, or realized volatility over 21, 63 or 252 sessions | Common-currency return comparison |

### Market conventions

- FRED Treasury constant-maturity yields are in percent. US curve spreads use same-date observations and are shown in basis points. ICE BofA option-adjusted spreads available on FRED are converted from percent to basis points.
- The Yahoo Finance cards distinguish cash indices, futures, ETF prices and FX. Futures prices are continuous-contract price proxies and may reflect contract rolls. The existing Market Detail view retains its adjusted ETF series.
- Longer period cards compare the latest daily value with the last observation on or before the calendar cutoff. YTD uses the prior year-end. A missing baseline leaves the change unavailable. Rates use absolute changes; prices use simple percentage returns.
- In the 1D view, available US index intraday bars compare with the preceding session close. Other instruments show explicitly labelled daily observations. The daily ticker uses the last two daily observations.
- Trailing sleeve returns use 21, 63 and 252 sessions for 1M, 3M and 1Y, with an observation date per sleeve. They use the S&P 500 price index and adjusted ETF closes. Each series excludes the current NY date before 16:00 ET as a conservative guard against partial daily bars.
- The world map excludes the current UTC date and shows the latest eligible observation for each benchmark. Holiday calendars and index dividend conventions can differ. The app flags benchmarks with insufficient observations.

## 1:1 check-in

- **Show what runs.** Open World Equity Map, switch from index return to drawdown, and inspect a benchmark's observation date.
- **Show what changed.** Compare 2008 and 2022 equity and Treasury mean returns and volatility, then show the four sleeves on the same horizons in Market Terminal.
- **Discuss what to try next.** Compare local-currency returns with USD returns to isolate the effect of currency translation.

See the [help log](HELP_LOG.md) for assistance received and given.
- Snapshot retrieval time and individual observation dates are distinct. Data may be delayed or incomplete. Trading-session status is omitted until a reliable calendar is available.

## Project development

The project combines a Streamlit market overview with dedicated views for US Treasury curves,
FX, commodities and cross-asset risk. The work recorded in the help log added trailing returns,
stress-window statistics and the world equity map. Subsequent additions connected a yield shock
to the P&L of an illustrative bond position and added a monthly France–Germany sovereign spread
chart using Matplotlib. The initial prototype is not preserved in Git.

## Structured Products Lab

- **Callable Fixed-Rate Note.** Price a straight bond and an issuer-callable note on the same discount curve. The difference is the issuer's option. Coupon dates and call dates align with the monthly lattice. The coupon is paid on a call date and the issuer compares the remaining continuation value, excluding that coupon, with the contractual call price.
- **Discounting and scenarios.** A one-factor Hull–White trinomial tree with moment-matched transitions fits the input discount factors through a deterministic shift at each step. The two manually entered zero rates are continuously compounded. The model interpolates the zero rates linearly between 1Y and 10Y and holds them flat outside. Effective duration, USD DV01 and effective convexity use parallel ±10 bp repricing. The volatility KPI uses a +10 bp bump to absolute short-rate volatility. The scenario grid runs on demand. Volatility and mean reversion are manual assumptions. The model excludes credit, funding, hedging costs and commercial margins. [Hull and White, Using Hull–White Interest Rate Trees](https://www-2.rotman.utoronto.ca/~hull/downloadablepublications/USETREE.pdf)
- **CMS Steepener.** Enter illustrative or observed CMS swap rates in percent. The annual coupon is `clip(multiplier × (long CMS − short CMS), floor, cap)`. The payoff diagram and heatmap show how the coupon responds to the curve. This tool evaluates the coupon at given swap rates. It does not discount future coupons or value CMS convexity.

## Test

```bash
uv run --locked python -m unittest discover -s tests -v
```
