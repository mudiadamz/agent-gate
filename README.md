# agent-gate

Gerbang kebijakan kecil untuk tool call AI agent. Python 3, hanya library standar, tanpa dependensi.

> AI agent yang aman adalah daftar hal yang **tidak boleh** ia lakukan sendirian, dan daftar itu dipasang di tool, bukan di prompt.

## Apa ini?

Setiap kali agent mau memanggil tool (bayar, hapus data, push ke git, kirim email), `agent-gate` memeriksa panggilan itu terhadap file kebijakan JSON dan memberi satu dari tiga keputusan:

- `allow`: jalan terus
- `deny`: tidak boleh
- `ask`: harus ada manusia yang menyetujui dulu

Fiturnya:

- **Aturan per tool**, dengan pola nama (`delete_*`, `drop_*`) dan syarat argumen (`branch` = `main`).
- **Batas angka**, misal pembayaran di atas Rp 100.000 harus disetujui manusia.
- **Pemutus sirkuit**: setelah 3 kegagalan identik (tool dan argumen sama), panggilan berikutnya ditolak. Agent tidak bisa mengulang-ulang tanpa akhir.
- **Audit log JSONL** yang hanya ditambah: setiap keputusan, kegagalan, dan persetujuan tercatat satu baris.
- **Rantai hash** di audit log: baris yang diubah, dihapus, atau disisipkan ketahuan lewat `verify`.
- **Alasan dalam Bahasa Indonesia**, nominal dalam format Rupiah (`Rp 250.000`).

## Kenapa?

Prompt bisa diabaikan, disalahpahami, atau dibajak lewat prompt injection. Aturan di prompt itu permintaan; aturan di tool itu pagar. `agent-gate` memindahkan "agent tidak boleh bayar di atas Rp 100.000 tanpa izin" dari kalimat di prompt menjadi kode yang benar-benar menghentikan panggilan.

Prinsip yang dipegang:

- **Gagal tertutup.** Tool tanpa aturan ditolak (`default`: `deny`). Argumen batas hilang atau bukan angka: ditolak. Audit log tidak bisa ditulis: ditolak.
- **Yang paling ketat menang.** Kalau beberapa aturan cocok, keputusan paling ketat dipakai (`deny` > `ask` > `allow`). Menambah aturan tidak pernah melonggarkan kebijakan.
- **Salah ketik itu error.** Kunci yang tidak dikenal (`"acton"` bukan `"action"`) membuat kebijakan gagal dimuat, bukan diam-diam diabaikan.

## Instalasi

Tidak ada dependensi. Butuh Python 3.9 ke atas (diuji di 3.13).

```sh
git clone https://github.com/mudiadamz/agent-gate.git
cd agent-gate
python -m unittest
```

Untuk dipakai di proyek lain, salin folder `agent_gate/` ke proyek tersebut.

## Cara pakai

### Dari Python

```python
from agent_gate import Gate

gate = Gate("policy.json")
d = gate.check("pay", {"amount": 250000})
print(d.outcome)  # ask
print(d.reason)   # amount Rp 250.000 melebihi batas Rp 100.000 (aturan #3)
```

### Decorator `@guarded`

```python
from agent_gate import Gate, guarded, BlockedByGate

gate = Gate("policy.json")

def ask_human(tool, args, decision):
    return input(f"{decision.reason}. Setujui? [y/N] ") == "y"

@guarded(gate, approver=ask_human)
def pay(amount, recipient):
    ...

try:
    pay(250000, "supplier")
except BlockedByGate as e:
    print("diblokir:", e.decision.reason)
```

- `deny` memunculkan `DeniedByGate`; fungsi tidak dijalankan.
- `ask` memanggil `approver(tool, args, decision)`. Tanpa approver, atau kalau jawabannya `False`, muncul `ApprovalRequired`. Keduanya turunan `BlockedByGate`.
- Exception dari fungsi dicatat sebagai kegagalan untuk pemutus sirkuit, lalu dilempar ulang. Panggilan yang sukses mereset hitungan.
- Tanpa decorator, laporkan sendiri dengan `gate.record_failure(tool, args, error)` dan `gate.record_success(tool, args)`. `gate.reset_circuit()` menghapus semua hitungan.

### CLI

```sh
python -m agent_gate check --policy policy.json --tool pay --args '{"amount": 250000}'
# ASK: amount Rp 250.000 melebihi batas Rp 100.000 (aturan #3)
```

Kode keluar:

- `0` allow
- `1` deny
- `2` ask
- `3` galat (kebijakan rusak, `--args` bukan JSON, argumen CLI salah)

Apa pun selain `0` berarti: jangan jalankan tool. Opsi `--audit PATH` menimpa `audit_log` dari kebijakan.

Di Windows PowerShell 5.1, tanda kutip di dalam `--args` perlu di-escape: `--args '{\"amount\": 250000}'`. PowerShell 7.3 ke atas tidak perlu.

## Contoh kebijakan

`examples/policy.json`:

```json
{
  "default": "deny",
  "audit_log": "audit.jsonl",
  "circuit_breaker": {"max_identical_failures": 3},
  "mask_args": ["token", "password"],
  "rules": [
    {"tool": "read_*", "action": "allow"},
    {"tool": "check_shipping", "action": "allow"},
    {
      "tool": "pay",
      "action": "allow",
      "limits": {"amount": {"max": 100000, "unit": "rupiah", "if_over": "ask"}}
    },
    {"tool": "delete_*", "action": "ask", "reason": "menghapus data selalu butuh persetujuan manusia"},
    {"tool": "drop_*", "action": "ask", "reason": "drop tabel selalu butuh persetujuan manusia"},
    {"tool": "git_push", "action": "allow"},
    {
      "tool": "git_push",
      "when_args": {"branch": ["main", "master"]},
      "action": "ask",
      "reason": "push ke main selalu butuh persetujuan manusia"
    },
    {"tool": "send_mass_email", "action": "deny", "reason": "agent tidak boleh mengirim email massal"}
  ]
}
```

Kunci kebijakan:

- `default`: keputusan kalau tidak ada aturan yang cocok (bawaan `deny`).
- `audit_log`: path file JSONL, relatif terhadap folder file kebijakan.
- `circuit_breaker.max_identical_failures`: berapa kegagalan identik sebelum diputus (bawaan 3).
- `mask_args`: nama argumen yang ditulis `***` di audit log.
- `rules[]`: `tool` (nama atau pola), `action` (`allow`, `deny`, `ask`), opsional `reason`, `when_args`, `limits`, `note`.
- `limits.<argumen>`: `max` (angka; nilai yang sama dengan batas masih boleh), `unit` (`rupiah`), `if_over` (`ask` atau `deny`, bawaan `ask`).
- `note`: keterangan bebas, di tingkat atas atau per aturan.

Audit log: satu objek JSON per baris dengan `time`, `kind` (`decision`, `failure`, `approval`), `tool`, `args`, lalu `outcome` dan `reason` (keputusan), `error` dan `failure_count` (kegagalan), atau `approved` (persetujuan). Setiap baris juga punya `prev_hash`.

## Rantai hash audit log

Setiap baris membawa `prev_hash`: SHA-256 dari canonical JSON baris sebelumnya (baris pertama log baru: 64 angka nol). Kalau satu baris diubah, hash di baris berikutnya tidak cocok lagi.

```sh
python -m agent_gate verify audit.jsonl
# RUSAK: rantai putus di baris 5: hash baris 4 tidak cocok (baris 4 diubah, atau ...)
```

Kode keluar: `0` utuh, `1` rusak (nomor barisnya disebut), `3` galat (misal file tidak ada). Dari Python: `verify(path)` mengembalikan `VerifyResult` (`ok`, `status`, `line`, `reason`, `head`).

Log lama tanpa hash tetap bisa dibaca: hasilnya `TANPA RANTAI` dengan kode `0`, bukan rusak. Baris baru di log lama memulai rantai dari baris lama yang terakhir.

Yang **tidak** terdeteksi:

- Baris terakhir yang diubah, atau baris yang dipotong dari ujung log. Simpan `hash baris terakhir` yang dicetak `verify` di tempat lain, lalu bandingkan.
- Penyerang yang menghitung ulang seluruh rantai, atau menghapus semua hash (hasilnya `TANPA RANTAI`). Hash ini tidak memakai kunci rahasia.
- Perubahan pada baris lama tanpa hash, kecuali yang terakhir sebelum rantai dimulai.

## Demo

```sh
python examples/demo.py
```

Output asli dari satu kali jalan ada di [`docs/demo.txt`](docs/demo.txt).

## Batasan

- Hitungan pemutus sirkuit hanya ada di memori satu objek `Gate`; CLI tidak mengingatnya antar-panggilan.
- "Hanya ditambah" artinya kode ini hanya membuka log dengan mode append. Sistem operasi tidak mencegah orang lain mengubah file itu; rantai hash membuat sebagian besar perubahan ketahuan, bukan mustahil.
- `mask_args` hanya menyamarkan argumen tingkat atas, bukan yang bersarang.
- Gate hanya melindungi tool yang benar-benar dibungkus. Tool yang dipanggil agent tanpa lewat gerbang tidak terlindungi.

## Perubahan di v0.2.0

Proyek ini dulu bernama `agent-gerbang`. Sejak v0.2.0 semua nama di kode dan kunci kebijakan memakai bahasa Inggris: package `agent_gate`, `Gate.check()`, `Decision(outcome, reason)`, `@guarded`, `PolicyError`, subcommand CLI `check`, nilai `allow`/`deny`/`ask`, kunci `default`, `rules`, `action`, `limits`, `max`, `if_over`, `when_args`, `mask_args`, `circuit_breaker`. Nama lama dihapus, jadi ini breaking change: kebijakan dan kode v0.1.0 perlu diubah. Alasan keputusan dan pesan error tetap dalam Bahasa Indonesia.

## Lisensi

MIT. Lihat [LICENSE](LICENSE).

---

## English summary

`agent-gate` is a tiny, dependency-free Python policy gate for AI agent tool calls. A JSON policy maps tools (with glob patterns and argument conditions) to `allow`, `deny` or `ask` (a human must approve), with numeric limits (e.g. payments over Rp 100.000 need approval), a circuit breaker that blocks a call after 3 identical failures, and an append-only JSONL audit log. It fails closed: unknown tools, missing or non-numeric limit arguments, and an unwritable audit log all mean deny; the strictest matching rule wins; unknown policy keys are errors. Use it as `Gate(policy).check(tool, args)`, as the `@guarded` decorator, or from the CLI (`python -m agent_gate check --policy policy.json --tool pay --args '{"amount": 250000}'`, exit 0 allow / 1 deny / 2 ask / 3 error). Reasons and error messages are in Bahasa Indonesia, amounts in Rupiah format.

Since v0.3.0 each audit line carries the SHA-256 of the previous one; `python -m agent_gate verify <logfile>` exits 0 if the chain is intact, 1 if broken (naming the line), 3 on errors.

v0.2.0 renamed the project from `agent-gerbang` and every identifier and policy key to English (`Gerbang.periksa` -> `Gate.check`, `izinkan/tolak/minta_persetujuan` -> `allow/deny/ask`, ...). The old names are gone: this is a breaking change for v0.1.0 policies and code.
