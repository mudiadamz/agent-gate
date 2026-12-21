"""Shared test fixtures."""

import copy

KEBIJAKAN_UJI = {
    "bawaan": "tolak",
    "pemutus_sirkuit": {"maks_gagal_identik": 3},
    "sembunyikan_args": ["token"],
    "aturan": [
        {"tool": "baca_*", "aksi": "izinkan"},
        {"tool": "kirim_email_massal", "aksi": "tolak", "alasan": "email massal dilarang"},
        {
            "tool": "bayar",
            "aksi": "izinkan",
            "batas": {"jumlah": {"maks": 100000, "satuan": "rupiah"}},
        },
        {
            "tool": "transfer",
            "aksi": "izinkan",
            "batas": {"jumlah": {"maks": 5000000, "satuan": "rupiah", "jika_lebih": "tolak"}},
        },
        {"tool": "hapus_*", "aksi": "minta_persetujuan"},
        {"tool": "drop_*", "aksi": "minta_persetujuan"},
        {"tool": "git_push", "aksi": "izinkan"},
        {
            "tool": "git_push",
            "jika_args": {"branch": ["main", "master"]},
            "aksi": "minta_persetujuan",
            "alasan": "push ke main selalu butuh persetujuan manusia",
        },
        {"tool": "panggil_api", "aksi": "izinkan"},
    ],
}


def kebijakan(**ubah):
    """A fresh copy of the test policy, with top-level keys overridden."""
    salinan = copy.deepcopy(KEBIJAKAN_UJI)
    salinan.update(ubah)
    return salinan
