"""イージングの計算。documents/06-Easing.md。EventSceneMaster から複製した。"""

from math import cos, pi, sqrt

_CURVES = ("Sine", "Quad", "Cubic", "Quart", "Quint", "Expo", "Circ", "Back", "Elastic", "Bounce")
EASES = ("Linear", "Step", *(side + curve for curve in _CURVES for side in ("In", "Out", "InOut")))


def _curve(name, x):
    if x in (0, 1):
        return x
    if name in ("Quad", "Cubic", "Quart", "Quint"):
        return x ** (("Quad", "Cubic", "Quart", "Quint").index(name) + 2)
    if name == "Sine":
        return 1 - cos(pi * x / 2)
    if name == "Expo":
        return 2 ** (10 * x - 10)
    if name == "Circ":
        return 1 - sqrt(max(0, 1 - x * x))
    if name == "Back":
        return 2.70158 * x ** 3 - 1.70158 * x * x
    if name == "Elastic":
        return 2 ** (10 * x - 10) * cos(20 * pi * (1 - x) / 3)
    if name == "Bounce":
        opposite = 1 - x
        for cutoff, center, height in ((4 / 11, 0, 0), (8 / 11, 6 / 11, .75),
                                       (10 / 11, 9 / 11, .9375), (1, 21 / 22, .984375)):
            if opposite < cutoff:
                return 1 - (121 / 16 * (opposite - center) ** 2 + height)
    raise ValueError(f"未対応の補間です: {name}")


def ease(name, progress):
    if progress <= 0 or progress >= 1:
        return float(progress >= 1)
    if name == "Linear":
        return progress
    if name == "Step":
        return 0.0
    if name.startswith("InOut"):
        if progress < .5:
            return _curve(name[5:], progress * 2) / 2
        return 1 - _curve(name[5:], (1 - progress) * 2) / 2
    if name.startswith("Out"):
        return 1 - _curve(name[3:], 1 - progress)
    return _curve(name[2:], progress)
