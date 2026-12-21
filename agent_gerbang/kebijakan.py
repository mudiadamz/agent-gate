"""Load and validate a policy. Strict on purpose: a typo must not weaken it."""

import json
import math
import os

IZINKAN = "izinkan"
TOLAK = "tolak"
MINTA_PERSETUJUAN = "minta_persetujuan"
AKSI = (IZINKAN, TOLAK, MINTA_PERSETUJUAN)

KUNCI_ATAS = {"bawaan", "audit_log", "pemutus_sirkuit", "sembunyikan_args", "aturan", "keterangan"}
KUNCI_ATURAN = {"tool", "aksi", "alasan", "batas", "jika_args", "keterangan"}
KUNCI_BATAS = {"maks", "satuan", "jika_lebih"}
SATUAN = ("rupiah",)


class KebijakanError(ValueError):
    """The policy file or dict is missing, unreadable or invalid."""


def muat(sumber):
    """Return (policy dict, base folder for relative paths)."""
    if isinstance(sumber, (str, os.PathLike)):
        path = os.fspath(sumber)
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            raise KebijakanError(f"file kebijakan tidak ditemukan: {path}") from None
        except json.JSONDecodeError as e:
            raise KebijakanError(
                f"file kebijakan bukan JSON yang valid ({path}, baris {e.lineno} kolom {e.colno}): {e.msg}"
            ) from None
        except (OSError, UnicodeDecodeError) as e:
            raise KebijakanError(f"file kebijakan tidak bisa dibaca ({path}): {e}") from None
        dasar = os.path.dirname(os.path.abspath(path))
    elif isinstance(sumber, dict):
        data = json.loads(json.dumps(sumber))  # deep copy, and proves it is plain JSON
        dasar = os.getcwd()
    else:
        raise KebijakanError("kebijakan harus berupa path file JSON atau dict")
    validasi(data)
    return data, dasar


def _angka(nilai):
    return (not isinstance(nilai, bool) and isinstance(nilai, (int, float))
            and math.isfinite(nilai))


def _kunci_asing(data, boleh, tempat):
    asing = sorted(set(data) - boleh)
    if asing:
        raise KebijakanError(
            f"kunci tidak dikenal di {tempat}: {', '.join(asing)} (yang boleh: {', '.join(sorted(boleh))})"
        )


def validasi(data):
    if not isinstance(data, dict):
        raise KebijakanError("kebijakan harus berupa objek JSON {...}")
    _kunci_asing(data, KUNCI_ATAS, "kebijakan")

    bawaan = data.get("bawaan", TOLAK)
    if bawaan not in AKSI:
        raise KebijakanError(f"'bawaan' tidak dikenal: {bawaan!r} (pilih: {', '.join(AKSI)})")

    log = data.get("audit_log")
    if log is not None and (not isinstance(log, str) or not log):
        raise KebijakanError("'audit_log' harus berupa path (teks)")

    sirkuit = data.get("pemutus_sirkuit", {})
    if not isinstance(sirkuit, dict):
        raise KebijakanError("'pemutus_sirkuit' harus berupa objek")
    _kunci_asing(sirkuit, {"maks_gagal_identik"}, "pemutus_sirkuit")
    maks = sirkuit.get("maks_gagal_identik", 3)
    if isinstance(maks, bool) or not isinstance(maks, int) or maks < 1:
        raise KebijakanError("'maks_gagal_identik' harus bilangan bulat >= 1")

    rahasia = data.get("sembunyikan_args", [])
    if not isinstance(rahasia, list) or not all(isinstance(k, str) for k in rahasia):
        raise KebijakanError("'sembunyikan_args' harus berupa daftar nama argumen")

    if "aturan" not in data:
        raise KebijakanError("kebijakan wajib punya daftar 'aturan'")
    aturan = data["aturan"]
    if not isinstance(aturan, list):
        raise KebijakanError("'aturan' harus berupa daftar [...]")
    for nomor, satu in enumerate(aturan, start=1):
        _validasi_aturan(satu, nomor)


def _validasi_aturan(aturan, nomor):
    tempat = f"aturan #{nomor}"
    if not isinstance(aturan, dict):
        raise KebijakanError(f"{tempat} harus berupa objek")
    _kunci_asing(aturan, KUNCI_ATURAN, tempat)
    if not isinstance(aturan.get("tool"), str) or not aturan["tool"]:
        raise KebijakanError(f"{tempat} wajib punya 'tool' (nama atau pola, misal 'hapus_*')")
    if aturan.get("aksi") not in AKSI:
        raise KebijakanError(f"{tempat}: 'aksi' tidak dikenal: {aturan.get('aksi')!r} (pilih: {', '.join(AKSI)})")
    if "alasan" in aturan and not isinstance(aturan["alasan"], str):
        raise KebijakanError(f"{tempat}: 'alasan' harus berupa teks")

    jika = aturan.get("jika_args", {})
    if not isinstance(jika, dict):
        raise KebijakanError(f"{tempat}: 'jika_args' harus berupa objek")

    batas = aturan.get("batas", {})
    if not isinstance(batas, dict):
        raise KebijakanError(f"{tempat}: 'batas' harus berupa objek")
    for nama, b in batas.items():
        tempat_b = f"{tempat}, batas '{nama}'"
        if not isinstance(b, dict):
            raise KebijakanError(f"{tempat_b} harus berupa objek")
        _kunci_asing(b, KUNCI_BATAS, tempat_b)
        if not _angka(b.get("maks")):
            raise KebijakanError(f"{tempat_b}: 'maks' wajib berupa angka")
        if b.get("jika_lebih", MINTA_PERSETUJUAN) not in (MINTA_PERSETUJUAN, TOLAK):
            raise KebijakanError(f"{tempat_b}: 'jika_lebih' harus 'minta_persetujuan' atau 'tolak'")
        if "satuan" in b and b["satuan"] not in SATUAN:
            raise KebijakanError(f"{tempat_b}: 'satuan' tidak dikenal: {b['satuan']!r}")
