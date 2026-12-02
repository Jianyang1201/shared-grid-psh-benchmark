"""Shared command-line options, logging and the per-market run loop for run/ and sensitivity/ scripts."""
import argparse
import logging
import sys
import time

from core import config, io

log = logging.getLogger("psh_benchmark")


def parse(description, extra=None):
    """Parse --markets/--years/--threads/--overwrite (plus script-specific options) and set up logging."""
    p = argparse.ArgumentParser(description=description)
    p.add_argument("--markets", nargs="+", default=list(config.MARKETS), metavar="CODE",
                   help="market codes (default: all 28); 'rep' selects the 4 representative markets")
    p.add_argument("--years", nargs="+", type=int, default=list(config.YEARS))
    p.add_argument("--threads", type=int, default=None, help="Gurobi Threads (default: Gurobi's choice)")
    p.add_argument("--overwrite", action="store_true", help="recompute markets that already have results")
    p.add_argument("--export-only", action="store_true",
                   help="no optimisation: recompute derived columns (e.g. BCR) from the saved parts and re-export")
    if extra:
        extra(p)
    args = p.parse_args()
    if args.markets == ["rep"]:
        args.markets = list(config.REPRESENTATIVE_MARKETS)
    unknown = set(args.markets) - set(config.MARKETS)
    if unknown:
        p.error(f"unknown markets: {sorted(unknown)}")
    args.markets = [m for m in config.MARKETS if m in args.markets]
    # Results of non-default year sets go to separately tagged folders.
    args.tag = "" if tuple(args.years) == config.YEARS else "_y" + "-".join(map(str, args.years))
    logging.basicConfig(level=logging.INFO, stream=sys.stdout,
                        format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("gurobipy").setLevel(logging.WARNING)
    return args


def run_markets(step, args, compute, done_table):
    """Call compute(market) -> {table: DataFrame} for each selected market and save the parts.

    A market whose done_table part exists is skipped unless --overwrite. Parts are saved per
    market, so separate processes may run disjoint --markets in parallel. With --export-only nothing is solved.
    """
    if getattr(args, "export_only", False):
        log.info("%s: --export-only, no optimisation; re-exporting saved parts", step)
        return
    for market in args.markets:
        if io.is_done(step, done_table, market) and not args.overwrite:
            log.info("%s %s: already done, skipped", step, market)
            continue
        t0 = time.perf_counter()
        io.save_part(step, market, compute(market))
        log.info("%s %s: finished in %.0f s", step, market, time.perf_counter() - t0)
