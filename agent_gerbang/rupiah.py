"""Indonesian number format: dots group thousands, a comma marks decimals."""

import math
from decimal import ROUND_HALF_UP, Decimal


def _periksa_angka(nilai):
    if isinstance(nilai, bool) or not isinstance(nilai, (int, float, Decimal)):
        raise TypeError(f"bukan angka: {nilai!r}")
    if isinstance(nilai, float) and not math.isfinite(nilai):
        raise ValueError(f"angka tidak terhingga: {nilai!r}")


def format_angka(nilai):
    """1234567.5 -> '1.234.567,50'; whole numbers get no decimals."""
    _periksa_angka(nilai)
    d = Decimal(str(nilai)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    negatif = d < 0
    d = abs(d)
    bulat = int(d)
    sen = int((d - bulat) * 100)
    teks = f"{bulat:,}".replace(",", ".")
    if sen:
        teks += f",{sen:02d}"
    return ("-" if negatif else "") + teks


def format_rupiah(nilai):
    """250000 -> 'Rp 250.000'; -5000 -> '-Rp 5.000'."""
    teks = format_angka(nilai)
    if teks.startswith("-"):
        return "-Rp " + teks[1:]
    return "Rp " + teks
