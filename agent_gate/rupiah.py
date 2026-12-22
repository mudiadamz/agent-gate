"""Indonesian number format: dots group thousands, a comma marks decimals."""

import math
from decimal import ROUND_HALF_UP, Decimal, localcontext


def _check_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise TypeError(f"bukan angka: {value!r}")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"angka tidak terhingga: {value!r}")


def format_number(value):
    """1234567.5 -> '1.234.567,50'; whole numbers get no decimals."""
    _check_number(value)
    with localcontext() as context:
        context.prec = 400  # enough digits for any float; the default 28 raises on 10**27
        d = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        negative = d < 0
        d = abs(d)
        whole = int(d)
        cents = int((d - whole) * 100)
    text = f"{whole:,}".replace(",", ".")
    if cents:
        text += f",{cents:02d}"
    return ("-" if negative else "") + text


def format_rupiah(value):
    """250000 -> 'Rp 250.000'; -5000 -> '-Rp 5.000'."""
    text = format_number(value)
    if text.startswith("-"):
        return "-Rp " + text[1:]
    return "Rp " + text
