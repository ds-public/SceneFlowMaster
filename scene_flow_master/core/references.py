"""制作データの中の、ID による参照。"""

from dataclasses import dataclass

from .forms import joined, located, marked
from .model import Document, elements


@dataclass(frozen=True)
class Reference:
    document: Document
    path: tuple
    kind: str
    name: str

    @property
    def place(self):
        """診断と refs で示す場所。"""
        return self.document.place | located(self.document.data, self.path)

    @property
    def full_path(self):
        return joined(self.path)


def references(model, document):
    """1 つの文書からの参照を順に返す。指定のない参照は含まない。既定値を省いた内容でもよい。"""
    for path, kind, name in marked(model.schemas[document.kind], document.data, "x-ref"):
        if name is None or (kind == "move" and name in ("Auto", "None")):
            continue
        yield Reference(document, path, "element" if kind == "move" else kind, name)
    # 画像を表す見本の値は、Schema では参照と分からない
    for path, element in elements(document):
        data = element.get("data")
        if data and data["valueType"] == "Image" and data.get("sample") is not None:
            yield Reference(document, (*path, "data", "sample"), "asset:Image", data["sample"])
        for spot, name, value in published_values(element):
            component = model.components.get(element.get("component") or element.get("itemComponent"))
            item = component and component.data.get("properties", {}).get(name)
            if item and item["valueType"] == "Image" and isinstance(value, str):
                yield Reference(document, (*path, *spot), "asset:Image", value)


def published_values(element):
    """再利用する部品が公開した項目への値を (場所, 項目の名前, 値) で返す。"""
    if element["type"] == "Component":
        for name, value in element.get("overrides", {}).items():
            yield ("overrides", name), name, value
    elif element["type"] == "ListView":
        for index, item in enumerate(element.get("sampleItems", ())):
            for name, value in item.get("values", {}).items():
                yield ("sampleItems", index, "values", name), name, value


def all_references(model):
    for document in model.documents():
        yield from references(model, document)
