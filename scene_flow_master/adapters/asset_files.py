"""素材のファイルが読めるかの確認。"""

from io import BytesIO

from PIL import Image, ImageFont

from ..core.problem import Problem


def check(project):
    """素材の一覧にあるファイルを調べ、問題を順に返す。"""
    document = project.model.assets
    for name, item in document.data["assets"].items():
        place = dict(file=document.file, path=f"assets.{name}.path", value=item["path"])
        try:
            raw = project.bytes(item["path"])
        except OSError:
            raw = None
        if raw is None:
            yield Problem("MISSING_FILE", f"素材 {name} のファイルがありません。", **place)
            continue
        try:
            readable(item["kind"], raw)
        except Exception as exc:
            yield Problem("INVALID_ASSET", f"素材 {name} のファイルを読み込めません。{exc}", **place)
        if item.get("license") and item["license"] not in project.files:
            yield Problem("MISSING_FILE", f"素材 {name} のライセンスの文書がありません。", file=document.file,
                          path=f"assets.{name}.license", value=item["license"])


def readable(kind, raw):
    """読めなければ例外とする。音は、先頭の形式だけを確かめる。"""
    if kind == "Image":
        with Image.open(BytesIO(raw), formats=["PNG"]) as image:
            image.load()
    elif kind == "Font":
        ImageFont.truetype(BytesIO(raw), 16)
    elif not (raw[:4] == b"RIFF" and raw[8:12] == b"WAVE") and raw[:4] != b"OggS":
        raise ValueError("WAV か Ogg にしてください")
