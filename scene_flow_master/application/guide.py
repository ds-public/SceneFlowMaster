"""指示書の README.md。ひな形に、このプロジェクトの概要と、プログラムとつなぐ箇所の一覧を入れる。"""

from pathlib import Path

from ..core.dataset import tabled
from ..core.model import SCENE_KINDS, elements, index_keys
from ..core.structure import FAILED, action_lists, starts

FOLDER = Path(__file__).resolve().parents[1] / "guide"
LABELS = dict(Screen="スクリーン", Layout="レイアウト", Dialog="ダイアログ")


def _cell(text):
    """表の 1 マス。"""
    return str(text).replace("\\", "\\\\").replace("|", "\\|").replace("\n", "<br>")


def _table(head, rows):
    lines = [head, ["---"] * len(head), *rows]
    return "\n".join("| " + " | ".join(map(_cell, line)) + " |" for line in lines)


def _overview(model, assets):
    data = model.project.data
    size = "×".join(map(str, data["resolution"]["size"]))
    if data["resolution"]["mode"] == "Fixed":
        size += "（固定）"
    else:
        size += f"（可変。最小 {'×'.join(map(str, data['resolution'].get('minSize', data['resolution']['size'])))}）"
    first = data["startScreen"]
    lines = ["## このプロジェクト", "", f"- 解像度: {size}", f"- 開始スクリーン: `{first}`",
             f"- 既定のフォント: `{data['font']['asset']}`、大きさ {data['font']['size']}"]
    if data["memo"]:
        lines += ["", "作った人からの説明:", "", *(f"> {line}".rstrip() for line in data["memo"].splitlines())]
    rows = [(LABELS[kind], f"`{id}`", item.data["name"], f"[PNG](Images/{kind}s/{id}.png)", item.data["memo"])
            for kind in SCENE_KINDS for id, item in sorted(model.scenes.items()) if item.kind == kind]
    lines += ["", _table(["種類", "ID", "名前", "姿", "説明"], rows), "", "全体の遷移は [遷移図](Images/Flow.png) にあります。"]
    rows = [(f"`{id}`", f"`{state['id']}`", state["name"], f"[PNG](Images/States/{id}/{state['id']}.png)", state["memo"])
            for id, item in sorted(model.scenes.items()) if item.data["stateMachine"] for state in item.data["stateMachine"]["states"]]
    if rows:
        names = "、".join(f"[{id}](Images/States/{id}.png)" for id, item in sorted(model.scenes.items()) if item.data["stateMachine"])
        lines += ["", f"シーンのステート（第 11 章）。遷移図は {names} にあります。", "", _table(["シーン", "ID", "名前", "姿", "説明"], rows)]
    slots = [(name, item["name"], f"[PNG](Images/Toasts/{name}.png)") for name, item in data["toast"]["slots"].items() if item["enabled"]]
    if slots:
        lines += ["", "使うトーストのスロット（文は見本）:", "", _table(["番号", "名前", "姿"], slots)]
    lines += ["", "汎用ダイアログの見本は [PNG](Images/CommonDialog.png) にあります。"]
    if waiting := [name for name, item in assets.items() if item["provisional"]]:
        lines += ["", f"仮の素材: {'、'.join(f'`{name}`' for name in waiting)}。後で差し替えます。"]
    return "\n".join(lines)


def _spec(spec):
    """値の指定を、短い文にする。"""
    if "const" in spec:
        return f"`{spec['const']}`"
    if "state" in spec:
        return f"{spec['state']} の今のステート"
    place = f"選んだもの `{spec['selection']}`" if "selection" in spec else spec.get("table", "")
    return f"{place} の `{spec['column']}`" if place and "column" in spec else place or f"`{spec['column']}`"


def _call(item):
    """(引数, 結果) を、短い文にする。"""
    given = "、".join(f"`{name}` = {_spec(spec)}" for name, spec in item["arguments"].items())
    return given or "なし", "なし" if item["results"] is None else "、".join(f"`{name}`" for name in dict.fromkeys([*item["results"], FAILED]))


def _read(document, element):
    """テーブルから読む部品の、一覧に示す内容。条件の詳細は、シーンの JSON に任せる。"""
    data = element["data"]
    source = data["from"]
    if "bind" in element:
        shown = "、".join(f"`{name}` ← `{column}`" for name, column in element["bind"].items())
        rows = [f"`{item['column']}` {item['is']} {_spec(item['value'])}" for item in source["where"]]
        rows += [f"`{item['column']}` の{'降順' if item['descending'] else '昇順'}" for item in source["orderBy"]]
    else:
        shown, rows = f"`{data['value']}`" if "value" in data else data["format"].replace("\n", " "), [_spec(source["key"])] if "key" in source else []
    return source["table"], f"{document.id} / {element['id']}", shown, "、".join(rows), element.get("selection") or ""


def _points(model):
    """プログラムの側で作る処理と、渡す情報の一覧。"""
    calls, branches, events, shown, read, spoken, users = [], [], [], [], [], [], {}
    overrides = [(document, None, f"{use['layout']} の {id}", actions) for document in model.scenes.values()
                 for use in document.data.get("layouts", ()) for id, actions in use["overrides"].items()]
    for document in sorted(model.scenes.values(), key=lambda item: (SCENE_KINDS.index(item.kind), item.id)):
        written = [(document, element and element["id"], start["id"], actions) for element, _, start, actions in starts(document)]
        for owner, element, start, actions in written + [item for item in overrides if item[0] is document]:
            spot = f"{owner.id} / {element or '-'} / {start}"
            for _, items in action_lists(actions, ()):
                for item in items:
                    if item["action"] == "RuntimeCall":
                        calls.append((item["name"], spot, *_call(item), "待つ" if item["wait"] else "待たない", item["memo"]))
                    elif item["action"] == "Branch":
                        branches += [(spot, case["name"], case["memo"]) for case in item["cases"]]
                    elif item["action"] in ("ShowToast", "OpenCommonDialog"):
                        said = [item] if item["action"] == "ShowToast" else [item["title"] or {}, item["message"], *item["buttons"]]
                        spoken += [(part["key"], spot, part["text"]) for part in said if part.get("key")]
        for _, _, start, _ in starts(document):
            if start["event"] == "RuntimeEvent":
                events.append((start["name"], document.id, start["memo"]))
    for document in (*sorted(model.scenes.values(), key=lambda item: item.id), *sorted(model.prefabs.values(), key=lambda item: item.id)):
        for _, element in elements(document):
            if data := element["data"]:
                if tabled(element):
                    read.append(_read(document, element))
                    continue
                shown.append((data["key"], data["valueType"], f"{document.id} / {element['id']}", "、".join(f"`{name}`" for name in data["indexKeys"]), data["memo"]))
                for name in data["indexKeys"]:
                    users.setdefault(name, []).append(f"{document.id} / {element['id']}")
    makers = index_keys(model)
    numbers = [(f"`{name}`", "、".join(f"{document.id} / {element['id']}" for document, element in makers.get(name, ())), "、".join(users.get(name, ())))
               for name in sorted({*makers, *users})]
    parts = []
    for title, head, rows in (
            ("プログラムが行う処理（`RuntimeCall`）", ["名前", "場所（シーン / 部品 / きっかけ）", "引数", "結果", "完了", "内容"], calls),
            ("プログラムが選ぶ分岐（`Branch`）", ["場所（シーン / 部品 / きっかけ）", "行き先", "条件"], branches),
            ("プログラムが知らせる出来事（`RuntimeEvent`）", ["名前", "シーン", "説明"], events),
            ("プログラムが渡す情報（`data`）", ["`key`", "型", "場所", "使う番号", "説明"], shown),
            ("テーブルから読む表示（`data.from`）", ["テーブル", "場所", "内容", "行", "選んだもの"], read),
            ("選んだもの（`selections`）", ["名前", "テーブル", "始めの値", "説明"],
             [(f"`{name}`", item["table"], "先頭の行" if item["initial"] == "First" else "なし", item["memo"]) for name, item in model.project.data["selections"].items()]),
            ("選んだ番号（`indexKey`）", ["名前", "番号を入れる部品", "番号で内容が決まる部品"], numbers),
            ("プログラムが決める、トーストと汎用ダイアログの文（`key`）", ["`key`", "場所（シーン / 部品 / きっかけ）", "見本の文"], spoken)):
        parts += [f"### {title}", "", _table(head, rows) if rows else "このプロジェクトにはありません。", ""]
    return "\n".join(parts).rstrip()


def write(model, assets):
    """assets は、指示書に含める素材。"""
    text = (FOLDER / "README.md").read_text("utf-8")
    for key, value in dict(title=model.project.data["name"] or "画面", easing=(FOLDER / "Easing.md").read_text("utf-8").rstrip(),
                           overview=_overview(model, assets), points=_points(model)).items():
        text = text.replace("{{" + key + "}}", value)
    return text.encode()
