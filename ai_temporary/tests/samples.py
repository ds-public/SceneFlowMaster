"""見本を、試験用に写す。"""

from pathlib import Path
import shutil

SAMPLES = Path(__file__).resolve().parents[2] / "Samples"


def copied(name, root, *left_out):
    """見本を root に写す。"""
    shutil.copytree(SAMPLES / name, root, ignore=shutil.ignore_patterns(".SceneFlowMaster", "Output", *left_out))
    return root
