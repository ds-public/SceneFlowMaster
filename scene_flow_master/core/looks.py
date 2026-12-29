"""状態ごとの見た目。documents/02-Specification.md 第 4.2、4.3 節。"""

# 前にあるものを優先する
STATES = ("Disabled", "Pressed", "Hover", "Focused", "Selected", "Normal")
DEFAULTS = dict(background="#00000000", image=None, tint="#FFFFFFFF", textColor="#FFFFFFFF", fillColor="#FFFFFFFF", fillImage=None,
                markImage=None, borderColor="#00000000", borderWidth=0, cornerRadius=0, scale=1, opacity=1)


def look(model, element, states):
    """部品の見た目。項目ごとに、優先する状態から順に、指定のあるものを使う。"""
    style = model.styles.data["styles"].get(element["style"], {}).get("states", {})
    own = element["styleOverrides"]
    result = dict(DEFAULTS)
    for state in reversed(STATES):
        if state == "Normal" or state in states:
            result |= style.get(state, {}) | own.get(state, {})
    return result


def mixed(old, new, share):
    """old から new へ、share の割合だけ変えた見た目。色、倍率、不透明度を変え、ほかは new を使う。"""
    result = dict(new)
    for key in ("background", "tint", "textColor", "fillColor", "borderColor"):
        pairs = zip(bytes.fromhex(old[key][1:]), bytes.fromhex(new[key][1:]))
        result[key] = "#" + "".join(f"{round(a + (b - a) * share):02X}" for a, b in pairs)
    for key in ("scale", "opacity"):
        result[key] = float(old[key]) + (float(new[key]) - float(old[key])) * share
    return result


def rgba(text):
    """#AARRGGBB を (R, G, B, A) にする。"""
    alpha, *rest = bytes.fromhex(text[1:])
    return *rest, alpha
