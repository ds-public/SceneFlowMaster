"""制作データの編集。操作の共通の土台で、既定値を省いた内容（保存する形）を書き換える。

書き換えるたびに変えた部分だけを形式と照らし、最後に全体を読み直して確かめる。
"""

import copy

from ..adapters import json_io
from ..adapters.project import Project, asset_paths
from ..core import forms
from ..core.ids import check_id
from ..core.model import SCENE_KINDS, Document, Model, elements
from ..core.problem import Problem, Problems
from ..core.references import all_references
from ..core.stage import Stage

FOLDERS = {kind: f"Scenes/{kind}s" for kind in SCENE_KINDS} | {"Component": "Components"}


def merge(target, values):
    """書いた項目だけを変える。入れ子の項目も同じとし、配列は全体を置き換える。null は既定に戻す。"""
    for key, value in values.items():
        if value is None:
            target.pop(key, None)
        elif isinstance(value, dict):
            inner = target.get(key)
            target[key] = merge(inner if isinstance(inner, dict) else {}, value)
        else:
            target[key] = copy.deepcopy(value)
    return target


def walk(element):
    """部品と、その子孫。"""
    yield element
    for item in element.get("children", ()):
        yield from walk(item)


def numbered(name, used):
    """used と重ならない名前。重なるときは番号を付ける。used は、小文字に揃えた集合。"""
    result, number = name, 2
    while result.casefold() in used:
        result = f"{name[:60]}_{number}"
        number += 1
    used.add(result.casefold())
    return result


class Key(str):
    """値ではなく、項目の名前としての参照。場所の最後に使う。"""


class Edit:
    """project を書き換える。fixed なら、書き換えた結果を作るときに、ファイルを読み直さない。"""

    def __init__(self, project, fixed=False):
        self.project, self.fixed = project, fixed
        old = project.model

        def copied(document):
            return Document(document.kind, document.file, copy.deepcopy(project.saved(document)), document.id)
        self.model = Model(copied(old.project), {name: copied(item) for name, item in old.scenes.items()},
                           {name: copied(item) for name, item in old.components.items()},
                           copied(old.styles), copied(old.assets), copied(old.view), old.schemas)
        self.renamed, self.confirmations, self.operation = [], [], None
        # 新しく置く素材のファイル
        self.assets = {}

    # ---- 問題の報告

    def problem(self, code, message, document=None, **place):
        spot = {} if document is None else document.place
        if self.operation is not None:
            spot = dict(operation=self.operation) | spot
        return Problem(code, message, **spot, **place)

    def confirm(self, message, document=None, **place):
        """--confirm が必要な影響を記録する。"""
        self.confirmations.append(self.problem("CONFIRMATION_REQUIRED", message, document, **place))

    def check(self, document, path=()):
        """書き換えた部分が、形式に合うかを確かめる。"""
        found = []
        place = document.place if self.operation is None else dict(operation=self.operation) | document.place
        if not json_io.check_part(document.kind, document.data, path, found.append, **place):
            raise Problems(found)

    # ---- 対象を探す

    def scene(self, id):
        if id not in self.model.scenes:
            raise self.problem("UNKNOWN_ID", f"シーン {id} は存在しません。", value=id)
        return self.model.scenes[id]

    def component(self, id):
        if id not in self.model.components:
            raise self.problem("UNKNOWN_ID", f"再利用する部品 {id} は存在しません。", value=id)
        return self.model.components[id]

    def owner(self, item):
        """操作の scene か component が示す文書。"""
        if ("scene" in item) == ("component" in item):
            raise self.problem("INVALID_VALUE", "scene と component の、どちらか 1 つを指定してください。")
        return self.scene(item["scene"]) if "scene" in item else self.component(item["component"])

    def find(self, document, id):
        """部品の場所と内容。"""
        for path, element in elements(document):
            if element["id"] == id:
                return path, element
        raise self.problem("UNKNOWN_ID", f"部品 {id} は存在しません。", document, value=id)

    def siblings(self, document, path):
        """場所が示す部品の、入っている配列。"""
        value = document.data
        for key in path[:-1]:
            value = value[key]
        return value

    # ---- ロック

    def guard(self, document, path=()):
        """文書か、path までの部品がロックされていれば止める。"""
        value, name = document.data, None
        for key in (None, *path):
            value = value if key is None else value[key]
            if isinstance(value, dict) and value.get("locked"):
                name = value.get("id")
                raise self.problem("ELEMENT_LOCKED", f"{name or document.id} はロックされています。", document,
                                   **({} if name is None else dict(element=name)))

    def guard_inside(self, document, element):
        """ロックした子孫を含む部品を、取り除けないようにする。"""
        for item in walk(element):
            if item.get("locked"):
                raise self.problem("ELEMENT_LOCKED", f"{item['id']} はロックされています。", document, element=item["id"])

    # ---- 配置

    def filled(self, scenes=None):
        """既定値を補った、今の内容。scenes を指定すると、そのシーンだけを含める。"""
        def filled(item):
            return Document(item.kind, item.file, json_io.filled(item.kind, item.data), item.id)
        model = self.model
        return Model(filled(model.project), {item.id: filled(item) for item in (model.scenes.values() if scenes is None else scenes)},
                     {name: filled(item) for name, item in model.components.items()},
                     filled(model.styles), filled(model.assets), filled(model.view), model.schemas)

    def stage(self, document):
        """初期の広さで展開した、今の配置。"""
        shown = self.filled([] if document.kind == "Component" else [document])
        target = shown.components[document.id] if document.kind == "Component" else shown.scenes[document.id]
        return Stage(shown, target, shown.project.data["resolution"]["size"], hidden=True)

    # ---- 参照

    def places(self, kinds, name, document=None):
        """(文書, 値の場所) の一覧。document を指定すると、その文書の中だけを探す。"""
        return [(item.document, item.path) for item in all_references(self.model)
                if item.name == name and item.kind.partition(":")[0] in kinds and (document is None or item.document is document)]

    def element_places(self, document, name):
        """部品への参照。ほかのシーンからの移動先と、トーストの文の置き換えも含める。"""
        found = self.places({"element"}, name, document)
        if document.kind == "Component":
            return found
        for other in self.model.scenes.values():
            for path, element in elements(other):
                for side, move in element.get("navigation", {}).items():
                    if isinstance(move, dict) and (move["scene"], move["element"]) == (document.id, name):
                        found.append((other, (*path, "navigation", side, "element")))
            if document.kind == "Toast":
                found += [(other, (*path, "text", Key(name))) for path, item in _objects(other.data)
                          if item.get("action") == "ShowToast" and item["toast"] == document.id and name in item.get("text", {})]
        return found

    def replace(self, places, old, new):
        """参照を書き換える。ID の変更だけは、ロックした対象の参照も直す。"""
        for document, path in places:
            value = self.siblings(document, path)
            if isinstance(path[-1], Key):
                # 項目の順は保つ
                items = [(new if key == old else key, item) for key, item in value.items()]
                value.clear()
                value.update(items)
            else:
                value[path[-1]] = new

    def refuse_used(self, places, label):
        if places:
            document, path = places[0]
            spot = forms.located(document.data, path)
            where = " ".join([document.id or document.file, *map(str, spot.values())])
            more = f"など {len(places)} か所" if len(places) > 1 else ""
            raise self.problem("REFERENCE_IN_USE", f"{label}は、{where} {more}から参照されているため、削除できません。", document, **spot)

    # ---- 名前

    def new_name(self, id, names, label):
        try:
            check_id(id)
        except Problem as exc:
            raise self.problem(exc.code, exc.message, value=id) from exc
        same = next((name for name in names if name.casefold() == id.casefold()), None)
        if same is not None:
            raise self.problem("DUPLICATE_ID", f"{label} {same} がすでに存在します。", value=id)
        return id

    def used_names(self, document):
        """部品と、きっかけの ID。小文字に揃える。"""
        names = {element["id"].casefold() for _, element in elements(document)}
        triggers = {item["id"].casefold() for _, element in elements(document) for item in element.get("interactions", ())}
        return names, triggers | {item["id"].casefold() for item in document.data.get("triggers", ())}

    def rename_inside(self, element, document, to=None):
        """別の場所に入れる部品の ID を、重ならないように付け直し、互いの参照も直す。to は、根の部品の ID。"""
        names, triggers = self.used_names(document)
        mapping = {}
        for item in walk(element):
            old = item["id"]
            mapping[old] = item["id"] = numbered(to if to and item is element else old, names)
            for start in item.get("interactions", ()):
                before = start["id"]
                base = item["id"] + before[len(old):] if before.startswith(old) else before
                start["id"] = numbered(base[:64], triggers)
                self.note(document, before, start["id"])
            if not (to and item is element):
                self.note(document, old, item["id"])
        for item in walk(element):
            for side, move in item.get("navigation", {}).items():
                if isinstance(move, str) and move in mapping:
                    item["navigation"][side] = mapping[move]

    def note(self, document, old, new):
        """自動で付けた ID を、結果に示す。"""
        if old != new:
            key = "component" if document.kind == "Component" else "scene"
            self.renamed.append({"operation": self.operation, key: document.id, "from": old, "to": new})

    # ---- 結果

    def changes(self):
        """書き込む内容。形式の誤りがあれば Problems とする。"""
        found, result, known = [], {}, set()
        for document in self.model.documents():
            known.add(document.file)
            if document.data == self.project._raw.get(document.file):
                continue
            if json_io.check(document.kind, document.data, found.append, **document.place):
                data = json_io.canonical(document.kind, document.data)
                if data != self.project._raw.get(document.file):
                    result[document.file] = forms.encode(data)
        if found:
            raise Problems(found)
        gone = {document.file for document in self.project.model.documents()} - known
        same = {name.casefold(): name for name in gone}
        for file in result:
            if file.casefold() in same:
                raise Problem("INVALID_VALUE", f"大文字と小文字だけが違う名前へは、1 回で変えられません。別の ID に変えて保存してから、"
                              f"もう一度変えてください。{same[file.casefold()]} → {file}", file=file)
        # 登録を外した素材は、ファイルも消す
        unused = asset_paths(self.project.saved(self.project.model.assets)) - asset_paths(self.model.assets.data)
        return result | {file: None for file in sorted(gone | unused) if file in self.project.files} | self.assets

    def finish(self):
        """(書き込む内容, 変更後のプロジェクト) を返す。"""
        changes = self.changes()
        if not changes:
            return changes, self.project
        return changes, self.project.edited(changes) if self.fixed else Project(self.project.root, changes, self.project)


def _objects(value, path=()):
    """入れ子のオブジェクトを (場所, 内容) で返す。"""
    if isinstance(value, dict):
        yield path, value
        for key, item in value.items():
            yield from _objects(item, (*path, key))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _objects(item, (*path, index))
