"""Regression tests of core/ against the results of the original (v1) programs.

Run from the repository root:  python -m unittest tests.test_core -v   (about 2 minutes, needs Gurobi)
Expected values are copied from the original result workbooks (Joint1Y_6_Sweep, Joint6Y_Sweep,
Joint6Y_ContCap, capacity_plan_wind_pv_only, transaction-charge sensitivity).
Tolerances allow for the 1 % MIP gap; the original runs ended far inside it.
"""
import unittest

import numpy as np

from core import config, data, metrics, model

D = data.load()


def annual(d, md, **kw):
    model.check_dispatch(d, md.price)
    return metrics.annual_table(d, md.price, md.years, **kw)


class TestData(unittest.TestCase):
    def test_shapes(self):
        self.assertEqual(list(D), list(config.MARKETS))
        for md in D.values():
            self.assertEqual(md.price.shape, (len(config.YEARS), config.HOURS_PER_YEAR))


class TestMetrics(unittest.TestCase):
    def test_break_even_matches_present_value_factor(self):
        r, n = config.DISCOUNT_RATE, config.LIFE_PSH
        self.assertAlmostEqual(metrics.break_even_meur_per_mw(1e6), (1 - (1 + r) ** -n) / r, places=9)

    def test_bcr_nan_at_zero_capacity(self):
        a, f = metrics.annualized_capex_vre(0.0, 0.0), metrics.fom_vre(0.0, 0.0)
        self.assertTrue(np.isnan(metrics.bcr(1.0, a, f)))

    def test_bcr_standard_definition(self):
        """BCR = (B + A + FOM) / (A + FOM) = 1 + B / (A + FOM), via add_bcr as in run/03 and run/04; NaN at A + FOM = 0."""
        import pandas as pd
        from core import cases
        w, s = np.array([2.0, 0.0, 1.5]), np.array([1.0, 0.0, 0.0])
        a, f = metrics.annualized_capex_vre(w, s), metrics.fom_vre(w, s)
        benefit = np.array([1.2e5, 3.0e4, -2.0e4])
        t = cases.add_bcr(pd.DataFrame({"dnab_hybrid": benefit, "annualized_capex_vre": a, "fom_vre": f,
                                        "initial_capex_vre": metrics.initial_capex_vre(w, s)}),
                          "dnab_hybrid", "bcr_hybrid")
        np.testing.assert_allclose(t.bcr_hybrid[[0, 2]], 1 + benefit[[0, 2]] / (a + f)[[0, 2]], rtol=1e-12)
        np.testing.assert_allclose(metrics.bcr(benefit, a, f)[[0, 2]], t.bcr_hybrid[[0, 2]], rtol=1e-12)
        self.assertTrue(np.isnan(t.bcr_hybrid[1]))
        self.assertGreater(f[0], 0)                       # FOM is in the denominator, not only A
        self.assertLess(t.bcr_hybrid[0], 1 + benefit[0] / a[0])
        self.assertLess(t.bcr_hybrid[2], 1.0)            # negative benefit -> below break-even
        self.assertAlmostEqual(float(metrics.bcr(0.0, a[0], f[0])), 1.0)


class TestModel(unittest.TestCase):
    def test_standalone_psh(self):
        md = D["AT"]
        a = annual(model.solve(md, wind_mw=0.0, pv_mw=0.0), md)
        old = [11767.23, 16596.20, 48201.93, 109589.12, 71318.34, 96566.34]
        np.testing.assert_allclose(a.psh_arbitrage_profit, old, atol=500)

    def test_fixed_capacity_hybrid(self):
        md = D["ES"]
        a = annual(model.solve(md, wind_mw=2.0, pv_mw=3.0), md)
        old = [66817.45, -56011.40, 544904.02, 1025019.12, 359958.82, 159167.13]
        np.testing.assert_allclose(a.nab, old, atol=500)

    def test_grid_use_charge(self):
        md = D["AT"].select_years([2019])
        a = annual(model.solve(md, wind_mw=0.0, pv_mw=0.0, pump_charge=5.0), md, pump_charge=5.0)
        self.assertAlmostEqual(a.psh_arbitrage_profit[0], 3703.0, delta=100)

    def test_vre_only_design(self):
        md = D["AT"]
        d = model.solve(md, with_psh=False)
        self.assertAlmostEqual(d.wind_mw, 2.457057, places=5)
        self.assertAlmostEqual(d.pv_mw, 1.933794, places=5)
        self.assertAlmostEqual(annual(d, md).nab.mean(), 312949.47, delta=1.0)

    def test_hybrid_design_legacy_continuous_storage(self):
        md = D["AT"]
        d = model.solve(md, soc_link="continuous")
        self.assertAlmostEqual(d.wind_mw, 1.832460, delta=0.01)
        self.assertAlmostEqual(d.pv_mw, 3.719436, delta=0.01)
        self.assertAlmostEqual(annual(d, md).nab.mean(), 440274.36, delta=0.01 * 440274.36)


class TestRollingHorizon(unittest.TestCase):
    def test_window_model_matches_solve(self):
        """The reusable window model gives the same optimum as solve() with e_init/e_end (MIPGap 0)."""
        gap = config.GUROBI_PARAMS["MIPGap"]
        config.GUROBI_PARAMS["MIPGap"] = 0.0
        try:
            md, (w, s) = D["UK"], (2.3, 3.2)
            for hours, end in ((24, dict(e_end=3.0)), (48, dict(e_end=np.nan))):
                wm = model.WindowModel(hours, w, s)
                for day in (10, 200):
                    sl = slice(24 * day, 24 * day + hours)
                    sub = data.MarketData("UK", (2021,), md.wind[[2], sl], md.pv[[2], sl], md.price[[2], sl])
                    ref = model.solve(sub, wind_mw=w, pv_mw=s, e_init=3.0, threads=1, **end)
                    kw = {"e_end": 3.0} if hours == 24 else {"e_end_min": 0.0}
                    out = wm.solve(md.price[2, sl], md.wind[2, sl], md.pv[2, sl], 3.0, **kw)
                    self.assertAlmostEqual(out[-1], ref.objective, delta=1e-6 * max(1.0, abs(ref.objective)))
                wm.dispose()
        finally:
            config.GUROBI_PARAMS["MIPGap"] = gap

    def test_naive_forecast_rule(self):
        import pandas as pd
        from sensitivity.rolling_horizon import naive_forecast_source, year_dates
        avail = {d for y in config.YEARS for d in year_dates(y)}
        day = pd.Timestamp
        # Tue-Fri: latest known day; Sat/Sun/Mon: one week earlier.
        self.assertEqual(naive_forecast_source(day("2021-03-03"), day("2021-03-02"), avail), (day("2021-03-02"), "rule"))
        self.assertEqual(naive_forecast_source(day("2021-03-08"), day("2021-03-07"), avail), (day("2021-03-01"), "rule"))
        # D+1 that is a Saturday uses D - 6.
        self.assertEqual(naive_forecast_source(day("2021-03-06"), day("2021-03-04"), avail), (day("2021-02-27"), "rule"))
        # 29 February is missing: same weekday one week earlier.
        self.assertEqual(naive_forecast_source(day("2024-03-01"), day("2024-02-29"), avail),
                         (day("2024-02-22"), "week_earlier"))
        # Before 1 January 2019 nothing is known: actual prices.
        self.assertEqual(naive_forecast_source(day("2019-01-01"), day("2018-12-31"), avail), (None, "actual_prices"))


if __name__ == "__main__":
    unittest.main()
