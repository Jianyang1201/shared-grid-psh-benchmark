"""One dispatch/capacity model for every case in the study.

Cases are selected by arguments, never by separate model code:
  hybrid design          solve(md)                               wind/PV capacities are variables
  hybrid fixed capacity  solve(md, wind_mw=w, pv_mw=s)
  standalone PSH         solve(md, wind_mw=0, pv_mw=0)
  wind-PV-only design    solve(md, with_psh=False)               LP; dispatch re-evaluated by the rule below
  same-capacity reference / wind-PV-only at fixed capacity
                         solve(md, wind_mw=w, pv_mw=s, with_psh=False)   no solver needed
Optional plant and solver settings (defaults reproduce the base case):
  pump_mw, connection_mw, cap_max_mw   pumping capacity, export and import limit, wind/PV capacity bound
  n_pumps=N                            N identical fixed-speed pumps: pumping is k/N * pump_mw, k = 0..N
  total_vre_mw                         fixed wind + PV capacity in a design run (only the mix is optimised)
  extra_vre_cost=(w, s)                additional annual cost of wind and PV in the design objective, EUR/MW/yr
  mip_gap, time_limit, accept_gap      solver overrides; accept_gap keeps an incumbent above the target gap
Arrays are (n_years, T); T may be any window length, and e_init/e_end set the storage
boundary, so a rolling-horizon scheme can call the same function window by window.
"""
from dataclasses import dataclass
import time

import gurobipy as gp
import numpy as np
from gurobipy import GRB

from core import config
from core.metrics import ANN_PV, ANN_WIND


@dataclass
class Dispatch:
    """Hourly solution, arrays of shape (n_years, T) in MW (soc in MWh at the start of each hour)."""
    wind_mw: float
    pv_mw: float
    with_psh: bool
    duration_h: float
    available: np.ndarray
    vre_used: np.ndarray
    pg: np.ndarray
    pp: np.ndarray
    soc: np.ndarray
    status: str = "analytic"
    mip_gap: float = 0.0
    runtime_s: float = 0.0
    objective: float = np.nan
    pump_mw: float = config.PSH_PUMP_MW
    export_mw: float = config.GRID_EXPORT_MW
    import_mw: float = config.GRID_IMPORT_MW
    n_pumps: int | None = None
    gaps: tuple = ()          # MIP gap of each separately solved model (one per year at fixed capacity)

    @property
    def grid(self):
        """Net injection at the shared connection (export > 0, import < 0)."""
        return self.vre_used + self.pg - self.pp

    @property
    def curtailment(self):
        return self.available - self.vre_used


def check_dispatch(d, price, tol=1e-5):
    """Verify physical limits and energy balances of a Dispatch; raises ValueError on violation.

    tol (MW / MWh) is above Gurobi's feasibility tolerance (solutions may exceed bounds by ~3e-6).
    """
    errors = []
    if (d.vre_used < -tol).any() or (d.vre_used > d.available + tol).any():
        errors.append("renewable use outside [0, available]")
    if (d.grid > d.export_mw + tol).any() or (d.grid < -d.import_mw - tol).any():
        errors.append("grid exchange outside connection limits")
    if not d.with_psh:
        if (d.grid < -tol).any() or (np.abs(d.vre_used[price < 0]) > tol).any():
            errors.append("wind-PV-only imports power or exports at negative prices")
    else:
        e_max = config.PSH_GEN_MW * d.duration_h
        if (np.minimum(d.pg, d.pp) > tol).any():
            errors.append("simultaneous pumping and generation")
        if (d.pp > d.pump_mw + tol).any() or (d.pg > config.PSH_GEN_MW + tol).any():
            errors.append("pumping or generation above capacity")
        if d.n_pumps:
            units = d.pp * d.n_pumps / d.pump_mw
            if np.abs(units - np.round(units)).max() > 1e-4:
                errors.append("pumping not a whole number of fixed-speed pumps")
        if (d.soc < -tol).any() or (d.soc > e_max + tol).any():
            errors.append("storage level outside [0, E_max]")
        balance = d.soc[:, 1:] - d.soc[:, :-1] - config.DT_H * (config.PSH_ETA_RT * d.pp[:, :-1] - d.pg[:, :-1])
        if np.abs(balance).max() > tol:
            errors.append(f"storage balance error {np.abs(balance).max():.3g} MWh")
    if errors:
        raise ValueError("; ".join(errors))


def vre_only_dispatch(available, price, export_mw=config.GRID_EXPORT_MW):
    """Wind-PV-only operating rule: export min(available, export_mw) when price >= 0, else curtail all."""
    return np.where(price >= 0, np.minimum(available, export_mw), 0.0)


def solve(md, *, wind_mw=None, pv_mw=None, with_psh=True, duration_h=config.PSH_DURATION_H,
          pump_charge=0.0, soc_link="per_year", e_init=None, e_end=None, threads=None,
          pump_mw=None, connection_mw=None, cap_max_mw=None, n_pumps=None,
          total_vre_mw=None, extra_vre_cost=(0.0, 0.0), mip_gap=None, time_limit=None, accept_gap=False):
    """Solve one market over md.years.

    soc_link: "per_year" restarts storage each year at e_init and ends it at e_end (default
    E_max, E_max); "continuous" runs one trajectory over all years (legacy Joint6Y_ContCap).
    e_end = np.nan leaves the end state free. pump_charge (EUR/MWh) applies to pumping energy.
    With fixed capacities and per-year storage each year is a separate model, so the MIP gap
    applies per year as in the original programs.
    pump_mw, connection_mw (export and import limit) and cap_max_mw default to core.config; n_pumps=None is
    continuous pumping. mip_gap and time_limit override config.GUROBI_PARAMS; accept_gap=True returns the
    incumbent at the time limit (status "Gap not reached") instead of raising.
    """
    pump_mw = config.PSH_PUMP_MW if pump_mw is None else pump_mw
    export_mw = config.GRID_EXPORT_MW if connection_mw is None else connection_mw
    import_mw = config.GRID_IMPORT_MW if connection_mw is None else connection_mw
    cap_max_mw = config.CAP_MAX_MW if cap_max_mw is None else cap_max_mw
    fixed = wind_mw is not None and pv_mw is not None
    if fixed and total_vre_mw is not None:
        raise ValueError("total_vre_mw applies to design runs only")
    if (wind_mw is None) != (pv_mw is None):
        raise ValueError("Give both wind_mw and pv_mw, or neither")
    if soc_link not in ("per_year", "continuous"):
        raise ValueError(f"Unknown soc_link {soc_link!r}")

    if fixed and not with_psh:
        available = wind_mw * md.wind + pv_mw * md.pv
        zeros = np.zeros_like(available)
        return Dispatch(wind_mw, pv_mw, False, 0.0, available, vre_only_dispatch(available, md.price, export_mw),
                        zeros, zeros, zeros, pump_mw=pump_mw, export_mw=export_mw, import_mw=import_mw)

    kw = dict(with_psh=with_psh, duration_h=duration_h, pump_charge=pump_charge,
              e_init=e_init, e_end=e_end, threads=threads, n_years=len(md.years),
              pump_mw=pump_mw, export_mw=export_mw, import_mw=import_mw, cap_max_mw=cap_max_mw,
              n_pumps=n_pumps, total_vre_mw=total_vre_mw, extra_vre_cost=extra_vre_cost,
              mip_gap=mip_gap, time_limit=time_limit, accept_gap=accept_gap)
    if fixed and soc_link == "per_year":
        parts = [_solve_blocks(md.wind[[y]], md.pv[[y]], md.price[[y]], wind_mw, pv_mw, **{**kw, "n_years": 1})
                 for y in range(len(md.years))]
        out = parts[0]
        for name in ("available", "vre_used", "pg", "pp", "soc"):
            setattr(out, name, np.vstack([getattr(p, name) for p in parts]))
        out.mip_gap = max(p.mip_gap for p in parts)
        out.gaps = tuple(p.mip_gap for p in parts)
        out.runtime_s = sum(p.runtime_s for p in parts)
        out.objective = sum(p.objective for p in parts)
        statuses = {p.status for p in parts}
        out.status = next((s for s in ("Gap not reached", "Within gap") if s in statuses), "Optimal")
        return out

    shape = md.price.shape
    blocks = (lambda a: a) if soc_link == "per_year" else (lambda a: a.reshape(1, -1))
    out = _solve_blocks(blocks(md.wind), blocks(md.pv), blocks(md.price), wind_mw, pv_mw, **kw)
    for name in ("available", "vre_used", "pg", "pp", "soc"):
        setattr(out, name, getattr(out, name).reshape(shape))
    if not with_psh:   # LP gives the capacities; hourly operation follows the stated rule
        out.vre_used = vre_only_dispatch(out.available, md.price, export_mw)
    return out


class WindowModel:
    """Reusable PSH (+ fixed wind/PV) model over one window of L hours, for rolling-horizon dispatch.

    Same formulation as _solve_blocks with fixed capacities and with_psh=True (one storage block),
    but built once: each call to solve() only updates the objective prices, the available wind/PV
    output and the storage boundary, so day-by-day windows do not rebuild the model.
    End condition: e_end=<value> fixes the final storage level; e_end=None with e_end_min=<value>
    requires final level >= e_end_min (upper bound E_max).
    """

    def __init__(self, hours, wind_mw, pv_mw, duration_h=config.PSH_DURATION_H, threads=1):
        dt = config.DT_H
        self.hours, self.wind_mw, self.pv_mw, self.duration_h = hours, wind_mw, pv_mw, duration_h
        self.e_max = config.PSH_GEN_MW * duration_h
        m = self.m = gp.Model()
        for key, value in config.GUROBI_PARAMS.items():
            m.setParam(key, value)
        m.setParam("Threads", threads)
        self.used = m.addMVar(hours)
        self.pg = m.addMVar(hours, ub=config.PSH_GEN_MW)
        self.pp = m.addMVar(hours, ub=config.PSH_PUMP_MW)
        z = m.addMVar(hours, vtype=GRB.BINARY)            # 1 = generating, 0 = pumping
        self.soc = m.addMVar(hours + 1, ub=self.e_max)
        m.addConstr(self.pg <= config.PSH_GEN_MW * z)
        m.addConstr(self.pp <= config.PSH_PUMP_MW * (1 - z))
        m.addConstr(self.soc[1:] == self.soc[:-1] + config.PSH_ETA_RT * dt * self.pp - dt * self.pg)
        grid = self.used + self.pg - self.pp
        m.addConstr(grid >= -config.GRID_IMPORT_MW)
        m.addConstr(grid <= config.GRID_EXPORT_MW)
        m.ModelSense = GRB.MAXIMIZE

    def solve(self, price, wind_cf, pv_cf, e_init, e_end=None, e_end_min=None):
        """Optimise one window; returns (available, used, pg, pp, soc[0..L]) as arrays and the MIP gap."""
        dt, pen = config.DT_H, config.THROUGHPUT_PENALTY * config.DT_H
        available = self.wind_mw * wind_cf + self.pv_mw * pv_cf
        self.used.ub = available
        self.used.Obj = dt * price
        self.pg.Obj = dt * price - pen
        self.pp.Obj = -dt * price - pen
        first, last = self.soc[0], self.soc[self.hours]
        first.lb = first.ub = e_init
        if e_end is not None:
            last.lb = last.ub = e_end
        else:
            last.lb, last.ub = e_end_min, self.e_max
        self.m.optimize()
        gap = self.m.MIPGap if self.m.SolCount else np.inf
        if self.m.SolCount == 0 or (self.m.Status != GRB.OPTIMAL and gap > config.GUROBI_PARAMS["MIPGap"]):
            raise RuntimeError(f"Gurobi status {self.m.Status}, solutions {self.m.SolCount}, gap {gap:.4g}")
        return available, self.used.X, self.pg.X, self.pp.X, self.soc.X, gap, self.m.ObjVal

    def dispose(self):
        self.m.dispose()


def _solve_blocks(wind_cf, pv_cf, price, wind_mw, pv_mw, *, with_psh, duration_h, pump_charge,
                  e_init, e_end, threads, n_years, pump_mw, export_mw, import_mw, cap_max_mw,
                  n_pumps, total_vre_mw, extra_vre_cost, mip_gap, time_limit, accept_gap):
    """Build and solve one Gurobi model over independent storage blocks of shape (B, L)."""
    dt = config.DT_H
    m = gp.Model()
    params = dict(config.GUROBI_PARAMS)
    if mip_gap is not None:
        params["MIPGap"] = mip_gap
    if time_limit is not None:
        params["TimeLimit"] = time_limit
    for key, value in params.items():
        m.setParam(key, value)
    if threads:
        m.setParam("Threads", threads)

    if wind_mw is None:
        cap = m.addMVar(2, ub=cap_max_mw)
        available = wind_cf * cap[0] + pv_cf * cap[1]
        used = m.addMVar(price.shape)
        m.addConstr(used <= available)
        capacity_cost = n_years * ((ANN_WIND + config.FOM_WIND) * cap[0] + (ANN_PV + config.FOM_PV) * cap[1])
        if any(extra_vre_cost):
            capacity_cost = capacity_cost + n_years * (extra_vre_cost[0] * cap[0] + extra_vre_cost[1] * cap[1])
        if total_vre_mw is not None:
            m.addConstr(cap[0] + cap[1] == total_vre_mw)
    else:
        used = m.addMVar(price.shape, ub=wind_mw * wind_cf + pv_mw * pv_cf)
        capacity_cost = 0.0

    if with_psh:
        e_max = config.PSH_GEN_MW * duration_h
        e0 = e_max if e_init is None else e_init
        e1 = e_max if e_end is None else e_end
        pg = m.addMVar(price.shape, ub=config.PSH_GEN_MW)
        pp = m.addMVar(price.shape, ub=pump_mw)
        z = m.addMVar(price.shape, vtype=GRB.BINARY)          # 1 = generating, 0 = pumping
        soc = m.addMVar((price.shape[0], price.shape[1] + 1), ub=e_max)
        m.addConstr(pg <= config.PSH_GEN_MW * z)
        m.addConstr(pp <= pump_mw * (1 - z))
        if n_pumps:                                           # number of fixed-speed pumps running
            units = m.addMVar(price.shape, ub=n_pumps, vtype=GRB.INTEGER)
            m.addConstr(pp == (pump_mw / n_pumps) * units)
        m.addConstr(soc[:, 1:] == soc[:, :-1] + config.PSH_ETA_RT * dt * pp - dt * pg)
        m.addConstr(soc[:, 0] == e0)
        if not np.isnan(e1):
            m.addConstr(soc[:, -1] == e1)
        grid = used + pg - pp
        m.addConstr(grid >= -import_mw)
        penalty = (config.THROUGHPUT_PENALTY * dt) * (pg.sum() + pp.sum()) + (pump_charge * dt) * pp.sum()
    else:
        grid = used
        penalty = 0.0
    m.addConstr(grid <= export_mw)

    m.setObjective((dt * price * grid).sum() - penalty - capacity_cost, GRB.MAXIMIZE)
    t0 = time.perf_counter()
    m.optimize()
    runtime = time.perf_counter() - t0

    gap = m.MIPGap if m.IsMIP and m.SolCount else 0.0
    missed = m.Status != GRB.OPTIMAL and gap > params["MIPGap"]
    if m.SolCount == 0 or (missed and not accept_gap):
        raise RuntimeError(f"Gurobi status {m.Status}, solutions {m.SolCount}, gap {gap:.4g}")
    status = "Optimal" if m.Status == GRB.OPTIMAL else "Gap not reached" if missed else "Within gap"

    if wind_mw is None:
        wind_mw, pv_mw = (float(v) for v in cap.X)
    zeros = np.zeros(price.shape)
    out = Dispatch(
        wind_mw=wind_mw, pv_mw=pv_mw, with_psh=with_psh, duration_h=duration_h if with_psh else 0.0,
        available=wind_mw * wind_cf + pv_mw * pv_cf, vre_used=used.X,
        pg=pg.X if with_psh else zeros, pp=pp.X if with_psh else zeros,
        soc=soc.X[:, :-1] if with_psh else zeros,
        status=status, mip_gap=gap, runtime_s=runtime, objective=m.ObjVal,
        pump_mw=pump_mw, export_mw=export_mw, import_mw=import_mw, n_pumps=n_pumps, gaps=(gap,))
    m.dispose()
    return out
