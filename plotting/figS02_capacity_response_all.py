"""Fig. S2: capacity response of all 28 markets (compact 7x4 version of Fig. 5), plus the *_bcr variant
(BCR_h = (dNAB_h + A + FOM) / (A + FOM) contours).

"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import config   # noqa: E402
from plotting import style   # noqa: E402
from plotting.fig05_capacity_response import draw, load   # noqa: E402

NAME = "figS02_capacity_response_all"


def main():
    sweep, optima = load()
    for contour, suffix in (("profit", ""), ("bcr", "_bcr")):
        draw(sweep, optima, list(config.MARKETS), (7, 4), style.FIGS02, contour=contour, name=NAME + suffix)


if __name__ == "__main__":
    main()
