"""Diagnostic (Fig. S4 of the first revision, not in the current paper): capacities of the independently optimised wind-PV-only design C_v* against the
hybrid design C_h* (a wind, b PV, c total), one point per market, 1:1 line dashed.

Data: results/04_vre_only_design.xlsx, sheet comparison.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib.pyplot as plt   # noqa: E402
import numpy as np   # noqa: E402
import pandas as pd   # noqa: E402

from plotting import common, style   # noqa: E402

S = style.FIGS04
NAME = "figS04_vre_only_capacity"


def load():
    t = common.read_result("04_vre_only_design", "comparison").sort_values("market").reset_index(drop=True)
    data = pd.DataFrame({"country": t.market, "hybrid_wind": t.wind_mw_hybrid, "hybrid_pv": t.pv_mw_hybrid,
                         "independent_wind": t.wind_mw_vre_only, "independent_pv": t.pv_mw_vre_only})
    for design in ("hybrid", "independent"):
        data[f"{design}_total"] = data[f"{design}_wind"] + data[f"{design}_pv"]
    return data


def place_labels(ax, x, y, codes):
    """Place country codes near their points without overlapping labels or markers (old algorithm)."""
    fig = ax.figure
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    pt = fig.dpi / 72
    anchors = ax.transData.transform(np.column_stack([x, y])) / pt
    area = ax.get_window_extent(renderer).extents / pt
    texts = [ax.text(0, 0, c, fontsize=6.1, color="#333333", ha="center", va="center", zorder=5) for c in codes]
    sizes = np.array([[t.get_window_extent(renderer).width, t.get_window_extent(renderer).height]
                      for t in texts]) / pt
    candidates, boxes = [], []
    angles = np.deg2rad([45, 135, -45, -135, 0, 180, 90, -90])
    for a, size in zip(anchors, sizes):
        offsets = [np.array([np.cos(angle), np.sin(angle)]) * (size / 2 + gap)
                   for gap in [3, 6, 10, 15, 21, 28, 36] for angle in angles]
        pos = a + np.array(offsets)
        rect = np.column_stack([pos - size / 2 - 0.7, pos + size / 2 + 0.7])
        valid = ((rect[:, 0] >= area[0] + 1) & (rect[:, 1] >= area[1] + 1) & (rect[:, 2] <= area[2] - 1)
                 & (rect[:, 3] <= area[3] - 1))
        candidates.append(pos[valid])
        boxes.append(rect[valid])
    pair_distance = np.linalg.norm(anchors[:, None, :] - anchors[None, :, :], axis=2)
    order = np.argsort((pair_distance < 18).sum(axis=1))[::-1]
    chosen = np.full(len(codes), -1)

    def cross(a, b):
        return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]

    def segment_hits_box(start, end, rect):
        lo, hi = np.zeros(len(rect)), np.ones(len(rect))
        direction = end - start
        valid = np.ones(len(rect), dtype=bool)
        for dim in [0, 1]:
            delta = np.broadcast_to(direction[..., dim], (len(rect),))
            origin = np.broadcast_to(start[..., dim], (len(rect),))
            parallel = np.abs(delta) < 1e-12
            valid &= ~(parallel & ((origin <= rect[:, dim]) | (origin >= rect[:, dim + 2])))
            safe = np.where(parallel, 1, delta)
            a = (rect[:, dim] - origin) / safe
            b = (rect[:, dim + 2] - origin) / safe
            lo = np.maximum(lo, np.where(parallel, -np.inf, np.minimum(a, b)))
            hi = np.minimum(hi, np.where(parallel, np.inf, np.maximum(a, b)))
        return valid & (lo < hi) & (hi > 0) & (lo < 1)

    def score(i):
        rect = boxes[i]
        value = np.sum((candidates[i] - anchors[i]) ** 2, axis=1)
        inside = ((anchors[None, :, 0] > rect[:, None, 0] - 2) & (anchors[None, :, 0] < rect[:, None, 2] + 2)
                  & (anchors[None, :, 1] > rect[:, None, 1] - 2) & (anchors[None, :, 1] < rect[:, None, 3] + 2))
        value += inside.sum(axis=1) * 1e6
        for j in range(len(codes)):
            if i == j or chosen[j] < 0:
                continue
            other = boxes[j][chosen[j]]
            overlap = np.maximum(0, np.minimum(rect[:, 2:], other[2:]) - np.maximum(rect[:, :2], other[:2]))
            value += overlap.prod(axis=1) * 1e6
            p, p2 = anchors[i], candidates[i]
            q, q2 = anchors[j], candidates[j][chosen[j]]
            crossing = ((cross(p2 - p, q - p) * cross(p2 - p, q2 - p) < -1e-8)
                        & (cross(q2 - q, p - q) * cross(q2 - q, p2 - q) < -1e-8))
            value += crossing * 4000
            value += segment_hits_box(p, p2, np.broadcast_to(other, rect.shape)) * 8000
            value += segment_hits_box(q, q2, rect) * 8000
        return value

    for i in order:
        chosen[i] = int(np.argmin(score(i)))
    for _ in range(15):
        changed = False
        for i in order:
            candidate = int(np.argmin(score(i)))
            changed |= candidate != chosen[i]
            chosen[i] = candidate
        if not changed:
            break
    for i, text in enumerate(texts):
        position = candidates[i][chosen[i]]
        xy = ax.transData.inverted().transform(position * pt)
        text.set_position(xy)
        if np.linalg.norm(position - anchors[i]) > 11:
            ax.annotate("", xy=(x[i], y[i]), xytext=xy, zorder=2,
                        arrowprops={"arrowstyle": "-", "color": "#999999", "lw": .35, "shrinkA": 4, "shrinkB": 2})


def draw(data, out_dir=None, name=NAME):
    common.apply_rc(S.rc)
    fig = plt.figure(figsize=S.FIGSIZE, dpi=S.FIG_DPI, facecolor="white")
    axes = [fig.add_axes(rect) for rect in S.AXES]
    for letter, title, ax, (tech, hi, margin, step) in zip("abc", S.TITLES, axes, S.PANELS):
        x = data[f"independent_{tech}"].to_numpy(float)
        y = data[f"hybrid_{tech}"].to_numpy(float)
        if max(x.max(), y.max()) >= hi:          # extend the old fixed range only if the data require it
            hi = float(np.ceil(max(x.max(), y.max()) + margin))
        ticks = np.arange(0, hi + 0.1 if step > 1 else hi, step)
        ax.set_xlim(-margin, hi)
        ax.set_ylim(-margin, hi)
        ax.set_aspect("equal", adjustable="box")
        ax.set_xticks(ticks)
        ax.set_yticks(ticks)
        ax.tick_params(pad=2, length=2.6)
        ax.plot([0, hi], [0, hi], color="#888888", lw=.65, ls=(0, (3.2, 2.4)), zorder=0)
        ax.scatter(x, y, **S.POINT)
        ax.set_xlabel("Independent wind–PV-only (MW)", labelpad=4)
        ax.set_ylabel("Wind–PV behind existing PSH (MW)", labelpad=5)
        ax.annotate(letter, (0, 1), xycoords="axes fraction", xytext=(0, 9), textcoords="offset points",
                    fontweight="bold", fontsize=8, va="bottom")
        ax.annotate(title, (0, 1), xycoords="axes fraction", xytext=(10, 9), textcoords="offset points",
                    fontweight="normal", fontsize=7.4, va="bottom")
        place_labels(ax, x, y, data.country.tolist())
    fig.canvas.draw()
    crop = fig.get_tightbbox(fig.canvas.get_renderer()).padded(S.CROP_PAD)
    return common.save(fig, name, out_dir, bbox_inches=crop, pad_inches=0)


def main():
    draw(load())


if __name__ == "__main__":
    main()
