"""Public FRED exports and publisher fallbacks for rates."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from io import BytesIO
import logging
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pandas as pd

LOGGER = logging.getLogger(__name__)
TREASURY_COLUMNS = {
    "DGS3MO": "3 Mo",
    "DGS2": "2 Yr",
    "DGS5": "5 Yr",
    "DGS10": "10 Yr",
    "DGS30": "30 Yr",
}
OECD_SYMBOLS = {"FRA": "IRLTLT01FRM156N", "DEU": "IRLTLT01DEM156N"}


def fetch_csv(url, source, parse, timeout=10):
    try:
        request = Request(url, headers={"Accept": "text/csv"})
        with urlopen(request, timeout=timeout) as response:
            data = parse(pd.read_csv(BytesIO(response.read())))
        if data.dropna(how="all").empty:
            LOGGER.warning("%s returned no numeric observations", source)
        return data
    except (OSError, ValueError, KeyError) as error:
        LOGGER.warning("%s download failed: %s (%s)", source, type(error).__name__, error)
        return pd.DataFrame(index=pd.DatetimeIndex([]))


def dated_values(data, date_column, columns, date_format):
    dates = pd.to_datetime(data[date_column], format=date_format)
    if dates.isna().any() or dates.duplicated().any():
        raise ValueError("Missing or duplicate observation dates")
    values = data[list(columns)].apply(pd.to_numeric, errors="coerce")
    return values.set_axis(pd.DatetimeIndex(dates).rename(None))


def fred_series(symbol, start):
    query = urlencode({"id": symbol, "cosd": start.date().isoformat()})

    def parse(data):
        date_column = "observation_date" if "observation_date" in data else "DATE"
        return dated_values(data, date_column, [symbol], "%Y-%m-%d")

    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?{query}"
    return fetch_csv(url, f"FRED {symbol}", parse, timeout=15)


def treasury_year(year, symbols):
    query = urlencode({
        "type": "daily_treasury_yield_curve",
        "field_tdr_date_value": year,
        "_format": "csv",
    })
    url = (
        "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
        f"daily-treasury-rates.csv/{year}/all?{query}"
    )
    columns = {TREASURY_COLUMNS[symbol]: symbol for symbol in symbols}

    def parse(data):
        values = dated_values(data, "Date", columns, "%m/%d/%Y")
        return values.loc[values.index.year == year].rename(columns=columns)

    return fetch_csv(url, f"U.S. Treasury {year}", parse)


def oecd_yields(start):
    query = urlencode({"startPeriod": start.strftime("%Y-%m"), "format": "csvfile"})
    url = (
        "https://sdmx.oecd.org/public/rest/v1/data/"
        f"OECD.SDD.STES,DSD_STES@DF_FINMARK,4.0/FRA+DEU.M.IRLT.PA.....?{query}"
    )

    def parse(data):
        # The export can include repeated header rows. Select the two reference areas.
        data = data.loc[data["REF_AREA"].isin(OECD_SYMBOLS)].copy()
        data["TIME_PERIOD"] = pd.to_datetime(data["TIME_PERIOD"], format="%Y-%m")
        data["OBS_VALUE"] = pd.to_numeric(data["OBS_VALUE"], errors="coerce")
        return data.pivot(index="TIME_PERIOD", columns="REF_AREA", values="OBS_VALUE").rename(
            columns=OECD_SYMBOLS
        )

    return fetch_csv(url, "OECD long-term interest rates", parse)


def download_fred(symbols, start):
    start = pd.Timestamp(start)
    # A single start date on a multi-series FRED export can return full histories.
    with ThreadPoolExecutor(max_workers=min(len(symbols), 5)) as pool:
        data = pd.concat(pool.map(lambda symbol: fred_series(symbol, start), symbols), axis=1)
        data = data.reindex(columns=list(symbols)).sort_index().loc[start:]
        if data.dropna().empty and start.year <= date.today().year and set(symbols) <= TREASURY_COLUMNS.keys():
            years = range(start.year, date.today().year + 1)
            treasury = pd.concat(pool.map(lambda year: treasury_year(year, symbols), years))
            data = data.combine_first(treasury)
        elif data.dropna().empty and set(symbols) == set(OECD_SYMBOLS.values()):
            oecd = oecd_yields(start).sort_index().loc[start:]
            if not oecd.reindex(columns=list(symbols)).dropna().empty:
                # Keep both legs on the same publisher's monthly release.
                data = oecd
    return data.reindex(columns=list(symbols)).sort_index().loc[start:]
