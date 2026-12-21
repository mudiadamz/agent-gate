"""The gate: one decision per tool call, every decision written to the audit log."""

import functools
import inspect
import json
import math
import os
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from fnmatch import fnmatchcase

from . import kebijakan as _k
from .kebijakan import IZINKAN, MINTA_PERSETUJUAN, TOLAK
from .rupiah import format_angka, format_rupiah

_TINGKAT = {IZINKAN: 0, MINTA_PERSETUJUAN: 1, TOLAK: 2}
_KODE_KELUAR = {IZINKAN: 0, TOLAK: 1, MINTA_PERSETUJUAN: 2}


@dataclass(frozen=True)
class Keputusan:
    hasil: str   # izinkan | tolak | minta_persetujuan
    alasan: str  # always Bahasa Indonesia

    @property
    def diizinkan(self):
        return self.hasil == IZINKAN

    @property
    def kode_keluar(self):
        return _KODE_KELUAR[self.hasil]

    def __str__(self):
        return f"{self.hasil.upper()}: {self.alasan}"


class DiblokirGerbang(Exception):
    """A guarded tool call was not run."""

    def __init__(self, keputusan):
        super().__init__(str(keputusan))
        self.keputusan = keputusan


class DitolakGerbang(DiblokirGerbang):
    """The policy said no."""


class PerluPersetujuan(DiblokirGerbang):
    """The policy wants a human to approve, and nobody did."""


def _ketat(a, b):
    return _TINGKAT[a] > _TINGKAT[b]


def _format(nilai, satuan):
    return format_rupiah(nilai) if satuan == "rupiah" else format_angka(nilai)


class Gerbang:
    def __init__(self, kebijakan, audit_log=None):
        data, dasar = _k.muat(kebijakan)
        self._aturan = data["aturan"]
        self._bawaan = data.get("bawaan", TOLAK)
        self._maks_gagal = data.get("pemutus_sirkuit", {}).get("maks_gagal_identik", 3)
        self._rahasia = set(data.get("sembunyikan_args", []))
        log = audit_log if audit_log is not None else data.get("audit_log")
        self.audit_log = os.path.join(dasar, log) if log else None
        self._gagal = {}
        self._kunci = threading.Lock()

    # --- deciding -------------------------------------------------------

    def periksa(self, tool, args=None):
        """Decide on one tool call. Never raises for bad input: it says tolak."""
        args = {} if args is None else args
        if not isinstance(tool, str) or not tool:
            keputusan = Keputusan(TOLAK, "nama tool tidak valid")
        elif not isinstance(args, dict):
            keputusan = Keputusan(TOLAK, "argumen tool harus berupa objek/dict")
        else:
            keputusan = self._sirkuit(tool, args) or self._nilai(tool, args)
        try:
            self._tulis("keputusan", tool, args, hasil=keputusan.hasil, alasan=keputusan.alasan)
        except OSError as e:
            # No record, no action.
            return Keputusan(TOLAK, f"audit log tidak bisa ditulis ({e.strerror or e}); tool call ditolak")
        return keputusan

    def _sirkuit(self, tool, args):
        with self._kunci:
            gagal = self._gagal.get(self._kunci_panggilan(tool, args), 0)
        if gagal >= self._maks_gagal:
            return Keputusan(
                TOLAK,
                f"pemutus sirkuit terbuka: '{tool}' sudah gagal {gagal} kali berturut-turut "
                "dengan argumen yang sama; perlu dicek manusia",
            )
        return None

    def _nilai(self, tool, args):
        terpilih = None
        for nomor, aturan in enumerate(self._aturan, start=1):
            if not self._cocok(aturan, tool, args):
                continue
            calon = self._nilai_aturan(nomor, aturan, args)
            if terpilih is None or _ketat(calon.hasil, terpilih.hasil):
                terpilih = calon
        if terpilih is None:
            return Keputusan(self._bawaan, f"tidak ada aturan untuk tool '{tool}'; bawaan: {self._bawaan}")
        return terpilih

    @staticmethod
    def _cocok(aturan, tool, args):
        if not fnmatchcase(tool, aturan["tool"]):
            return False
        for nama, harapan in aturan.get("jika_args", {}).items():
            pilihan = harapan if isinstance(harapan, list) else [harapan]
            if nama not in args or args[nama] not in pilihan:
                return False
        return True

    @staticmethod
    def _nilai_aturan(nomor, aturan, args):
        hasil = aturan["aksi"]
        pola = f"aturan #{nomor}"
        if "alasan" in aturan:
            alasan = f"{aturan['alasan']} ({pola})"
        else:
            alasan = {
                IZINKAN: "diizinkan",
                TOLAK: "ditolak",
                MINTA_PERSETUJUAN: "perlu persetujuan manusia",
            }[hasil] + f" oleh {pola} ({aturan['tool']})"
        if hasil == TOLAK:
            return Keputusan(hasil, alasan)
        for nama, batas in aturan.get("batas", {}).items():
            if nama not in args:
                return Keputusan(TOLAK, f"argumen '{nama}' wajib ada untuk memeriksa batas ({pola})")
            nilai = args[nama]
            if isinstance(nilai, bool) or not isinstance(nilai, (int, float)) or not math.isfinite(nilai):
                return Keputusan(TOLAK, f"argumen '{nama}' harus berupa angka, bukan {nilai!r} ({pola})")
            if nilai > batas["maks"]:
                lebih = batas.get("jika_lebih", MINTA_PERSETUJUAN)
                if _ketat(lebih, hasil):
                    satuan = batas.get("satuan")
                    hasil = lebih
                    alasan = (f"{nama} {_format(nilai, satuan)} melebihi batas "
                              f"{_format(batas['maks'], satuan)} ({pola})")
        return Keputusan(hasil, alasan)

    # --- circuit breaker --------------------------------------------------

    @staticmethod
    def _kunci_panggilan(tool, args):
        return json.dumps([tool, args], sort_keys=True, default=repr)

    def catat_gagal(self, tool, args=None, galat=None):
        """Record a failed call. After N identical failures, periksa says tolak."""
        args = args or {}
        with self._kunci:
            kunci = self._kunci_panggilan(tool, args)
            self._gagal[kunci] = self._gagal.get(kunci, 0) + 1
            ke = self._gagal[kunci]
        self._tulis("gagal", tool, args, galat=repr(galat) if galat is not None else None, gagal_ke=ke)

    def catat_sukses(self, tool, args=None):
        with self._kunci:
            self._gagal.pop(self._kunci_panggilan(tool, args or {}), None)

    def catat_persetujuan(self, tool, args, disetujui):
        self._tulis("persetujuan", tool, args, disetujui=bool(disetujui))

    def reset_sirkuit(self):
        with self._kunci:
            self._gagal.clear()

    # --- audit log --------------------------------------------------------

    def _samarkan(self, args):
        if not isinstance(args, dict):
            return args
        return {k: ("***" if k in self._rahasia else v) for k, v in args.items()}

    def _tulis(self, jenis, tool, args, **lain):
        if not self.audit_log:
            return
        baris = {
            "waktu": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "jenis": jenis,
            "tool": tool,
            "args": self._samarkan(args),
            **lain,
        }
        teks = json.dumps(baris, ensure_ascii=False, default=repr) + "\n"
        with self._kunci, open(self.audit_log, "a", encoding="utf-8") as f:
            f.write(teks)


def dijaga(gerbang, tool=None, persetujuan=None):
    """Decorator: the tool function runs only if the gate allows it.

    persetujuan(tool, args, keputusan) -> bool is asked when a human must approve.
    Without it, such calls raise PerluPersetujuan.
    """

    def bungkus(fungsi):
        nama = tool or fungsi.__name__
        tanda = inspect.signature(fungsi)

        @functools.wraps(fungsi)
        def dijaga_(*a, **kw):
            terikat = tanda.bind(*a, **kw)
            terikat.apply_defaults()
            args = dict(terikat.arguments)
            for nama_p, p in tanda.parameters.items():
                if p.kind is inspect.Parameter.VAR_KEYWORD and nama_p in args:
                    args.update(args.pop(nama_p))

            keputusan = gerbang.periksa(nama, args)
            if keputusan.hasil == TOLAK:
                raise DitolakGerbang(keputusan)
            if keputusan.hasil == MINTA_PERSETUJUAN:
                if persetujuan is None:
                    raise PerluPersetujuan(keputusan)
                disetujui = bool(persetujuan(nama, args, keputusan))
                gerbang.catat_persetujuan(nama, args, disetujui)
                if not disetujui:
                    raise PerluPersetujuan(keputusan)

            try:
                hasil = fungsi(*a, **kw)
            except Exception as e:
                gerbang.catat_gagal(nama, args, e)
                raise
            gerbang.catat_sukses(nama, args)
            return hasil

        return dijaga_

    return bungkus
