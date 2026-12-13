from datetime import date
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse

import pandas as pd

import fred_feed as feed
import market_terminal as terminal


class FredFeedTests(TestCase):
    def setUp(self):
        self.year = date.today().year
        self.start = pd.Timestamp(self.year - 1, 12, 1)

    def test_fred_exports_are_independent_and_keep_credit_in_percent(self):
        def respond(request, timeout):
            query = parse_qs(urlparse(request.full_url).query)
            symbol = query["id"][0]
            self.assertIn(symbol, terminal.CREDIT_SYMBOLS)
            self.assertEqual(query["cosd"], [self.start.strftime("%Y-%m-%d")])
            if symbol == "BAMLC0A0CM":
                raise TimeoutError("read timed out")
            return BytesIO(f"observation_date,{symbol}\n{self.year}-01-02,3.75\n".encode())

        with patch.object(feed, "urlopen", side_effect=respond):
            credit = feed.download_fred(terminal.CREDIT_SYMBOLS, self.start)
        self.assertTrue(credit["BAMLC0A0CM"].isna().all())
        data = terminal.market_series(pd.DataFrame(), pd.DataFrame(columns=terminal.YIELD_SYMBOLS), credit)
        self.assertEqual(data["BAMLH0A0HYM2"].iloc[0], 375)

    def test_treasury_fallback_handles_multiple_years_and_missing_quotes(self):
        def respond(request, timeout):
            url = urlparse(request.full_url)
            if url.hostname == "fred.stlouisfed.org":
                return BytesIO(b"<html>Temporarily unavailable</html>")
            year = int(url.path.split("/")[-2])
            return BytesIO(
                f"Date,3 Mo,2 Yr,5 Yr,10 Yr,30 Yr\n12/15/{year},4,4.1,4.2,4.4,4.6\n"
                f"12/16/{year},4,4.1,,4.4,4.6\n".encode()
            )

        with patch.object(feed, "urlopen", side_effect=respond):
            yields = feed.download_fred(terminal.YIELD_SYMBOLS, self.start)
        self.assertEqual(len(yields.dropna()), 2)
        self.assertTrue(yields["DGS5"].loc[f"{self.year}-12-16":].isna().all())
        data = terminal.market_series(pd.DataFrame(), yields, pd.DataFrame())
        self.assertAlmostEqual(data["DGS10 − DGS2"].iloc[-1], 30)
        self.assertEqual(len(data["DGS30 − DGS5"]), 2)

    def test_oecd_fallback_preserves_dates_and_requires_both_legs(self):
        symbols = tuple(feed.OECD_SYMBOLS.values())

        def respond(request, timeout):
            if "fred.stlouisfed.org" in request.full_url:
                raise HTTPError(request.full_url, 503, "Unavailable", None, None)
            return BytesIO(
                f"REF_AREA,TIME_PERIOD,OBS_VALUE\nFRA,{self.year}-01,3.5\n"
                f"DEU,{self.year}-01,2.5\nFRA,{self.year}-02,3.6\n"
                "REF_AREA,TIME_PERIOD,OBS_VALUE\n".encode()
            )

        with patch.object(feed, "urlopen", side_effect=respond):
            yields = feed.download_fred(symbols, self.start)
        spread = (yields[symbols[0]] - yields[symbols[1]]) * 100
        self.assertEqual(spread.loc[pd.Timestamp(self.year, 1, 1)], 100)
        self.assertTrue(pd.isna(spread.loc[pd.Timestamp(self.year, 2, 1)]))

    def test_total_outage_keeps_empty_columns(self):
        with patch.object(feed, "urlopen", side_effect=TimeoutError):
            data = feed.download_fred(terminal.YIELD_SYMBOLS, self.start)
        self.assertTrue(data.empty)
        self.assertEqual(tuple(data), terminal.YIELD_SYMBOLS)
        self.assertIsInstance(data.index, pd.DatetimeIndex)
