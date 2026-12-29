# Model and indicator definitions

Definitions behind the figures and tables of the paper, as implemented in `core/model.py` and `core/metrics.py`. Parameter values are in `core/config.py`; the mapping of figures and tables to scripts is in the [README](../README.md).

## 1 Notation and parameters

| Symbol | Meaning | Value / unit |
|---|---|---|
| $m,\ y,\ t$ | market, year, hour | 28 markets; $y=2019,\dots,2024$ ($Y=6$); $t=1,\dots,T$, $T=8760$ |
| $\Delta t$ | time step | 1 h |
| $p_{y,t}$ | day-ahead price | EUR/MWh |
| $f^{w}_{y,t},\ f^{pv}_{y,t}$ | hourly wind and PV capacity factors | – |
| $C=(P_{w},P_{pv})$ | wind and PV capacity | MW, $0\le P_k\le 6$ |
| $C_h^{*},\ C_v^{*}$ | optimal capacity behind the PSH (hybrid) and without PSH (wind–PV only) | MW |
| $\bar P^{g},\ \bar P^{p}$ | PSH generation and pumping capacity | 1 MW, 1 MW |
| $E^{\max}$ | storage capacity | 8 MWh ($d=8$ h) |
| $\eta$ | round-trip efficiency (applied on pumping) | 0.75 |
| $G^{ex},\ G^{im}$ | export and import limits of the shared connection | 1 MW, 1 MW |
| $r$ | discount rate | 5 % |
| $c_w,\ f_w,\ n_w$ | wind investment, fixed O&M, lifetime | 1.17 MEUR/MW, 17,188 EUR/(MW·yr), 27 yr |
| $c_{pv},\ f_{pv},\ n_{pv}$ | PV investment, fixed O&M, lifetime | 0.49 MEUR/MW, 10,580 EUR/(MW·yr), 35 yr |
| $F_{PSH},\ n_{PSH}$ | PSH fixed O&M, lifetime | 8,507 EUR/yr, 50 yr; PSH investment is sunk (existing plant) |
| $\varepsilon$ | throughput regularisation (solver objective only) | 0.01 EUR/MWh |
| $\tau$ | grid-use charge on pumping (sensitivity) | 0–12.5 EUR/MWh |

## 2 Optimisation model

### 2.1 Variables and constraints

$u_{y,t}$: wind/PV output used; $P^{g}_{y,t}$, $P^{p}_{y,t}$: PSH generation and pumping; $E_{y,t}$: storage level; $z_{y,t}\in\{0,1\}$: mode (1 generation, 0 pumping); $g_{y,t}$: net exchange at the connection (export positive). In design runs $C$ is a decision variable as well.

$$A_{y,t}=P_{w}f^{w}_{y,t}+P_{pv}f^{pv}_{y,t},\qquad 0\le u_{y,t}\le A_{y,t},\qquad Q_{y,t}=A_{y,t}-u_{y,t}\ \text{(curtailment)}$$

$$g_{y,t}=u_{y,t}+P^{g}_{y,t}-P^{p}_{y,t},\qquad -G^{im}\le g_{y,t}\le G^{ex}$$

$$0\le P^{g}_{y,t}\le \bar P^{g}z_{y,t},\qquad 0\le P^{p}_{y,t}\le \bar P^{p}\left(1-z_{y,t}\right)$$

$$E_{y,t+1}=E_{y,t}+\eta P^{p}_{y,t}\Delta t-P^{g}_{y,t}\Delta t,\qquad 0\le E_{y,t}\le E^{\max},\qquad E_{y,0}=E_{y,T}=E^{\max}\ \ \forall y$$

Each year starts and ends with full storage; no energy is carried between years.

### 2.2 Objective

Net annualised benefit of the hybrid in year $y$:

$$\mathrm{NAB}_{h,y}(C)=\sum_{t}p_{y,t}g_{y,t}\Delta t-\sum_{k\in\{w,pv\}}\left(a_k+f_k\right)P_k-F_{PSH}$$

Six-year design (one capacity for all years, each year dispatched separately):

$$\max_{C,\,u,\,P^{g},\,P^{p},\,z}\ \frac{1}{Y}\sum_{y}\mathrm{NAB}_{h,y}(C)-\frac{\varepsilon}{Y}\sum_{y,t}\left(P^{g}_{y,t}+P^{p}_{y,t}\right)\Delta t$$

with $a_k$ from E2. Solver: Gurobi, MIPGap 0.01, TimeLimit 300 s.

### 2.3 Wind–PV-only operation

The same 1 MW connection without PSH, without imports:

$$g^{v}_{y,t}=u^{v}_{y,t}=\begin{cases}\min\left(A_{y,t},\,G^{ex}\right), & p_{y,t}\ge 0\\ 0, & p_{y,t}<0\end{cases}$$

This rule is used for the same-capacity reference (capacity $C_h^{*}$, operating indicators only) and for the independently optimised wind–PV-only system ($C_v^{*}$, a linear programme maximising the six-year mean $\mathrm{NAB}_{v,y}$). Zero prices count as exportable; they earn nothing, so the choice affects only curtailment and capture prices.

### 2.4 Cases

| Case | Script | Capacity | PSH | Use |
|---|---|---|---|---|
| Standalone PSH | `run/01` | $P_w=P_{pv}=0$ | yes | Section 3.1 benchmark; subtracted in $\Delta\mathrm{NAB}_h$ |
| Capacity sweep | `run/02` | 7 × 7 grid, 0–6 MW in 1 MW steps | yes | Fig. 5, Fig. S2 |
| Hybrid design | `run/03` | continuous → $C_h^{*}$ | yes | main results |
| Wind–PV-only design | `run/04` | continuous → $C_v^{*}$ | no | economic comparison (Fig. 7) |
| Same-capacity reference | `run/05` | fixed at $C_h^{*}$ | no | operating mechanism only; no economic differences |

## 3 Economic indicators

**E1 Market revenue.** $R_{y}=\sum_{t}p_{y,t}\,g_{y,t}\,\Delta t$ (export revenue minus import cost).

**E2 Annuities.** $\mathrm{CRF}(r,n)=\dfrac{r(1+r)^{n}}{(1+r)^{n}-1}$, $a_k=\mathrm{CRF}(r,n_k)\,c_k$.

**E3 Wind/PV cost.** Annualised capital cost $A(C)=a_wP_w+a_{pv}P_{pv}$ (no O&M); fixed O&M $\mathrm{FOM}(C)=f_wP_w+f_{pv}P_{pv}$; initial investment $I(C)=c_wP_w+c_{pv}P_{pv}$.

**E4 Standalone PSH profit** (standalone dispatch):

$$\pi_{PSH,y}=\sum_{t}p_{y,t}P^{g}_{y,t}\Delta t-\sum_{t}p_{y,t}P^{p}_{y,t}\Delta t-F_{PSH}$$

**E5 Break-even PSH investment.** $BE=\overline{\pi}_{PSH}\,/\,\left(\mathrm{CRF}(r,n_{PSH})\,\bar P^{g}\right)$ in MEUR/MW, with $\overline{\pi}_{PSH}$ the 2019–2024 mean.

**E6 Hybrid.** $\mathrm{NAB}_{h,y}(C)$ as in 2.2. PSH arbitrage profit inside the hybrid (Fig. 5 contours, diagnostics): the same formula as E4 applied to the hybrid dispatch, with all pumping valued at the hourly price whether it comes from the grid or from on-site wind/PV.

**E7 Incremental benefit of adding wind/PV behind the PSH** (main indicator):

$$\Delta\mathrm{NAB}_{h,y}(C)=\mathrm{NAB}_{h,y}(C)-\pi_{PSH,y},\qquad \overline{\Delta\mathrm{NAB}}_{h}=\frac{1}{Y}\sum_{y}\Delta\mathrm{NAB}_{h,y}\left(C_h^{*}\right)$$

**E8 Wind–PV only.** $\mathrm{NAB}_{v,y}(C)=\sum_{t}p_{y,t}\,g^{v}_{y,t}\,\Delta t-\sum_{k}\left(a_k+f_k\right)P_k$ (no PSH O&M).

**E9 Benefit–cost ratio.**

$$\mathrm{BCR}=\frac{B+A(C)+\mathrm{FOM}(C)}{A(C)+\mathrm{FOM}(C)}=1+\frac{B}{A(C)+\mathrm{FOM}(C)}$$

with $B=\overline{\Delta\mathrm{NAB}}_{h}$ at $C_h^{*}$ for $\mathrm{BCR}_h$ and $B=\overline{\mathrm{NAB}}_{v}$ at $C_v^{*}$ for $\mathrm{BCR}_v$. Because NAB already nets $A$ and FOM, the numerator is the added market revenue. Break-even is BCR = 1; BCR is NaN at zero capacity. Designs maximise NAB, not BCR.

**E10 Gain over the best alternative use of the connection** (Fig. 7a, Table 2, Tables S4, S5 and S7–S11):

$$G=\overline{\mathrm{NAB}}_{h}\left(C_h^{*}\right)-\max\left(\overline{\pi}_{PSH},\ \overline{\mathrm{NAB}}_{v}\left(C_v^{*}\right)\right)$$

per market, from 2019–2024 means. Fig. 7 also compares $\overline{\Delta\mathrm{NAB}}_{h}$ with $\overline{\mathrm{NAB}}_{v}$ and $\mathrm{BCR}_h$ with $\mathrm{BCR}_v$.

**E11 Aggregation.** Money: arithmetic mean over the six years per market, then a simple mean over the 28 markets. BCR: ratio per market, then a simple mean across markets. Ratio-type operating indicators (curtailment rate, capture prices, spreads): ratios of six-year totals (energy-weighted).

## 4 Operating indicators

**O1 Curtailment rate.** $CR=\sum_{y,t}\left(A_{y,t}-u_{y,t}\right)/\sum_{y,t}A_{y,t}$.

**O2–O3 PSH generation and pumping prices.** $\lambda^{g}=\sum p\,P^{g}/\sum P^{g}$, $\lambda^{p}=\sum p\,P^{p}/\sum P^{p}$.

**O4 Efficiency-adjusted spread.** $S^{\eta}=\left(\sum p\,P^{g}-\sum p\,P^{p}\right)/\sum P^{g}=\lambda^{g}-\lambda^{p}\sum P^{p}/\sum P^{g}$ ($=\lambda^{g}-\lambda^{p}/\eta$ under the annual storage cycle).

**O5 Export capture price.** $\lambda^{ex}=\sum p\max(g,0)/\sum\max(g,0)$; hybrid with $g$, same-capacity reference with $g^{v}$ (Fig. 9c).

**O6 Would-be curtailment of the same-capacity reference.**

$$\kappa_{y,t}=A_{y,t}\left(C_h^{*}\right)-g^{v}_{y,t}=\begin{cases}\max\left(A_{y,t}-G^{ex},\,0\right), & p_{y,t}\ge 0\\ A_{y,t}, & p_{y,t}<0\end{cases}$$

**O7 Pumping sources (Fig. 8c).**

$$P^{p,grid}=\min\left(\max(-g,0),\,P^{p}\right),\quad P^{p,ren}=P^{p}-P^{p,grid},\quad P^{p,cur}=\min\left(P^{p,ren},\kappa\right),\quad P^{p,exp}=P^{p,ren}-P^{p,cur}$$

Both renewable parts are split between wind and PV in proportion to available output in the hour, $P_wf^{w}/(P_wf^{w}+P_{pv}f^{pv})$. Annual shares are energies divided by annual pumping; the market value is the mean of the six annual shares. This is an accounting split relative to the reference, not a physical flow trace.

**O8 Price-bin means (Fig. 8a).** Within each market-year the 8,760 hours are split into 20 price-percentile bins (right-closed, tied prices share the average rank); mean $P^{g}$ and $P^{p}$ per bin; equal-weight mean and 25–75 % range over the 168 market-years.

**O9 Would-be-curtailment bins (Fig. 8b).** Mean $P^{p}$ in the bins $\kappa$ = 0, (0, 0.1], (0.1, 0.2], (0.2, 0.4], (0.4, 0.6], (0.6, 0.8], (0.8, 1.0], > 1.0 MW; aggregated as O8.

**O10 Daily price spread (Fig. 4a, Fig. S1).** Mean over days of (mean of the 4 highest − mean of the 4 lowest hourly prices); the max − min spread is also reported in `01_standalone_psh.xlsx`.

**Connection use (Fig. S6, `run/06`).** Export utilisation $U$ = annual export energy / (1 MW × 8,760 h); duration curves of $g$ / 1 MW for the standalone PSH, the wind–PV-only system at $C_v^{*}$ and the hybrid at $C_h^{*}$.

## 5 Sensitivity and robustness

**Grid-use charge (Fig. S4).** Standalone dispatch re-optimised for each $\tau\in\{0,2.5,5,7.5,10,12.5\}$ EUR/MWh on pumped energy; the charge enters $\pi_{PSH}$ and $BE$; generation is not charged.

**Storage duration (Fig. 10).** $d=4,\dots,12$ h with $E^{\max}=d\cdot\bar P^{g}$ and wind/PV fixed at the 8 h design $C_h^{*}$. Panel a: standalone arbitrage revenue $M(d)$ = generation revenue − pumping cost (column `m_psh`); panel b: revenue added by PSH $V(d)=R_h(d,C_h^{*})-R_v(C_h^{*})$ (column `v_hybrid`); both without PSH O&M and reported relative to $d=12$ h, with the number of markets reaching 80 % and 90 %.

**Design window (Fig. S5).** Capacity optimised on each single year, $C^{*}_{(y)}$, compared with the six-year design $C_h^{*}$; every design is then evaluated at fixed capacity in all six years.

**Rolling horizon (Table 2, Table S7; scenarios in Table S6).** Experiments S1–S3 (and S0-D) as described in [REPRODUCIBILITY_NOTES.md](../REPRODUCIBILITY_NOTES.md). With $\overline{X}^{Sk}$ the six-year mean under experiment Sk:

$$\psi^{Sk}_{PSH}=\frac{\overline{\pi}^{Sk}_{PSH}}{\overline{\pi}^{S0}_{PSH}},\qquad \psi^{Sk}_{\mathrm{NAB}_h}=\frac{\overline{\mathrm{NAB}}^{Sk}_{h}}{\overline{\mathrm{NAB}}^{S0}_{h}},\qquad G^{Sk}=\overline{\mathrm{NAB}}^{Sk}_{h}-\max\left(\overline{\pi}^{Sk}_{PSH},\ \overline{\mathrm{NAB}}_{v}\right)$$

$\mathrm{NAB}_v$ has no storage and is the same in every experiment.

### Added in the second revision

**Out-of-sample tests (Tables S4, S5; `r2_out_of_sample.py`).** $C_h$ and $C_v$ are both optimised on the design years $D$ only and then operated at fixed capacity in the evaluation years $V$, with perfect foresight within each year:

$$G^{D\to V}=\overline{\mathrm{NAB}}_{h}^{V}\left(C_h^{D}\right)-\max\left(\overline{\pi}_{PSH}^{V},\ \overline{\mathrm{NAB}}_{v}^{V}\left(C_v^{D}\right)\right)$$

where the means are taken over $V$ before the maximum. $D\to V$: 2019–2021 → 2022–2024, 2019–2022 → 2023–2024 and 2019–2023 → 2024. Leave one year out: each year is evaluated with the design of the other five, and the six test-year values are averaged before $G$. Without 2022: design and evaluation on the other five years.

**Additional connection cost (Tables S8, S9; `r2_connection_cost.py`).** An extra investment $x$ per MW of wind and PV is charged to the hybrid and to the wind–PV-only case:

$$\Delta F(C)=x\sum_{k}\mathrm{CRF}(r,n_k)\,P_k$$

with $x$ = 50–300 kEUR/MW, at fixed capacities ($C_h^{*}$, $C_v^{*}$) and with re-optimised capacities (100, 200, 300 kEUR/MW).

**Break-even additional investment (Table S9).** If only the hybrid bears the cost, $G$ becomes zero at $I^{BE}=G/\mathrm{CRF}(5\,\%,30\ \mathrm{yr})$, reported per MW of connection and, divided by $P_w+P_{pv}$ of $C_h^{*}$, per MW of wind and PV.

**Break-even cost of a separate connection (Table S9, last column; Section S4.7).** Wind and PV use a new connection of $K$ MW while the PSH keeps the existing one. The break-even cost $x^{*}$ (EUR per MW of new connection) solves

$$\max_{P_w,\,P_{pv},\,K}\left[\overline{\pi}_{PSH}+\overline{\mathrm{NAB}}_{v}(P_w,P_{pv},K)-x^{*}\,\mathrm{CRF}(5\,\%,30\ \mathrm{yr})\,K\right]=\overline{\mathrm{NAB}}_{h}\left(C_h^{*}\right)$$

where $\mathrm{NAB}_v(P_w,P_{pv},K)$ follows the rule of 2.3 with export limit $K$. Sharing is better where the new connection costs more than $x^{*}$. The size of the separate plant must be limited; Table S9 keeps the total capacity $P_w+P_{pv}$ of $C_h^{*}$ (case `same_capacity`). `R2_c4_separate_reoptimized.xlsx` also gives the cases with the same capacities (`fixed_mix`), the same wind and PV investment (`same_vre_invest`) and the same total investment including the connection (`same_total_invest`).

**Pumping and connection capacities (Table S10; `r2_capacity_grid.py`).** $\bar P^{p}\in\{0.6,0.8,1.0,1.2\}$ MW and $G^{ex}=G^{im}\in\{0.75,1.0,1.25,1.5\}$ MW with $\bar P^{g}=1$ MW and $E^{\max}=8$ MWh; $\pi_{PSH}$, $C_h^{*}$ and $C_v^{*}$ are recomputed at each point (wind and PV up to 12 MW each).

**Storage duration (Section S4.8; `r2_storage_duration_G.py`).** $G(d)$ as E10 with $\mathrm{NAB}_h$ and $\pi_{PSH}$ at duration $d$, wind and PV fixed at the 8 h design; $\mathrm{NAB}_v$ does not depend on $d$.

**Fixed-speed pumps (Table S11; `r2_fixed_speed_1_4.py`).** $N$ identical pumps, each off or at rated power:

$$P^{p}_{y,t}=\frac{\bar P^{p}}{N}\,n_{y,t},\qquad n_{y,t}\in\{0,1,\dots,N\}$$

for $N=1$ and $N=4$, in both the standalone PSH and the hybrid at $C_h^{*}$; generation stays continuous. Continuous pumping solved with the same settings is the control. Avoided curtailment is the curtailment rate of the same-capacity reference minus that of the hybrid.

**Wind and PV costs +20 % (Section S4.7; `diagnostics/vre_cost_plus20.py`).** $0.2\,(A(C)+\mathrm{FOM}(C))$ is subtracted from $\mathrm{NAB}_h$ and $\mathrm{NAB}_v$ at the published capacities.
