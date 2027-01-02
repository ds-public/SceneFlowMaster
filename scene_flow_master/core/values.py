"""JSON に書いた値の扱い。"""

from decimal import Decimal


def plain(value):
    """JSON の数を、列の値と比べられる形にする。"""
    return (int(value) if value == value.to_integral_value() else float(value)) if isinstance(value, Decimal) else value
