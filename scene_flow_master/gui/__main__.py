"""GUI の入口。sfm-gui.bat から `-m scene_flow_master.gui` で呼び出す。"""

from ..bootstrap import gui_main

if __name__ == "__main__":
    raise SystemExit(gui_main())
