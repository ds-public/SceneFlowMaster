"""見本を、試験用に写す。"""

from pathlib import Path
import shutil

SAMPLES = Path(__file__).resolve().parents[2] / "Samples"


def copied(name, root, *left_out):
    """見本を root に写す。お店は、隣のフォルダのテーブルを読むため、その出力も並べて置く。"""
    shutil.copytree(SAMPLES / name, root, ignore=shutil.ignore_patterns(".SceneFlowMaster", "Output", *left_out))
    beside(name, root)
    return root


def beside(name, root):
    tables = Path(root).parent / "ForestShopTables"
    if name == "ForestShop" and not tables.exists():
        shutil.copytree(SAMPLES / "ForestShopTables/Output", tables / "Output")
