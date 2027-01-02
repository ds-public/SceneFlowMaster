"""GUI と CLI で共有する診断。"""

# エラーコードと終了コードの対応。documents/04-CliSpecification.md 第 6 章と一致させる
EXIT_CODES = {
    "INTERNAL_ERROR": 1,
    "MISSING_DEPENDENCY": 1,
    "INVALID_ARGUMENT": 2,
    "INVALID_JSON": 3,
    "INVALID_VALUE": 3,
    "INVALID_ID": 3,
    "DUPLICATE_ID": 3,
    "UNKNOWN_ID": 3,
    "MISSING_FILE": 3,
    "INVALID_ASSET": 3,
    "TABLES_NOT_FOUND": 3,
    "UNKNOWN_TABLE": 3,
    "UNKNOWN_COLUMN": 3,
    "VALUE_TYPE_MISMATCH": 3,
    "DATA_CYCLE": 3,
    "CALL_SIGNATURE_MISMATCH": 3,
    "UNKNOWN_ASSET_IN_TABLE": 3,
    "START_SCREEN_NOT_SET": 3,
    "LAYOUT_NOT_LISTED": 3,
    "EMPTY_BRANCH": 3,
    "DIALOG_CANNOT_CLOSE": 3,
    "UNSUPPORTED_VERSION": 3,
    "TOAST_SLOT_DISABLED": 3,
    "COMMON_DIALOG_OVERFLOW": 3,
    "REFERENCE_IN_USE": 3,
    "ELEMENT_LOCKED": 3,
    "EXPECTATION_FAILED": 3,
    "STRICT_WARNING": 3,
    "READ_FAILED": 4,
    "WRITE_FAILED": 4,
    "SESSION_LOCKED": 5,
    "SESSION_BUSY": 5,
    "RECOVERY_REQUIRED": 5,
    "EXTERNAL_MODIFICATION": 6,
    "CONFIRMATION_REQUIRED": 7,
    "IMAGE_DIFFERENCE": 8,
    "CANCELLED": 130,
}


class Problem(Exception):
    """処理を止める問題。place には、場所を表す項目を必要な分だけ渡す。"""

    PLACES = ("operation", "file", "scene", "element", "path", "value")

    def __init__(self, code, message, **place):
        super().__init__(message)
        unknown = place.keys() - set(self.PLACES)
        if unknown:
            raise TypeError(f"診断にない項目です {sorted(unknown)}")
        self.code = code
        self.message = message
        self.place = place

    def diagnostic(self):
        return dict(code=self.code, message=self.message) | {
            key: self.place[key] for key in self.PLACES if key in self.place}


class Problems(Exception):
    """複数の問題をまとめて返す。data には、失敗しても返す結果を渡せる。"""

    def __init__(self, items, data=None):
        super().__init__(f"{len(items)} 件の問題があります。")
        self.items = list(items)
        self.data = data
