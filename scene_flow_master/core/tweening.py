"""出現と消失の Tween の、ある時点の姿。documents/02-Specification.md 第 7.2 節。時間はミリ秒の整数で扱う。"""

from . import layout
from .easing import ease

REST = dict(position=(0.0, 0.0), rotation=0.0, scale=(1.0, 1.0), opacity=1.0, color="#FFFFFFFF")


def milliseconds(seconds):
    return round(seconds * 1000)


def parts(stage):
    """Tween を持つもの。(名前, tweens) の組で、シーン全体の名前は None とする。"""
    found = [(None, stage.document.data.get("tweens"))]
    return [(key, tweens) for key, tweens in found if _moving(tweens)] + inside(stage.walk())


def _moving(tweens):
    return tweens and (tweens["enter"] or tweens["exit"])


def inside(nodes):
    """部品の並びの中の、Tween を持つもの。"""
    return [(node.key, node.element["tweens"]) for node in nodes if _moving(node.element.get("tweens"))]


def only(items, phase, keys):
    """keys の (名前, 番号) の Tween だけにした組。keys が None なら、すべてとする。"""
    if keys is None:
        return items
    return [(key, {phase: [tween for number, tween in enumerate(tweens[phase]) if (key, number) in keys]}) for key, tweens in items]


def length(items, phase):
    """phase（enter か exit）の、すべての Tween が終わるまでの時間。"""
    return max((milliseconds(tween["delay"] + tween["duration"]) for _, tweens in items for tween in tweens[phase]), default=0)


def _between(name, start, end, weight):
    if name == "color":
        values = [a + (b - a) * weight for a, b in zip(bytes.fromhex(start[1:]), bytes.fromhex(end[1:]))]
        return "#" + "".join(f"{min(255, max(0, round(value))):02X}" for value in values)
    if isinstance(start, tuple):
        values = tuple(a + (b - a) * weight for a, b in zip(start, end))
        return tuple(max(0.0, value) for value in values) if name == "scale" else values
    value = start + (end - start) * weight
    return min(1.0, max(0.0, value)) if name == "opacity" else value


def pose(items, phase, elapsed, held=None):
    """名前をキーとする姿。held は、消失を始めたときの姿で、省くと配置した姿とする。"""
    found = {key: dict(values) for key, values in (held or {}).items()} if phase == "exit" else {}
    for key, tweens in items:
        for tween in tweens[phase]:
            name = tween["property"]
            given = tween["offset"] if "offset" in tween else tween["value"]
            given = tuple(map(float, given)) if isinstance(given, list) else given if name == "color" else float(given)
            delay, duration = milliseconds(tween["delay"]), milliseconds(tween["duration"])
            progress = (elapsed - delay) / duration if duration else float(elapsed >= delay)
            weight = ease(tween["ease"], min(1.0, max(0.0, progress)))
            now = (held or {}).get(key, {}).get(name, REST[name])
            start, end = (given, REST[name]) if phase == "enter" else (now, given)
            value = _between(name, start, end, weight)
            if value != REST[name] or name in found.get(key, {}):
                found.setdefault(key, {})[name] = value
    return found


def scene_matrix(document, area, values, shift=(0.0, 0.0)):
    """シーン全体の Tween の行列。画面の中央か、トーストの中心点を中心とする。"""
    if not values and shift == (0.0, 0.0):
        return layout.IDENTITY
    values = REST | (values or {})
    if document.kind == "Toast":
        center = layout.origin_of(layout.numbers(document.data["rect"]), area)
    else:
        center = [size / 2 for size in area]
    origin = [c + p + s for c, p, s in zip(center, values["position"], shift)]
    return layout.turned(origin, center, values["rotation"], values["scale"])
