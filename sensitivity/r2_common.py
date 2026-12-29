"""Shared helpers of the second-revision (R2) calculations: base values, task pool, G and its summary.

G = NAB_h - max(pi_PSH, NAB_v), with each term averaged over the evaluation years before the max.
All R2 outputs are new files (results/R2_*); the published results are only read.
"""
import argparse
import logging
import multiprocessing as mp
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd   # noqa: E402

from core import config, data, io, metrics   # noqa: E402

log = logging.getLogger("R2")
TERMS = ["pi_psh", "nab_hybrid", "nab_vre_only"]
DESIGNS = ("hybrid", "vre_only")
CAPACITIES = ["wind_mw_hybrid", "pv_mw_hybrid", "wind_mw_vre_only", "pv_mw_vre_only"]
NEAR_ZERO = 100.0          # EUR/yr; |G| below this is within solver tolerance and listed separately
_DATA = None


def base(step, sheet):
    """Published result sheet (read only)."""
    return pd.read_excel(config.RESULTS_DIR / f"{step}.xlsx", sheet_name=sheet)


def base_annual(tag=""):
    """Annual terms, capacities and curtailment of the run/01, 03, 04 results, one row per market and year."""
    out = base("01_standalone_psh" + tag, "annual")[["market", "year", "pi_psh"]]
    for step, value, name in (("03_hybrid_design", "nab_hybrid", "hybrid"), ("04_vre_only_design", "nab_vre_only", "vre_only")):
        t = base(step + tag, "annual")[["market", "year", value, "wind_mw", "pv_mw", "curtailment_rate"]]
        t = t.rename(columns={c: f"{c}_{name}" for c in ("wind_mw", "pv_mw", "curtailment_rate")})
        out = out.merge(t, on=["market", "year"], validate="1:1")
    return out


def parse(description, extra=None):
    p = argparse.ArgumentParser(description=description)
    p.add_argument("--markets", nargs="+", default=list(config.MARKETS), choices=config.MARKETS, metavar="CODE")
    p.add_argument("--processes", type=int, default=6)
    p.add_argument("--threads", type=int, default=2, help="Gurobi threads per process")
    p.add_argument("--overwrite", action="store_true", help="recompute R2 parts that already exist")
    if extra:
        extra(p)
    args = p.parse_args()
    args.markets = [m for m in config.MARKETS if m in args.markets]
    logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("gurobipy").setLevel(logging.WARNING)
    return args


def _init():
    global _DATA
    _DATA = data.load()


def _work(job):
    step, fn, market, case, extra, threads = job
    t0 = time.perf_counter()
    try:
        tables = fn(_DATA[market], case, extra, threads)
    except Exception as error:                               # report it, let the other tasks finish
        return market, case, time.perf_counter() - t0, f"{type(error).__name__}: {error}"
    wall = time.perf_counter() - t0
    tables["solver"]["task_wall_s"] = wall
    io.save_part(step, f"{market}__{case}", tables)          # "solver" is written last and marks the task as done
    return market, case, wall, ""


def run(step, fn, tasks, args):
    """Run fn(market_data, case, extra, threads) -> {..., "solver": df} for (market, case, extra) tasks in parallel.

    Each task is saved separately, so an interrupted run resumes with the missing tasks.
    """
    jobs = [(step, fn, m, c, x, args.threads) for m, c, x in tasks
            if args.overwrite or not io.is_done(step, "solver", f"{m}__{c}")]
    log.info("%s: %d tasks to run, %d already done", step, len(jobs), len(tasks) - len(jobs))
    if not jobs:
        return
    data.load()                                              # build the cache once before the workers start
    t0, failed = time.perf_counter(), []
    with mp.Pool(min(args.processes, len(jobs)), initializer=_init) as pool:
        for i, (m, c, wall, error) in enumerate(pool.imap_unordered(_work, jobs), 1):
            log.info("[%d/%d] %s %s %.0f s (elapsed %.0f s) %s", i, len(jobs), m, c, wall, time.perf_counter() - t0, error)
            if error:
                failed.append(f"{m} {c}: {error}")
    if failed:                                               # no averages over an incomplete set of tasks
        raise SystemExit("FAILED TASKS, workbook not written:\n" + "\n".join(failed))


def collect(step, table, tasks):
    return io.collect(step, table, [f"{m}__{c}" for m, c, *_ in tasks])


def solver_row(md, case, problem, d, years):
    """Status and achieved gap of one solve; fixed-capacity solves have one model (one gap) per year."""
    gaps = d.gaps if len(d.gaps) == len(years) else (d.mip_gap,)
    labels = years if len(gaps) == len(years) else ["-".join(map(str, years))]
    return [{"market": md.market, "case": case, "problem": problem, "years": str(y), "status": d.status,
             "mip_gap": g, "solve_runtime_s": d.runtime_s} for y, g in zip(labels, gaps)]


def add_energy(annual):
    """Available and curtailed wind/PV energy (MWh) from capacities, capacity factors and annual curtailment rates."""
    sums = pd.DataFrame([(m, y, md.wind[i].sum(), md.pv[i].sum()) for m, md in data.load().items()
                         for i, y in enumerate(md.years)], columns=["market", "year", "wind_cf_h", "pv_cf_h"])
    t = annual.merge(sums, on=["market", "year"], validate="m:1")
    for name in DESIGNS:
        available = t[f"wind_mw_{name}"] * t.wind_cf_h + t[f"pv_mw_{name}"] * t.pv_cf_h
        rate = t[f"curtailment_rate_{name}"]
        if (rate.isna() & (available > 0)).any():
            raise ValueError(f"missing curtailment rate ({name})")
        t[f"available_mwh_{name}"], t[f"curtailed_mwh_{name}"] = available, rate.fillna(0.0) * available
    return t.drop(columns=["wind_cf_h", "pv_cf_h"])


def by_market(annual, extra=()):
    """Average over years first, then dNAB_h and G; money in kEUR/yr. extra: further columns to average.

    Curtailment rate = total curtailed / total available energy over the years (NaN at zero capacity).
    """
    energy = [f"{k}_mwh_{n}" for n in DESIGNS for k in ("available", "curtailed")]
    t = add_energy(annual).groupby(["case", "market"], sort=False, as_index=False)[[*TERMS, *CAPACITIES, *extra, *energy]].mean()
    for n in DESIGNS:
        t[f"curtailment_rate_{n}"] = metrics.ratio(t[f"curtailed_mwh_{n}"], t[f"available_mwh_{n}"])
    return add_gain(t.drop(columns=energy))


def add_gain(t):
    t = t.copy()
    t["dnab_hybrid"] = t.nab_hybrid - t.pi_psh
    t["best_alternative"] = t[["pi_psh", "nab_vre_only"]].max(axis=1)
    t["best_alternative_case"] = t.pi_psh.ge(t.nab_vre_only).map({True: "pi_PSH", False: "NAB_v"})
    t["G"] = t.nab_hybrid - t.best_alternative
    money = [*TERMS, "dnab_hybrid", "best_alternative", "G"]
    t[money] /= 1e3
    return t.rename(columns={c: f"{c}_keur" for c in money})


def summarize(t, by="case"):
    """Simple mean, minimum, maximum of G and number of markets with G > 0.1 kEUR/yr (above solver tolerance)."""
    rows = []
    for case, g in t.groupby(by, sort=False):
        v = g.set_index("market").G_keur
        rows.append({by: case, "markets": len(g), "mean_G_keur": v.mean(), "min_G_keur": v.min(), "min_market": v.idxmin(),
                     "max_G_keur": v.max(), "max_market": v.idxmax(),
                     "markets_G_above_0.1_keur": int((v > NEAR_ZERO / 1e3).sum()),
                     "markets_abs_G_below_0.1_keur": int((v.abs() < NEAR_ZERO / 1e3).sum()),
                     "markets_G_at_most_0.1_keur": " ".join(v.index[v <= NEAR_ZERO / 1e3]),
                     "mean_dnab_hybrid_keur": g.dnab_hybrid_keur.mean(), "mean_nab_hybrid_keur": g.nab_hybrid_keur.mean(),
                     "mean_pi_psh_keur": g.pi_psh_keur.mean(), "mean_nab_vre_only_keur": g.nab_vre_only_keur.mean(),
                     **{f"mean_{k}": g[k].mean() for k in [*CAPACITIES, *(f"curtailment_rate_{n}" for n in DESIGNS)]}})
    return pd.DataFrame(rows)


def write(name, sheets, notes):
    path = config.RESULTS_DIR / f"{name}.xlsx"
    assert path.name.startswith("R2_")                       # never touch the published workbooks
    io.write_xlsx(path, {**sheets, "notes": pd.DataFrame({"note": notes})})
    log.info("wrote %s\n%s", path, sheets["summary"].iloc[:, :8].round(2).to_string(index=False))
