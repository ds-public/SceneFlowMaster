"""制作データの全体。内容は、既定値を補った形で持つ。"""

from dataclasses import dataclass, field

SCENE_KINDS = ("Screen", "Layout", "Dialog")


@dataclass(frozen=True)
class Document:
    """1 つの JSON ファイル。id は、シーンとプレハブだけが持つ。"""

    kind: str
    file: str
    data: dict
    id: str | None = None

    @property
    def place(self):
        """診断の場所。"""
        return dict(file=self.file) | (dict(scene=self.id) if self.kind in SCENE_KINDS else {})


@dataclass
class Model:
    project: Document
    scenes: dict = field(default_factory=dict)
    prefabs: dict = field(default_factory=dict)
    styles: Document = None
    assets: Document = None
    view: Document = None
    # 文書の種類ごとの JSON Schema
    schemas: dict = field(default_factory=dict)
    # 実データのテーブル。使わなければ None、読めなければ、その理由を示す Problem とする
    tables: object = None
    # 確認用データ。using は、既定の代わりに使うものの ID で、空文字なら、どれも使わない
    tests: dict = field(default_factory=dict)
    using: str | None = None

    def documents(self):
        yield self.project
        yield from self.scenes.values()
        yield from self.prefabs.values()
        yield from (self.styles, self.assets, self.view)
        yield from self.tests.values()

    @property
    def test(self):
        """今、使っている確認用データ。なければ None。"""
        return self.tests.get(self.project.data.get("testData") if self.using is None else self.using)

    def exists(self, kind, name):
        """x-ref の種別と ID で示すものがあるか。"""
        kind, _, detail = kind.partition(":")
        match kind:
            case "asset":
                found = self.assets.data["assets"].get(name)
                return found is not None and found["kind"] == detail
            case "style":
                return name in self.styles.data["styles"]
            case "tween-preset":
                return name in self.styles.data["tweenPresets"]
            case "prefab":
                return name in self.prefabs
            case "input":
                return name in self.project.data["inputs"]
            case "selection":
                return name in self.project.data["selections"]
            case "test-data":
                return name in self.tests
            case "scene":
                return name in self.scenes
        return name in self.scenes and self.scenes[name].kind.lower() == kind


def ordered(model, kind):
    """1 つの種類のシーンを、一覧に示す順に並べる。順を決めていないものは後に置き、開始スクリーン、ID の順とする。"""
    order = model.view.data.get("order", ())
    known, first = {id: index for index, id in reversed(list(enumerate(order)))}, model.project.data.get("startScreen")
    return sorted((item for item in model.scenes.values() if item.kind == kind), key=lambda item: (known.get(item.id, len(order)), item.id != first, item.id))


def elements(document):
    """UI 部品を、階層の順に (場所, 部品) で返す。"""
    if document.kind == "Prefab":
        yield from _tree(("root",), document.data["root"])
    else:
        for index, item in enumerate(document.data.get("elements", ())):
            yield from _tree(("elements", index), item)


def _tree(path, element):
    yield path, element
    for index, item in enumerate(element.get("children", ())):
        yield from _tree((*path, "children", index), item)


def select_groups(document):
    """1 つだけを選ぶ部品の ID をキーとする、グループ。タブビューの中のタブは、そのタブビューで 1 つのグループとする。"""
    views, found = {}, {}
    for path, element in elements(document):
        if element["type"] == "TabView":
            views[path] = element["id"]
        elif element["type"] in ("TabButton", "RadioButton"):
            view = views.get(path[:-2])
            found[element["id"]] = (element["type"], "TabView", view) if view else (element["type"], "group", element["group"])
    return found


def index_keys(model):
    """選んだ番号の名前をキーとする、それを渡す部品の (文書, 部品) の一覧。"""
    found = {}
    for document in (*model.scenes.values(), *model.prefabs.values()):
        for _, element in elements(document):
            if key := element.get("indexKey"):
                found.setdefault(key, []).append((document, element))
    return found
