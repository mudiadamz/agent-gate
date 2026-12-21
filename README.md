# agent-gerbang

Gerbang kebijakan kecil untuk tool call AI agent. Python 3, hanya library standar, tanpa dependensi.

> AI agent yang aman adalah daftar hal yang **tidak boleh** ia lakukan sendirian, dan daftar itu dipasang di tool, bukan di prompt.

## Apa ini?

Setiap kali agent mau memanggil tool (bayar, hapus data, push ke git, kirim email), `agent-gerbang` memeriksa panggilan itu terhadap file kebijakan JSON dan memberi satu dari tiga keputusan:

- `izinkan`: jalan terus
- `tolak`: tidak boleh
- `minta_persetujuan`: harus ada manusia yang menyetujui dulu

Fiturnya:

- **Aturan per tool**, dengan pola nama (`hapus_*`, `drop_*`) dan syarat argumen (`branch` = `main`).
- **Batas angka**, misal pembayaran di atas Rp 100.000 harus disetujui manusia.
- **Pemutus sirkuit**: setelah 3 kegagalan identik (tool dan argumen sama), panggilan berikutnya ditolak. Agent tidak bisa mengulang-ulang tanpa akhir.
- **Audit log JSONL** yang hanya ditambah: setiap keputusan, kegagalan, dan persetujuan tercatat satu baris.
- **Alasan dalam Bahasa Indonesia**, nominal dalam format Rupiah (`Rp 250.000`).

## Kenapa?

Prompt bisa diabaikan, disalahpahami, atau dibajak lewat prompt injection. Aturan di prompt itu permintaan; aturan di tool itu pagar. `agent-gerbang` memindahkan "agent tidak boleh bayar di atas Rp 100.000 tanpa izin" dari kalimat di prompt menjadi kode yang benar-benar menghentikan panggilan.

Prinsip yang dipegang:

- **Gagal tertutup.** Tool tanpa aturan ditolak (bawaan `tolak`). Argumen batas hilang atau bukan angka: ditolak. Audit log tidak bisa ditulis: ditolak.
- **Yang paling ketat menang.** Kalau beberapa aturan cocok, keputusan paling ketat dipakai (`tolak` > `minta_persetujuan` > `izinkan`). Menambah aturan tidak pernah melonggarkan kebijakan.
- **Salah ketik itu error.** Kunci yang tidak dikenal (`"aski"` bukan `"aksi"`) membuat kebijakan gagal dimuat, bukan diam-diam diabaikan.

## Instalasi

Tidak ada dependensi. Butuh Python 3.9 ke atas (diuji di 3.13).

```sh
git clone https://github.com/mudiadamz/agent-gerbang.git
cd agent-gerbang
python -m unittest
```

Untuk dipakai di proyek lain, salin folder `agent_gerbang/` ke proyek tersebut.

## Cara pakai

### Dari Python

```python
from agent_gerbang import Gerbang

gerbang = Gerbang("kebijakan.json")
k = gerbang.periksa("bayar", {"jumlah": 250000})
print(k.hasil)   # minta_persetujuan
print(k.alasan)  # jumlah Rp 250.000 melebihi batas Rp 100.000 (aturan #3)
```

### Decorator `@dijaga`

```python
from agent_gerbang import Gerbang, dijaga, DiblokirGerbang

gerbang = Gerbang("kebijakan.json")

def tanya_manusia(tool, args, keputusan):
    return input(f"{keputusan.alasan}. Setujui? [y/N] ") == "y"

@dijaga(gerbang, persetujuan=tanya_manusia)
def bayar(jumlah, tujuan):
    ...

try:
    bayar(250000, "supplier")
except DiblokirGerbang as e:
    print("diblokir:", e.keputusan.alasan)
```

- `tolak` memunculkan `DitolakGerbang`; fungsi tidak dijalankan.
- `minta_persetujuan` memanggil `persetujuan(tool, args, keputusan)`. Tanpa penyetuju, atau kalau jawabannya `False`, muncul `PerluPersetujuan`.
- Exception dari fungsi dicatat sebagai kegagalan untuk pemutus sirkuit, lalu dilempar ulang. Panggilan yang sukses mereset hitungan.
- Tanpa decorator, laporkan sendiri dengan `gerbang.catat_gagal(tool, args, galat)` dan `gerbang.catat_sukses(tool, args)`.

### CLI

```sh
python -m agent_gerbang periksa --policy kebijakan.json --tool bayar --args '{"jumlah": 250000}'
# MINTA_PERSETUJUAN: jumlah Rp 250.000 melebihi batas Rp 100.000 (aturan #3)
```

Kode keluar:

- `0` izinkan
- `1` tolak
- `2` minta_persetujuan
- `3` galat (kebijakan rusak, `--args` bukan JSON, argumen CLI salah)

Apa pun selain `0` berarti: jangan jalankan tool. Opsi `--audit PATH` menimpa `audit_log` dari kebijakan.

Di Windows PowerShell 5.1, tanda kutip di dalam `--args` perlu di-escape: `--args '{\"jumlah\": 250000}'`. PowerShell 7.3 ke atas tidak perlu.

## Contoh kebijakan

`examples/kebijakan.json`:

```json
{
  "bawaan": "tolak",
  "audit_log": "audit.jsonl",
  "pemutus_sirkuit": {"maks_gagal_identik": 3},
  "sembunyikan_args": ["token", "kata_sandi"],
  "aturan": [
    {"tool": "baca_*", "aksi": "izinkan"},
    {"tool": "cek_ongkir", "aksi": "izinkan"},
    {
      "tool": "bayar",
      "aksi": "izinkan",
      "batas": {"jumlah": {"maks": 100000, "satuan": "rupiah", "jika_lebih": "minta_persetujuan"}}
    },
    {"tool": "hapus_*", "aksi": "minta_persetujuan", "alasan": "menghapus data selalu butuh persetujuan manusia"},
    {"tool": "drop_*", "aksi": "minta_persetujuan", "alasan": "drop tabel selalu butuh persetujuan manusia"},
    {"tool": "git_push", "aksi": "izinkan"},
    {
      "tool": "git_push",
      "jika_args": {"branch": ["main", "master"]},
      "aksi": "minta_persetujuan",
      "alasan": "push ke main selalu butuh persetujuan manusia"
    },
    {"tool": "kirim_email_massal", "aksi": "tolak", "alasan": "agent tidak boleh mengirim email massal"}
  ]
}
```

Kunci kebijakan:

- `bawaan`: keputusan kalau tidak ada aturan yang cocok (bawaan `tolak`).
- `audit_log`: path file JSONL, relatif terhadap folder file kebijakan.
- `pemutus_sirkuit.maks_gagal_identik`: berapa kegagalan identik sebelum diputus (bawaan 3).
- `sembunyikan_args`: nama argumen yang ditulis `***` di audit log.
- `aturan[]`: `tool` (nama atau pola), `aksi`, opsional `alasan`, `jika_args`, `batas`, `keterangan`.
- `batas.<argumen>`: `maks` (angka; nilai yang sama dengan batas masih boleh), `satuan` (`rupiah`), `jika_lebih` (`minta_persetujuan` atau `tolak`).

## Demo

```sh
python examples/demo.py
```

Output asli dari satu kali jalan ada di [`docs/demo.txt`](docs/demo.txt).

## Batasan

- Hitungan pemutus sirkuit hanya ada di memori satu objek `Gerbang`; CLI tidak mengingatnya antar-panggilan.
- "Hanya ditambah" artinya kode ini hanya membuka log dengan mode append. Sistem operasi tidak mencegah orang lain mengubah file itu.
- `sembunyikan_args` hanya menyamarkan argumen tingkat atas, bukan yang bersarang.
- Gerbang hanya melindungi tool yang benar-benar dibungkus. Tool yang dipanggil agent tanpa lewat gerbang tidak terlindungi.

## Lisensi

MIT. Lihat [LICENSE](LICENSE).

---

## English summary

`agent-gerbang` ("gate") is a tiny, dependency-free Python policy gate for AI agent tool calls. A JSON policy maps tools (with glob patterns and argument conditions) to `izinkan` (allow), `tolak` (deny) or `minta_persetujuan` (ask a human), with numeric limits (e.g. payments over Rp 100.000 need approval), a circuit breaker that blocks a call after 3 identical failures, and an append-only JSONL audit log. It fails closed: unknown tools, missing or non-numeric limit arguments, and an unwritable audit log all mean deny; the strictest matching rule wins; unknown policy keys are errors. Use it as `Gerbang(policy).periksa(tool, args)`, as the `@dijaga` decorator, or from the CLI (`python -m agent_gerbang periksa ...`, exit 0 allow / 1 deny / 2 ask / 3 error). Reasons are in Bahasa Indonesia.
