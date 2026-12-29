"""Out-of-sample capacity tests in chronological order, and the role of 2022.

chronological   capacities from 2019-2021 / 2019-2022 / 2019-2023, operated in the remaining years up to 2024
leave_one_year_out   earlier test, reported where its parts exist (--leave-one-out runs the missing ones)
without_2022    from run/01, 03, 04 with --years 2019 2020 2021 2023 2024 (run them first)
yearly G        G of each year from the published annual sheets, no solves
Both the hybrid and the wind-PV-only capacities use the training years only; the test years are dispatched with
perfect foresight within the year. pi_PSH is the published value.
Output: results/R2_c8_out_of_sample.xlsx
"""
import pandas as pd

import r2_common as r2
from core import cases, config, io

STEP = "R2_c8_out_of_sample"
TAG = "_y2019-2020-2021-2023-2024"
CHRONOLOGICAL = {f"train_2019-{y}_test_{y + 1}-2024" if y < 2023 else "train_2019-2023_test_2024":
                 (tuple(range(2019, y + 1)), tuple(range(y + 1, 2025))) for y in (2021, 2022, 2023)}
HOLDOUT = {f"holdout_{y}": (tuple(x for x in config.YEARS if x != y), (y,)) for y in config.YEARS}


def compute(md, case, extra, threads):
    train, test = md.select_years(extra[0]), md.select_years(extra[1])
    _, dh = cases.hybrid(train, threads=threads)
    _, dv = cases.vre_only(train, threads=threads)
    h, de = cases.hybrid(test, dh.wind_mw, dh.pv_mw, threads=threads)
    v, _ = cases.vre_only(test, dv.wind_mw, dv.pv_mw)
    a = h[["market", "year", "nab_hybrid"]].copy()
    a.insert(1, "fold", case)
    a["nab_vre_only"] = v.nab_vre_only
    a["wind_mw_hybrid"], a["pv_mw_hybrid"] = dh.wind_mw, dh.pv_mw
    a["wind_mw_vre_only"], a["pv_mw_vre_only"] = dv.wind_mw, dv.pv_mw
    a["curtailment_rate_hybrid"], a["curtailment_rate_vre_only"] = h.curtailment_rate, v.curtailment_rate
    rows = (r2.solver_row(md, case, "hybrid_design", dh, train.years) + r2.solver_row(md, case, "vre_only_design", dv, train.years)
            + r2.solver_row(md, case, "hybrid_test", de, test.years))
    return {"annual": a, "solver": pd.DataFrame(rows)}


def without_2022_change(t):
    """Capacities, NAB_h, NAB_v, dNAB_h and G without 2022 relative to the published six-year results."""
    a, b = (t[t.case == c].set_index("market") for c in ("base_six_years", "without_2022"))
    out, rows = pd.DataFrame({"market": a.index}), []
    for q in (*r2.CAPACITIES, "nab_hybrid_keur", "nab_vre_only_keur", "dnab_hybrid_keur", "G_keur"):
        six, five = a[q], b[q].reindex(a.index)
        pct = 100 * (five / six.where(six.abs() > 1e-6) - 1)
        out[f"{q}_six_years"], out[f"{q}_without_2022"], out[f"{q}_change_percent"] = six.values, five.values, pct.values
        rows.append({"quantity": q, "markets": int(pct.notna().sum()), "mean_six_years": six.mean(), "mean_without_2022": five.mean(),
                     "percent_change_of_mean": 100 * (five.mean() / six.mean() - 1), "mean_of_market_percent": pct.mean(),
                     "min_percent": pct.min(), "min_market": pct.idxmin(), "max_percent": pct.max(), "max_market": pct.idxmax()})
    return out, pd.DataFrame(rows)


def main():
    args = r2.parse(__doc__, lambda p: p.add_argument("--leave-one-out", action="store_true"))
    chrono = [(m, c, x) for m in args.markets for c, x in CHRONOLOGICAL.items()]
    holdout = [(m, c, x) for m in args.markets for c, x in HOLDOUT.items()]
    r2.run(STEP, compute, chrono + (holdout if args.leave_one_out else []), args)
    complete = all(io.is_done(STEP, "solver", f"{m}__{c}") for m, c, _ in holdout)
    if not complete:
        r2.log.warning("leave-one-year-out incomplete for the selected markets: left out of the workbook")
    tasks = chrono + (holdout if complete else [])
    published = r2.base_annual()
    published = published[published.market.isin(args.markets)]
    test = r2.collect(STEP, "annual", tasks).merge(published[["market", "year", "pi_psh"]], on=["market", "year"], validate="m:1")
    test.insert(1, "case", test.fold.where(test.fold.isin(list(CHRONOLOGICAL)), "leave_one_year_out"))
    out = [r2.by_market(published.assign(case="base_six_years")), r2.by_market(test)]

    path = config.RESULTS_DIR / f"04_vre_only_design{TAG}.xlsx"
    if path.exists():
        c = r2.base_annual(TAG)
        out.append(r2.by_market(c[c.market.isin(args.markets)].assign(case="without_2022")))
    else:
        r2.log.warning("%s missing: run run/01, 03, 04 without 2022 first", path.name)
    t = pd.concat(out, ignore_index=True)
    order = ["base_six_years", *CHRONOLOGICAL, "leave_one_year_out", "without_2022"]
    t = t.sort_values("case", key=lambda s: s.map(order.index), kind="stable")

    change, change_summary = without_2022_change(t)
    yearly = r2.by_market(published.assign(case=published.year)).rename(columns={"case": "year"})
    each = test[test.fold.isin(list(CHRONOLOGICAL))]
    each = r2.by_market(each.assign(case=each.fold + " | " + each.year.astype(str)))
    solver = r2.collect(STEP, "solver", tasks)
    r2.write(STEP, {"summary": r2.summarize(t), "by_market": t, "test_year_G_summary": r2.summarize(each), "test_year_G_by_market": each,
                    "without_2022_change": change_summary,
                    "without_2022_by_market": change, "yearly_G_summary": r2.summarize(yearly, "year"),
                    "yearly_G_by_market": yearly.pivot(index="market", columns="year", values="G_keur").reset_index(),
                    "yearly_terms": yearly, "test_years": test, "solver": solver}, [
        "Money in summary, by_market and yearly sheets: kEUR/yr; test_years sheet: EUR/yr.",
        "leave_one_year_out: the six test-year values are averaged per market before G; capacities shown are fold means.",
        "base_six_years and yearly G use the published 01, 03 and 04 annual sheets (six-year designs).",
        "The mean of yearly G differs from G of the averages because the max is taken in each year.",
        f"without_2022: design and evaluation on the other five years, from the *{TAG}.xlsx workbooks."])


if __name__ == "__main__":
    main()
