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


def rgba(text):
    """#AARRGGBB を (R, G, B, A) にする。"""
    alpha, *rest = bytes.fromhex(text[1:])
    return *rest, alpha
