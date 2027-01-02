"""図のコンテナの操作。documents/05-GuiSpecification.md 第 2.4 節。

フロー編集と、ステートグラフの画面に混ぜて使う。中に入れるものの違いは、使う側が次のもので決める。

- view: 図。project: 開いているプロジェクト
- apply(操作列, 履歴に示す文)、run(入力の画面)、refresh()
- boxes: 今のコンテナの並び。box_key: 中のものの ID を並べた項目。members: 入れられるものの ID の並び
- box_items(並び): コンテナを置き換える操作。box_moves(ID の並び, 番号, **ほか): 移す操作。settle_items(): 位置のないノードを決める操作
"""

import copy

from PySide6.QtCore import QPointF

from ..core import graph
from .scene_dialogs import WordsDialog


class ContainerDesk:
    def settled(self, place):
        """新しく置く位置。設定に従って、グリッドに揃える。"""
        return tuple(self.view.near(value) for value in place) if self.view.snap else place

    def container_at(self, place):
        """制作データの座標の点を含む、開いたコンテナの番号。"""
        item = self.view.container_at(QPointF(place[0], -place[1]))
        return item.index if item and not item.closed else None

    def container_of(self, id):
        """id の入っているコンテナの番号。なければ None。"""
        return next((index for index, item in enumerate(self.boxes) if id in item[self.box_key]), None)

    def group(self):
        """選んだものを、新しいコンテナにまとめる。名前と説明は、後から変える。"""
        ids = [id for id in self.members if id in self.view.chosen_nodes]
        if ids and self.regroup(ids, None, "コンテナにまとめる", name="コンテナ"):
            self.view.choose(container=len(self.boxes) - 1)

    def new_container(self, place):
        """空のコンテナを、place を左上の角として加える。名前と説明は、後から変える。"""
        found = copy.deepcopy(self.boxes)
        found.append({"name": "コンテナ", "position": [round(value) for value in self.settled(place)], "size": list(graph.EMPTY), self.box_key: []})
        if self.apply([self.box_items(found)], "コンテナを追加する"):
            self.view.choose(container=len(found) - 1)

    def resize_container(self, index, place, size):
        if not self.set_container(index, dict(position=[round(value) for value in place], size=[round(value) for value in size]), "コンテナの大きさを変える"):
            self.refresh()

    def regroup(self, ids, index=None, label="コンテナの中身を変える", **new):
        return self.apply([*self.settle_items(), self.box_moves(ids, index, **new)], label)

    def set_container(self, index, values, label):
        found = copy.deepcopy(self.boxes)
        found[index] |= values
        return self.apply([*self.settle_items(), self.box_items(found)], label)

    def toggle_container(self, index):
        closed = self.boxes[index]["closed"]
        self.set_container(index, dict(closed=not closed), "コンテナを開く" if closed else "コンテナを折り畳む")

    def edit_container(self, index):
        data = self.boxes[index]
        dialog = WordsDialog(self, "コンテナの名前と説明を変える", "決定", data["name"], data["memo"])
        if self.run(dialog):
            self.set_container(index, dialog.answer, "コンテナの名前と説明を変える")

    def delete_container(self, index):
        found = copy.deepcopy(self.boxes)
        del found[index]
        self.apply([self.box_items(found)], "コンテナを解く")

    # ---- 右クリックのメニュー。add は (文, 説明, 動作, 使えるか) で項目を加える関数

    def member_entries(self, add, id):
        """ノードのメニューの、コンテナの項目。"""
        word, own = self.view.member_word, self.container_of(id)
        chosen = [name for name in self.members if name in self.view.chosen_nodes]
        add("コンテナにまとめる", f"選んでいる{word}を、新しいコンテナにまとめます", self.group)
        for index, box in enumerate(self.boxes):
            if index != own:
                add(f"「{box['name'] or 'コンテナ'}」に入れる", f"選んでいる{word}を、このコンテナに入れます。位置は変わりません", lambda index=index: self.regroup(chosen, index))
        if own is not None:
            add("コンテナから出す", f"選んでいる{word}を、コンテナから出します。位置は変わりません", lambda: self.regroup(chosen))

    def container_entries(self, add, item):
        """コンテナのメニュー。"""
        word, index = self.view.member_word, item.index
        add("開く" if item.closed else "折り畳む", f"中の{word}を隠して小さく示すか、元の大きさで示します", lambda: self.toggle_container(index))
        add("名前と説明を変える…", "コンテナの名前と説明を変えます", lambda: self.edit_container(index))
        add("大きさを中身に合わせる", f"枠を、中の{word}がちょうど収まる大きさに戻し、{word}に合わせて変わるようにします",
            lambda: self.set_container(index, dict(size=None), "コンテナの大きさを中身に合わせる"), item.data["size"] is not None and bool(item.members))
        add("コンテナを解く", f"枠だけを削除します。中の{word}は残ります", lambda: self.delete_container(index))

    def add_container_entry(self, add, place):
        """何もない所のメニューの項目。"""
        add("コンテナを追加", f"{self.view.member_word}をまとめる空のコンテナを、ここに追加します。{self.view.member_word}をドラッグして入れます",
            lambda: self.new_container(place), self.view.container_at(QPointF(place[0], -place[1])) is None)
