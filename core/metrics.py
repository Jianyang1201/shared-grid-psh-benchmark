"""Cost annuities, economic indicators and operating indicators.

Notation (see docs/figures.md): C = (P_w, P_pv) in MW.
  A(C)  = CRF_w*c_w*P_w + CRF_pv*c_pv*P_pv     annualised wind/PV capital cost (no O&M)
  I(C)  = c_w*P_w + c_pv*P_pv                  initial wind/PV investment
  pi_PSH,y = PSH generation revenue - pumping cost - PSH fixed O&M     (standalone dispatch)
  BE    = mean_y(pi_PSH,y) / CRF_PSH
  NAB_h,y(C) = market revenue - A(C) - wind/PV fixed O&M - PSH fixed O&M
  dNAB_h,y   = NAB_h,y(C) - pi_PSH,y            (same market and year)
  NAB_v,y(C) = market revenue - A(C) - wind/PV fixed O&M   (no PSH, same 1 MW connection)
  BCR = (B + A(C) + FOM(C)) / (A(C) + FOM(C)) = 1 + B / (A(C) + FOM(C)),  FOM(C) = wind/PV fixed O&M,
        B = mean_y dNAB_h,y at C_h* (BCR_h) or mean_y NAB_v,y at C_v* (BCR_v); NaN when A + FOM = 0.
        Since NAB already nets A and FOM, B + A + FOM is the added market revenue (net of PSH costs for the
        hybrid: hybrid market revenue - PSH fixed O&M - pi_PSH), so BCR = added market revenue / (A + FOM).
        Break-even is BCR = 1; cross-market means are simple means of market ratios.
  Under the assumption that the representative year (2019-2024 mean) repeats unchanged over the asset life,
  A(C) is the annuity of the investment and A + FOM the annuity of the cost present value, so BCR equals the
  present value of lifetime benefits / present value of lifetime costs, and BCR > 1 <=> NPV > 0.
BCR uses annualised costs so that unequal wind (27 yr) and PV (35 yr) lifetimes need no
salvage assumption. dNAB / I is reported alongside as an auxiliary column (not used in the main figures).
"""
import numpy as np
import pandas as pd

from core import config


def crf(rate, life):
    """Capital recovery factor."""
    if rate == 0:
        return 1.0 / life
    return rate * (1 + rate) ** life / ((1 + rate) ** life - 1)


ANN_WIND = config.CAPEX_WIND * crf(config.DISCOUNT_RATE, config.LIFE_WIND)   # EUR/MW/yr
ANN_PV = config.CAPEX_PV * crf(config.DISCOUNT_RATE, config.LIFE_PV)
CRF_PSH = crf(config.DISCOUNT_RATE, config.LIFE_PSH)


def annualized_capex_vre(wind_mw, pv_mw):
    return ANN_WIND * wind_mw + ANN_PV * pv_mw


def initial_capex_vre(wind_mw, pv_mw):
    return config.CAPEX_WIND * wind_mw + config.CAPEX_PV * pv_mw


def fom_vre(wind_mw, pv_mw):
    return config.FOM_WIND * wind_mw + config.FOM_PV * pv_mw


def bcr(benefit, annualized_capex, fom):
    """Standard benefit-cost ratio (benefit + A + FOM) / (A + FOM); benefit already nets A and FOM. NaN at A + FOM = 0."""
    cost = np.asarray(annualized_capex, float) + np.asarray(fom, float)
    return ratio(np.asarray(benefit, float) + cost, cost)


def break_even_meur_per_mw(pi_psh):
    """Initial PSH investment recovered by a constant annual profit pi_psh over the PSH lifetime."""
    return pi_psh / CRF_PSH / config.PSH_GEN_MW / 1e6


def ratio(numerator, denominator):
    """numerator / denominator, NaN where the denominator is zero (e.g. zero capacity)."""
    numerator, denominator = np.asarray(numerator, float), np.asarray(denominator, float)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(np.abs(denominator) > 1e-9, numerator / denominator, np.nan)
    return out if out.ndim else float(out)


def daily_spread(price, method="max_min"):
    """Mean daily price spread of a 1-D hourly series: max-min or mean(top 4)-mean(bottom 4)."""
    days = np.sort(price.reshape(-1, 24), axis=1)
    if method == "max_min":
        return float(np.mean(days[:, -1] - days[:, 0]))
    if method == "top4_bottom4":
        return float(np.mean(days[:, -4:].mean(axis=1) - days[:, :4].mean(axis=1)))
    raise ValueError(method)


def annual_table(d, price, years, pump_charge=0.0):
    """One row per year with energy, revenue and economic quantities of a Dispatch."""
    dt = config.DT_H
    grid = d.grid
    export, imp = np.maximum(grid, 0.0), np.maximum(-grid, 0.0)
    s = lambda a: a.sum(axis=1) * dt                         # noqa: E731  annual energy
    v = lambda a: (price * a).sum(axis=1) * dt               # noqa: E731  annual value
    t = pd.DataFrame({"year": list(years)})
    t["wind_mw"], t["pv_mw"] = d.wind_mw, d.pv_mw
    t["available_vre_mwh"] = s(d.available)
    t["curtailment_mwh"] = s(d.curtailment)
    t["curtailment_rate"] = ratio(t.curtailment_mwh, t.available_vre_mwh)
    t["export_mwh"], t["import_mwh"] = s(export), s(imp)
    t["market_revenue"] = v(grid)
    t["gross_export_revenue"] = v(export)
    t["export_capture_price"] = ratio(t.gross_export_revenue, t.export_mwh)
    t["annualized_capex_vre"] = annualized_capex_vre(d.wind_mw, d.pv_mw)
    t["initial_capex_vre"] = initial_capex_vre(d.wind_mw, d.pv_mw)
    t["fom_vre"] = fom_vre(d.wind_mw, d.pv_mw)
    t["nab"] = t.market_revenue - t.annualized_capex_vre - t.fom_vre
    if d.with_psh:
        t["psh_generation_mwh"], t["psh_pumping_mwh"] = s(d.pg), s(d.pp)
        t["psh_generation_revenue"], t["psh_pumping_cost"] = v(d.pg), v(d.pp)
        t["psh_margin"] = t.psh_generation_revenue - t.psh_pumping_cost
        t["grid_use_charge_cost"] = pump_charge * t.psh_pumping_mwh
        t["psh_arbitrage_profit"] = t.psh_margin - t.grid_use_charge_cost - config.FOM_PSH * config.PSH_GEN_MW
        t["nab"] -= t.grid_use_charge_cost + config.FOM_PSH * config.PSH_GEN_MW
        t["psh_generation_price"] = ratio(t.psh_generation_revenue, t.psh_generation_mwh)
        t["psh_pumping_price"] = ratio(t.psh_pumping_cost, t.psh_pumping_mwh)
        t["psh_captured_spread"] = ratio(t.psh_margin, t.psh_generation_mwh)   # efficiency-adjusted
        t["psh_full_cycles"] = t.psh_generation_mwh / (config.PSH_GEN_MW * d.duration_h)
    t["mean_price"] = price.mean(axis=1)
    t["daily_spread_max_min"] = [daily_spread(p) for p in price]
    return t


# Ratios recomputed from multi-year totals in summaries (energy-weighted, not means of annual ratios).
WEIGHTED_RATIOS = {
    "curtailment_rate": ("curtailment_mwh", "available_vre_mwh"),
    "export_capture_price": ("gross_export_revenue", "export_mwh"),
    "psh_generation_price": ("psh_generation_revenue", "psh_generation_mwh"),
    "psh_pumping_price": ("psh_pumping_cost", "psh_pumping_mwh"),
    "psh_captured_spread": ("psh_margin", "psh_generation_mwh"),
}


def summarize(annual, by="market"):
    """Average annual table per group: means of annual amounts, weighted ratios from totals."""
    out = annual.drop(columns="year").groupby(by, sort=False).mean(numeric_only=True)
    for col, (num, den) in WEIGHTED_RATIOS.items():
        if col in out:
            out[col] = ratio(out[num], out[den])
    return out.reset_index()


def pumping_sources(d, reference_curtailment):
    """Annual pumping-source shares under a hybrid dispatch.

    grid = observed grid import; renewable = pumping - grid import;
    otherwise curtailed = min(renewable, same-hour curtailment of the same-capacity reference);
    otherwise exportable = renewable - otherwise curtailed. Shares of annual pumping energy.
    """
    grid = np.minimum(np.maximum(-d.grid, 0.0), d.pp)
    renewable = d.pp - grid
    curtailed = np.minimum(renewable, reference_curtailment)
    pump = d.pp.sum(axis=1)
    return pd.DataFrame({
        "pumping_mwh": pump * config.DT_H,
        "share_grid": ratio(grid.sum(axis=1), pump),
        "share_otherwise_curtailed": ratio(curtailed.sum(axis=1), pump),
        "share_otherwise_exportable": ratio((renewable - curtailed).sum(axis=1), pump)})


def price_bin_means(price, pg, pp, n_bins=20):
    """Mean PSH generation/pumping in within-year price-percentile bins (right-closed, tied prices share average rank)."""
    rows = []
    for y in range(price.shape[0]):
        pct = pd.Series(price[y]).rank(method="average", pct=True).to_numpy() * 100
        b = np.clip(np.ceil(pct / (100 / n_bins)).astype(int) - 1, 0, n_bins - 1)
        frame = pd.DataFrame({"year_index": y, "price_bin": b, "generation_mw": pg[y], "pumping_mw": pp[y]})
        rows.append(frame.groupby(["year_index", "price_bin"], as_index=False).mean())
    return pd.concat(rows, ignore_index=True)


CURTAILMENT_BIN_EDGES = (0.0, 0.1, 0.2, 0.4, 0.6, 0.8, 1.0)
CURTAILMENT_BIN_LABELS = ("0", "(0, 0.1]", "(0.1, 0.2]", "(0.2, 0.4]", "(0.4, 0.6]", "(0.6, 0.8]", "(0.8, 1.0]", ">1.0")


def curtailment_bin_means(reference_curtailment, pp):
    """Mean pumping conditioned on would-be curtailment of the reference case (0 is its own bin; last bin open)."""
    rows = []
    for y in range(pp.shape[0]):
        x = reference_curtailment[y]
        b = np.searchsorted(CURTAILMENT_BIN_EDGES, x, side="left")
        frame = pd.DataFrame({"year_index": y, "curtailment_bin": b, "would_be_curtailment_mw": x, "pumping_mw": pp[y]})
        g = frame.groupby(["year_index", "curtailment_bin"])
        rows.append(g.mean().assign(n_hours=g.size()).reset_index())
    return pd.concat(rows, ignore_index=True)


def _mean_iqr(values, prefix):
    return {f"{prefix}_mean_mw": values.mean(), f"{prefix}_q25_mw": values.quantile(.25),
            f"{prefix}_q75_mw": values.quantile(.75)}


def price_bin_summary(price_bins, n_bins=20):
    """Equal-weight mean and 25-75 % range across market-years of the per-market-year price-bin means."""
    rows = []
    for b, g in price_bins.groupby("price_bin", sort=True):
        width = 100 / n_bins
        rows.append({"price_bin": int(b), "percentile_midpoint": b * width + width / 2, "n_market_years": len(g),
                     **_mean_iqr(g.generation_mw, "generation"), **_mean_iqr(g.pumping_mw, "pumping")})
    return pd.DataFrame(rows)


def curtailment_bin_summary(curtailment_bins):
    """Equal-weight mean and 25-75 % range across the market-years that have hours in each would-be-curtailment bin."""
    rows = []
    for b, g in curtailment_bins[curtailment_bins.n_hours > 0].groupby("curtailment_bin", sort=True):
        rows.append({"curtailment_bin": int(b), "label": CURTAILMENT_BIN_LABELS[b], "n_market_years": len(g),
                     "n_hours": int(g.n_hours.sum()), **_mean_iqr(g.pumping_mw, "pumping")})
    return pd.DataFrame(rows)
