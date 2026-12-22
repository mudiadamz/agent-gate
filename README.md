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
- **Batas angka**, misal pembayaran di atas Rp 100.000 harus disetujui manusia, dan di bawah Rp 1 ditolak.
- **Pemutus sirkuit**: setelah 3 kegagalan identik (tool dan argumen sama), panggilan berikutnya ditolak. Agent tidak bisa mengulang-ulang tanpa akhir. Hitungannya bisa disimpan di file, jadi proses baru tetap ingat.
- **Audit log JSONL** yang hanya ditambah: setiap keputusan, kegagalan, persetujuan, dan `reset` tercatat satu baris.
- **Rantai hash** di audit log: baris yang diubah, dihapus, atau disisipkan ketahuan lewat `verify`. Dengan hash terakhir yang disimpan di tempat lain (`--head`), ujung log yang dipotong juga ketahuan.
- **Alasan dalam Bahasa Indonesia**, nominal dalam format Rupiah (`Rp 250.000`).

## Kenapa?

Prompt bisa diabaikan, disalahpahami, atau dibajak lewat prompt injection. Aturan di prompt itu permintaan; aturan di tool itu pagar. `agent-gate` memindahkan "agent tidak boleh bayar di atas Rp 100.000 tanpa izin" dari kalimat di prompt menjadi kode yang benar-benar menghentikan panggilan.

Prinsip yang dipegang:

- **Gagal tertutup.** Tool tanpa aturan ditolak (`default`: `deny`). Argumen batas hilang atau bukan angka: ditolak. Audit log tidak bisa ditulis: ditolak. State pemutus sirkuit rusak atau tidak bisa dibaca: ditolak.
- **Yang paling ketat menang.** Kalau beberapa aturan cocok, keputusan paling ketat dipakai (`deny` > `ask` > `allow`). Jadi untuk tool call yang sudah cocok dengan suatu aturan, menambah aturan tidak pernah melonggarkan hasilnya. Untuk tool call yang belum cocok dengan aturan mana pun, aturan baru menggantikan `default`: menambah aturan `allow` bisa membuka yang tadinya `deny`.
- **Sebut yang boleh, bukan yang dilarang.** Aturan `allow` sebaiknya menyebut persis tool, nilai, dan argumen yang boleh. Daftar larangan selalu bisa dilewati dengan ejaan lain: `main` dilarang, `refs/heads/main` lolos.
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

Apa pun selain `0` berarti: jangan jalankan tool. Opsi `--audit PATH` menimpa `audit_log` dari kebijakan, `--state PATH` menimpa `circuit_breaker.state_file`. Path relatif dihitung dari folder file kebijakan.

Di Windows PowerShell 5.1, tanda kutip di dalam `--args` perlu di-escape: `--args '{\"amount\": 250000}'`. PowerShell 7.3 ke atas tidak perlu.

## Contoh kebijakan

`examples/policy.json`:

```json
{
  "default": "deny",
  "audit_log": "audit.jsonl",
  "circuit_breaker": {"max_identical_failures": 3, "state_file": "breaker-state.json"},
  "mask_args": ["token", "password"],
  "rules": [
    {"tool": "read_product", "action": "allow"},
    {"tool": "check_shipping", "action": "allow"},
    {
      "tool": "pay",
      "action": "allow",
      "only_args": ["amount", "recipient"],
      "limits": {"amount": {"min": 1, "max": 100000, "unit": "rupiah", "if_over": "ask"}}
    },
    {"tool": "delete_*", "action": "ask", "reason": "menghapus data selalu butuh persetujuan manusia"},
    {"tool": "drop_*", "action": "ask", "reason": "drop tabel selalu butuh persetujuan manusia"},
    {
      "tool": "git_push",
      "when_args": {"branch": ["feature/discount", "feature/checkout"]},
      "action": "allow",
      "only_args": ["branch"]
    },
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
- `circuit_breaker.state_file`: path file state, relatif terhadap folder file kebijakan. Tanpa ini hitungan hanya ada di memori.
- `mask_args`: nama argumen yang ditulis `***` di audit log. Huruf besar/kecil tidak berpengaruh.
- `rules[]`: `tool` (nama atau pola), `action` (`allow`, `deny`, `ask`), opsional `reason`, `when_args`, `only_args`, `limits`, `note`. Huruf besar/kecil berpengaruh.
- `when_args`: aturan hanya cocok kalau argumen ini ada dan nilainya persis salah satu yang ditulis. Bukan pola: `feature/*` di sini berarti teks `feature/*`.
- `only_args`: daftar nama argumen yang boleh ada. Kalau aturan cocok tapi ada argumen lain (`force`, `currency`, `Amount`), panggilan ditolak. Dengan `@guarded`, argumen yang memakai nilai bawaan ikut dihitung.
- `limits.<argumen>`: `max` (angka; nilai yang sama dengan batas masih boleh), `min` (opsional; di bawahnya selalu `deny`; tanpa `min`, angka negatif lolos), `unit` (`rupiah`), `if_over` (`ask` atau `deny`, bawaan `ask`).
- `note`: keterangan bebas, di tingkat atas atau per aturan.

Audit log: satu objek JSON per baris dengan `time`, `kind` (`decision`, `failure`, `approval`), `tool`, `args`, lalu `outcome` dan `reason` (keputusan), `error` dan `failure_count` (kegagalan), atau `approved` (persetujuan). `reset` pemutus sirkuit dicatat dengan `kind` `reset`, tanpa `tool` dan `args`; kalau ternyata gagal, menyusul baris `reset_failed` dengan `error`. Setiap baris juga punya `prev_hash`.

## Pemutus sirkuit antar-proses

Dengan `circuit_breaker.state_file`, hitungan kegagalan disimpan di file dan dipakai bersama oleh semua proses. Dari Python tidak ada yang berubah: `@guarded` mencatat sendiri. Dari CLI, laporkan hasil tool dengan `record`. Contoh asli dengan `examples/policy.json` (tiap baris `$` adalah proses baru):

```console
$ python -m agent_gate record --policy policy.json --tool check_shipping --args '{"city": "Bandung"}' --result failure --error "HTTP 503"
TERCATAT: 'check_shipping' gagal 1 kali berturut-turut dengan argumen yang sama
```

Setelah perintah yang sama dijalankan 3 kali:

```console
$ python -m agent_gate check --policy policy.json --tool check_shipping --args '{"city": "Bandung"}'
DENY: pemutus sirkuit terbuka: 'check_shipping' sudah gagal 3 kali berturut-turut dengan argumen yang sama; perlu dicek manusia
$ python -m agent_gate reset --policy policy.json
DIRESET: semua hitungan gagal dihapus
$ python -m agent_gate check --policy policy.json --tool check_shipping --args '{"city": "Bandung"}'
ALLOW: diizinkan oleh aturan #2 (check_shipping)
```

- `record --result failure` menambah hitungan, `record --result success` menghapusnya. `reset` menghapus semua hitungan, setelah manusia mengecek. Kode keluar keduanya: `0` berhasil, `3` galat.
- **Gagal tertutup.** File state rusak, kosong, tidak bisa dibaca, atau tidak bisa ditulis: semua tool call ditolak sampai ada yang menjalankan `reset`. File yang rusak tidak dihapus, tapi dipindah ke `<state_file>.corrupt`. Masalah izin file atau folder harus dibetulkan sendiri.
- File state yang **tidak ada** berarti belum ada kegagalan, jadi **menghapus file itu juga berfungsi sebagai reset, dan tidak tercatat di audit log**. Batasi siapa yang bisa menulis ke foldernya.
- `reset`, dari CLI maupun `gate.reset_circuit()`, dicatat dulu di audit log (kalau `audit_log` diisi) dan ikut rantai hash. Kalau log tidak bisa ditulis, tidak ada yang direset.
- Argumen tidak ditulis ke file state, hanya SHA-256 dari tool dan argumennya. Argumen di `mask_args` tidak ikut di-hash, jadi dua panggilan yang hanya beda `token` dihitung sama.
- Di sebelahnya ada file `<state_file>.lock`, untuk mengunci antar-proses. Biarkan saja.

## Rantai hash audit log

Setiap baris membawa `prev_hash`: SHA-256 dari canonical JSON baris sebelumnya (baris pertama log baru: 64 angka nol). Kalau satu baris diubah, hash di baris berikutnya tidak cocok lagi.

```sh
python -m agent_gate verify audit.jsonl
# RUSAK: rantai putus di baris 5: hash baris 4 tidak cocok (baris 4 diubah, atau ...)
```

Rantai saja tidak melindungi ujung log. Simpan `hash baris terakhir` yang dicetak `verify` di tempat yang tidak bisa diubah agent, lalu berikan lewat `--head`. Contoh asli, setelah baris terakhir dihapus:

```console
$ python -m agent_gate verify audit.jsonl
UTUH: 4 baris berantai
hash baris terakhir: f2f5038f39ff9f10a5b7d5a4d83905e61cff5b1b138cf3ae0ec1c9e3cbb9ff0b
$ python -m agent_gate verify audit.jsonl --head ce28b789b889f18fb38c0bf5b678ccee4542e2b4d4b700f54057e7e27f844931
RUSAK: hash simpanan tidak ada di log: ada baris yang dipotong sesudah baris 4, baris 4 (terakhir) diubah, atau seluruh rantai dihitung ulang
```

Log boleh bertambah sejak hash disimpan: hash itu cukup cocok dengan salah satu baris, dan `verify` menyebut berapa baris sesudahnya yang belum dijamin.

Kode keluar: `0` utuh, `1` rusak (nomor barisnya disebut), `3` galat (misal file tidak ada, atau `--head` bukan hash SHA-256). Dari Python: `verify(path, head=None)` mengembalikan `VerifyResult` (`ok`, `status`, `line`, `reason`, `head`, `head_line`, `after_head`).

Log lama tanpa hash tetap bisa dibaca: hasilnya `TANPA RANTAI` dengan kode `0`, bukan rusak. Baris baru di log lama memulai rantai dari baris lama yang terakhir.

Yang **tidak** terdeteksi:

- Tanpa `--head`: baris terakhir yang diubah, baris yang dipotong dari ujung log, rantai yang dihitung ulang seluruhnya, atau semua hash yang dihapus (hasilnya `TANPA RANTAI`). Hash ini tidak memakai kunci rahasia.
- Dengan `--head`: hal yang sama, tapi hanya pada baris yang ditulis sesudah hash itu disimpan. Jadi simpan hash terbaru secara berkala.
- Perubahan pada baris lama tanpa hash, kecuali yang terakhir sebelum rantai dimulai.

## Demo

```sh
python examples/demo.py
```

Output asli dari satu kali jalan ada di [`docs/demo.txt`](docs/demo.txt).

## Batasan

- Tanpa `state_file`, hitungan pemutus sirkuit hanya ada di memori satu objek `Gate`.
- Pemutus sirkuit menghentikan pengulangan, bukan agent yang berniat jahat: siapa pun yang bisa menulis file state atau menjalankan `reset` bisa menghapus hitungannya. `reset` tercatat di audit log, menghapus file state tidak.
- Beberapa proses yang memanggil tool yang sama secara bersamaan bisa melewati batas sedikit, karena kegagalan baru dihitung setelah tool selesai.
- "Hanya ditambah" artinya kode ini hanya membuka log dengan mode append. Sistem operasi tidak mencegah orang lain mengubah file itu; rantai hash membuat sebagian besar perubahan ketahuan, bukan mustahil.
- `mask_args` hanya menyamarkan argumen tingkat atas, bukan yang bersarang, dan hanya nama yang ditulis di situ. Rahasia di argumen lain (misal `api_key`) tetap tercatat.
- Contoh kebijakan tidak membatasi `recipient`: pembayaran sampai Rp 100.000 boleh ke siapa saja.
- Gate hanya melindungi tool yang benar-benar dibungkus. Tool yang dipanggil agent tanpa lewat gerbang tidak terlindungi.

## Perubahan di v0.5.0

**Kalau kamu menyalin `examples/policy.json` dari v0.4.0 atau sebelumnya, perbarui salinanmu.** Contoh lama punya lubang: hanya `main` dan `master` yang perlu persetujuan, branch lain semuanya lolos, dan `pay` hanya punya batas atas. Memperbarui kodenya saja tidak menutup lubang di kebijakanmu. Contoh asli:

```console
$ python -m agent_gate check --policy examples/policy.json --tool pay --args '{"amount": -5000000}'
ALLOW: diizinkan oleh aturan #3 (pay)                                   # v0.4.0
DENY: amount -Rp 5.000.000 di bawah minimum Rp 1 (aturan #3)            # v0.5.0
$ python -m agent_gate check --policy examples/policy.json --tool git_push --args '{"branch": "refs/heads/main"}'
ALLOW: diizinkan oleh aturan #6 (git_push)                              # v0.4.0
DENY: tidak ada aturan yang cocok untuk tool 'git_push' dengan argumen ini; default: deny   # v0.5.0
```

- Contoh kebijakan sekarang menyebut yang boleh: branch `feature/discount` dan `feature/checkout`, tool `read_product` (bukan `read_*`), `pay` mulai dari Rp 1 dan hanya dengan argumen `amount` dan `recipient`. Tambahkan branch dan tool milikmu sendiri.
- Kunci baru: `limits.<argumen>.min` dan `only_args`. Kebijakan lama tetap bisa dimuat dan hasilnya sama.
- `reset` tercatat di audit log dengan `kind` baru: `reset` dan `reset_failed`. `gate.reset_circuit()` sekarang memunculkan `OSError` kalau log tidak bisa ditulis.
- `mask_args` tidak lagi membedakan huruf besar/kecil: `Token` dan `PASSWORD` dulu tercatat apa adanya.
- Angka yang sangat besar (mulai sekitar 10^26) dulu membuat `check()` error tanpa tercatat, sekarang mendapat keputusan.

## Perubahan di v0.2.0

Proyek ini dulu bernama `agent-gerbang`. Sejak v0.2.0 semua nama di kode dan kunci kebijakan memakai bahasa Inggris: package `agent_gate`, `Gate.check()`, `Decision(outcome, reason)`, `@guarded`, `PolicyError`, subcommand CLI `check`, nilai `allow`/`deny`/`ask`, kunci `default`, `rules`, `action`, `limits`, `max`, `if_over`, `when_args`, `mask_args`, `circuit_breaker`. Nama lama dihapus, jadi ini breaking change: kebijakan dan kode v0.1.0 perlu diubah. Alasan keputusan dan pesan error tetap dalam Bahasa Indonesia.

## Lisensi

MIT. Lihat [LICENSE](LICENSE).

---

## English summary

`agent-gate` is a tiny, dependency-free Python policy gate for AI agent tool calls. A JSON policy maps tools (with glob patterns and argument conditions) to `allow`, `deny` or `ask` (a human must approve), with numeric limits (e.g. payments over Rp 100.000 need approval), a circuit breaker that blocks a call after 3 identical failures, and an append-only JSONL audit log. It fails closed: unknown tools, missing or non-numeric limit arguments, and an unwritable audit log all mean deny; the strictest matching rule wins; unknown policy keys are errors. Use it as `Gate(policy).check(tool, args)`, as the `@guarded` decorator, or from the CLI (`python -m agent_gate check --policy policy.json --tool pay --args '{"amount": 250000}'`, exit 0 allow / 1 deny / 2 ask / 3 error). Reasons and error messages are in Bahasa Indonesia, amounts in Rupiah format.

Since v0.3.0 each audit line carries the SHA-256 of the previous one; `python -m agent_gate verify <logfile>` exits 0 if the chain is intact, 1 if broken (naming the line), 3 on errors.

Since v0.4.0 `verify --head <hash>` compares the log with a last hash you kept elsewhere, so a cut-off or edited end is detected too (exit 1; a malformed hash exits 3). With `circuit_breaker.state_file` the failure counts survive restarts and are shared by processes; `record` and `reset` update them from the CLI. An unreadable or corrupt state file means deny.

v0.5.0 fixes holes in `examples/policy.json`: it allowed `git_push` to `refs/heads/main` or to no branch at all, and negative payments. The example now names what is allowed. **If you copied the old example, update your copy**: upgrading the code does not change your policy. New keys: `min` in `limits`, and `only_args` (any other argument means deny). A circuit breaker `reset` is now written to the audit log; deleting the state file also resets it and is not logged.

v0.2.0 renamed the project from `agent-gerbang` and every identifier and policy key to English (`Gerbang.periksa` -> `Gate.check`, `izinkan/tolak/minta_persetujuan` -> `allow/deny/ask`, ...). The old names are gone: this is a breaking change for v0.1.0 policies and code.
