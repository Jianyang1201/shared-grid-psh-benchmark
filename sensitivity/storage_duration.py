"""Fig. 10: storage duration 4-12 h at fixed wind/PV capacity C_h* (the 8 h hybrid design of run/03).

Only the duration-dependent operating value is compared; PSH fixed O&M is excluded:
  a  M(d) = standalone PSH generation revenue - pumping cost                          (m_psh)
  b  V(d) = hybrid market revenue sum p*grid at C_h* - same-capacity wind-PV-only revenue
            (C_h* fixed, export min(available, 1 MW) when price >= 0)                (v_hybrid)
Both are reported relative to their 12 h value per market; the thresholds table counts the
markets reaching 80 % / 90 %. Diagnostic only (not plotted): dNAB_h(d) = NAB_h(d, C_h*) - pi_PSH(d).
The legacy gross-revenue panels of the old program are kept as legacy_a / legacy_b for comparison.
Energy capacity is d x 1 MW; storage restarts each year. Needs run/03.
Output: results/sensitivity_storage_duration.xlsx (annual, summary, thresholds, ratios, diagnostic).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd   # noqa: E402

from core import cases, cli, config, data, io   # noqa: E402

STEP = "sensitivity_storage_duration"
PANELS = {"m_psh": "a: M(d) standalone PSH margin", "v_hybrid": "b: V(d) hybrid minus wind-PV-only revenue",
          "legacy_a": "old a: standalone PSH gross generation revenue",
          "legacy_b": "old b: hybrid minus wind-PV-only gross export revenue"}


def relative_to_reference(summary, ref_h):
    """Per-market ratio of each panel value to its value at ref_h; NaN (and a warning) if the reference <= 0."""
    ref = summary[summary.duration_h == ref_h].set_index("market")[list(PANELS)]
    for col in PANELS:
        bad = ref.index[ref[col] <= 0].tolist()
        if bad:
            cli.log.warning("%s: %d h reference <= 0 in %s; ratios set to NaN", col, ref_h, bad)
    ref = ref.where(ref > 0)
    out = summary[["market", "duration_h"]].copy()
    for col in PANELS:
        out[f"{col}_ratio"] = summary[col].to_numpy() / summary.market.map(ref[col]).to_numpy()
    return out


def threshold_table(ratios):
    rows = []
    for d, g in ratios.groupby("duration_h"):
        for col, label in PANELS.items():
            r = g[f"{col}_ratio"]
            rows.append({"panel": col, "description": label, "duration_h": d, "markets": int(r.notna().sum()),
                         "n_ge_80pct": int((r >= 0.8).sum()), "n_ge_90pct": int((r >= 0.9).sum()),
                         "ratio_median": r.median(), "ratio_min": r.min(),
                         "market_min": g.market[r.idxmin()] if r.notna().any() else None, "ratio_max": r.max()})
    return pd.DataFrame(rows)


def main():
    args = cli.parse(__doc__, lambda p: p.add_argument("--design-step", default="03_hybrid_design"))
    design_step = args.design_step + args.tag
    step = STEP + args.design_step.removeprefix("03_hybrid_design") + args.tag
    durations = config.STORAGE_DURATIONS_H
    markets = data.load(args.years)
    designs = io.collect(design_step, "summary").set_index("market")

    def compute(market):
        md = markets[market]
        w, s = designs.loc[market, ["wind_mw", "pv_mw"]]
        ref, _ = cases.vre_only(md, w, s)
        rows = []
        for d in durations:
            sa, dsa = cases.standalone(md, duration_h=d, threads=args.threads)
            hy, dhy = cases.hybrid(md, w, s, duration_h=d, threads=args.threads)
            rows.append(pd.DataFrame({
                "market": market, "duration_h": d, "year": list(md.years), "wind_mw": w, "pv_mw": s,
                "m_psh": sa.psh_margin, "pi_psh": sa.pi_psh,
                "market_revenue_hybrid": hy.market_revenue, "market_revenue_vre_only": ref.market_revenue,
                "v_hybrid": hy.market_revenue - ref.market_revenue,
                "nab_hybrid": hy.nab_hybrid, "dnab_hybrid": hy.nab_hybrid - sa.pi_psh,
                "legacy_a": sa.psh_generation_revenue,
                "legacy_b": hy.gross_export_revenue - ref.gross_export_revenue,
                "psh_full_cycles_standalone": sa.psh_full_cycles, "psh_full_cycles_hybrid": hy.psh_full_cycles,
                "mip_gap_max": max(dsa.mip_gap, dhy.mip_gap), "runtime_s": dsa.runtime_s + dhy.runtime_s}))
        annual = pd.concat(rows, ignore_index=True)
        summary = annual.drop(columns="year").groupby(["market", "duration_h"], sort=False).mean().reset_index()
        summary["mip_gap_max"] = annual.groupby("duration_h", sort=False).mip_gap_max.max().to_numpy()
        summary["runtime_s"] = annual.groupby("duration_h", sort=False).runtime_s.first().to_numpy()
        return {"annual": annual.drop(columns=["mip_gap_max", "runtime_s"]), "summary": summary}

    cli.run_markets(step, args, compute, done_table="summary")

    summary = io.collect(step, "summary")
    ratios = relative_to_reference(summary, max(durations))
    thresholds = threshold_table(ratios)
    diagnostic = summary.groupby("duration_h").agg(
        markets=("market", "size"), dnab_hybrid_mean=("dnab_hybrid", "mean"), nab_hybrid_mean=("nab_hybrid", "mean"),
        pi_psh_mean=("pi_psh", "mean"), m_psh_mean=("m_psh", "mean"), v_hybrid_mean=("v_hybrid", "mean"),
        markets_dnab_positive=("dnab_hybrid", lambda x: int((x > 0).sum()))).reset_index()
    io.write_xlsx(config.RESULTS_DIR / f"{step}.xlsx", {
        "annual": io.collect(step, "annual"), "summary": summary, "ratios": ratios, "thresholds": thresholds,
        "diagnostic_dnab": diagnostic})
    at8 = thresholds[thresholds.duration_h == config.PSH_DURATION_H]
    cli.log.info("\n%s", at8.drop(columns="description").to_string(index=False))


if __name__ == "__main__":
    main()
