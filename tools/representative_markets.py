"""Representative market selection (Fig. S1, Table S2); uses prices only, no optimisation.

Daily spread = mean of the 4 highest minus mean of the 4 lowest hourly prices of each day, 2019-2024.
Distance between markets = 1 - Pearson correlation of their daily-spread series; average-linkage
hierarchical clustering cut at k = 4; in each cluster the representative is the medoid (smallest
mean distance to the other members; ties by market order). Clusters are numbered by increasing mean
daily spread.
Output: results/representative_markets.xlsx (daily_spread, correlation, distance, linkage, clusters, table_s2).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np   # noqa: E402
import pandas as pd   # noqa: E402
from scipy.cluster.hierarchy import fcluster, linkage   # noqa: E402
from scipy.spatial.distance import squareform   # noqa: E402

from core import config, data, io   # noqa: E402

N_CLUSTERS = 4
OUTPUT = config.RESULTS_DIR / "representative_markets.xlsx"


def daily_spread_matrix(markets):
    """Days x markets; rows are the 365 days of each year (data have no 29 February)."""
    columns = {}
    for m, md in markets.items():
        days = np.sort(md.price.reshape(len(md.years), -1, 24), axis=2)
        columns[m] = (days[..., -4:].mean(axis=2) - days[..., :4].mean(axis=2)).ravel()
    first = next(iter(markets.values()))
    dates = [d for y in first.years for d in pd.date_range(f"{y}-01-01", f"{y}-12-31", freq="D")
             if not (d.month == 2 and d.day == 29)]
    return pd.DataFrame(columns, index=pd.DatetimeIndex(dates, name="date"))


def medoid(distance, members):
    if len(members) == 1:
        return members[0], 0.0
    scores = distance.loc[members, members].sum(axis=1) / (len(members) - 1)
    best = scores.sort_values(kind="mergesort").index[0]
    return best, float(scores[best])


def cluster(spread, n_clusters=N_CLUSTERS):
    corr = spread.corr(method="pearson").clip(-1, 1)
    values = 1 - corr.to_numpy(copy=True)
    np.fill_diagonal(values, 0.0)
    dist = pd.DataFrame(values, index=corr.index, columns=corr.columns)
    z = linkage(squareform(dist.to_numpy(), checks=False), method="average")
    raw = pd.Series(fcluster(z, t=n_clusters, criterion="maxclust"), index=corr.columns)

    groups = []
    for label in sorted(raw.unique()):
        members = raw.index[raw == label].tolist()
        rep, rep_distance = medoid(dist, members)
        groups.append((float(spread[members].mean().mean()), label, members, rep, rep_distance))
    groups.sort(key=lambda g: g[0])          # cluster ids by increasing mean daily spread

    rows = []
    for cid, (mean_spread, _, members, rep, rep_distance) in enumerate(groups, start=1):
        for m in members:
            rows.append({"market": m, "cluster": cid, "is_medoid": m == rep})
    clusters = pd.DataFrame(rows).sort_values(["cluster", "market"]).reset_index(drop=True)
    table = pd.DataFrame([{"Cluster ID": cid, "Representative market": rep, "Cluster members": ", ".join(sorted(members)),
                           "Number of markets": len(members), "Medoid distance": rep_distance,
                           "Cluster mean daily spread (EUR/MWh)": mean_spread}
                          for cid, (mean_spread, _, members, rep, rep_distance) in enumerate(groups, start=1)])
    links = pd.DataFrame(z, columns=["cluster_a", "cluster_b", "distance", "n_markets"])
    return corr, dist, links, clusters, table


def main():
    spread = daily_spread_matrix(data.load())
    corr, dist, links, clusters, table = cluster(spread)
    io.write_xlsx(OUTPUT, {"daily_spread": spread.reset_index(), "correlation": corr.reset_index(names="market"),
                           "distance": dist.reset_index(names="market"), "linkage": links, "clusters": clusters,
                           "table_s2": table})
    print(table.to_string(index=False))
    reps = tuple(table["Representative market"])
    if set(reps) != set(config.REPRESENTATIVE_MARKETS):
        print(f"Note: medoids {reps} differ from config.REPRESENTATIVE_MARKETS {config.REPRESENTATIVE_MARKETS}")


if __name__ == "__main__":
    main()
