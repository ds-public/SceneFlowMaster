"""CLI の入口。sfm.bat から `-m scene_flow_master` で呼び出す。"""

from .bootstrap import main

if __name__ == "__main__":
    raise SystemExit(main())
