"""Solve, check and tabulate the three system cases; used by run/ and sensitivity/ scripts.

Extra keyword arguments (**options: pump_mw, connection_mw, cap_max_mw, n_pumps, mip_gap, ...) go to model.solve.
"""
from core import config, metrics, model


def _annual(md, d, rename, pump_charge=0.0):
    model.check_dispatch(d, md.price)
    t = metrics.annual_table(d, md.price, md.years, pump_charge=pump_charge).rename(columns=rename)
    t.insert(0, "market", md.market)
    return t


def standalone(md, *, duration_h=config.PSH_DURATION_H, pump_charge=0.0, threads=None, **options):
    """Standalone PSH (no wind/PV); adds pi_psh and single-year be_psh."""
    d = model.solve(md, wind_mw=0.0, pv_mw=0.0, duration_h=duration_h, pump_charge=pump_charge, threads=threads,
                    **options)
    t = _annual(md, d, {"psh_arbitrage_profit": "pi_psh"}, pump_charge)
    t["be_psh"] = metrics.break_even_meur_per_mw(t.pi_psh)
    return t, d


def hybrid(md, wind_mw=None, pv_mw=None, *, duration_h=config.PSH_DURATION_H, soc_link="per_year", threads=None,
           **options):
    """Wind-PV-PSH on the shared connection; capacities optimised when not given."""
    d = model.solve(md, wind_mw=wind_mw, pv_mw=pv_mw, duration_h=duration_h, soc_link=soc_link, threads=threads,
                    **options)
    return _annual(md, d, {"nab": "nab_hybrid"}), d


def vre_only(md, wind_mw=None, pv_mw=None, *, threads=None, **options):
    """Wind-PV without PSH on the same 1 MW connection; capacities optimised when not given."""
    d = model.solve(md, wind_mw=wind_mw, pv_mw=pv_mw, with_psh=False, threads=threads, **options)
    return _annual(md, d, {"nab": "nab_vre_only"}), d


def add_incremental(annual_hybrid, pi_psh):
    """Add dNAB_h,y = NAB_h,y - pi_PSH,y; pi_psh is a DataFrame with market, year, pi_psh."""
    t = annual_hybrid.merge(pi_psh[["market", "year", "pi_psh"]], on=["market", "year"], how="left", validate="m:1")
    if t.pi_psh.isna().any():
        raise ValueError("Standalone PSH results missing for some market-years (run run/01 first)")
    t["dnab_hybrid"] = t.nab_hybrid - t.pi_psh
    return t


def refresh_bcr(step, benefit, bcr_col):
    """Recompute BCR in the saved summary parts of a result set (post-processing only) and return them."""
    from core import io
    return io.update_parts(step, "summary", lambda s: add_bcr(s, benefit, bcr_col))


def add_bcr(summary, benefit, bcr_col):
    """BCR = (mean annual net benefit + A(C) + FOM(C)) / (A(C) + FOM(C)) = added market revenue / (A + FOM).

    benefit is dnab_hybrid (hybrid) or nab_vre_only (wind-PV only); both already net A and FOM. NaN at
    A + FOM = 0; break-even is 1. benefit / I(C) is kept as an auxiliary column (not used in the main figures).
    """
    summary[bcr_col] = metrics.bcr(summary[benefit], summary.annualized_capex_vre, summary.fom_vre)
    summary[f"{benefit}_per_initial_capex"] = metrics.ratio(summary[benefit], summary.initial_capex_vre)
    return summary
