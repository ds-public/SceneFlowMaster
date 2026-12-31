"""シーンの一覧のグループ。図を整理するコンテナとは別のもので、遷移や指示書には影響しない。

FlowView.json の sceneGroups に、1 つずつ、属する種類、外側のグループ、直接入っているシーンを書く。
同じ場所のグループの順は、配列の順とする。シーンの順は、order に従う。
"""

from .model import ordered


def listed(model, kind=None):
    """グループの内容を、書いてある順に返す。"""
    return [item for item in model.view.data.get("sceneGroups", ()) if kind in (None, item["kind"])]


def find(model, id):
    return next((item for item in listed(model) if item["id"] == id), None)


def of(model, scene):
    """シーンの入っているグループの ID。なければ None。"""
    return next((item["id"] for item in listed(model) if scene in item.get("scenes", ())), None)


def under(model, id, outer):
    """グループ id が、outer と同じか、その中にあるか。"""
    while id is not None and id != outer:
        id = (find(model, id) or {}).get("parent")
    return id is not None


def tree(model, kind):
    """外側のグループの ID から、すぐ中のグループと、すぐ中のシーンを得る 2 つの辞書。最も外側は None とする。"""
    inner, members = {}, {}
    for item in listed(model, kind):
        inner.setdefault(item.get("parent"), []).append(item)
    owner = {scene: item["id"] for item in listed(model, kind) for scene in item.get("scenes", ())}
    for document in ordered(model, kind):
        members.setdefault(owner.get(document.id), []).append(document)
    return inner, members


def arranged(model, kind):
    """シーンを、一覧に示す順に並べる。それぞれの場所で、グループを先に、シーンを後に置く。"""
    inner, members = tree(model, kind)

    def visit(id):
        for item in inner.get(id, ()):
            yield from visit(item["id"])
        yield from members.get(id, ())
    return list(visit(None))


def path(model, id):
    """外側から順に並べた、画面に示す名前。"""
    names = []
    while item := id and find(model, id):
        names.insert(0, item.get("name") or item["id"])
        id = item.get("parent")
    return " / ".join(names)
