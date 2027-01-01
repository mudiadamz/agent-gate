# agent-gate

**Kasih AI kerjaan tanpa deg-degan. Yang berbahaya berhenti dulu, tunggu kamu bilang iya.**

<p align="center">
  <a href="https://boleh-nggak.admuiux.com"><img src="docs/demo.gif" width="340" alt="Video: AI mau bayar Rp 50.000 boleh jalan, Rp 250.000 tanya dulu, kirim email ke semua pelanggan ditolak"></a>
</p>

<h3 align="center"><a href="https://boleh-nggak.admuiux.com">Coba jadi AI-nya, lihat apa yang boleh</a></h3>
<p align="center">Langsung jalan di HP. Tidak ada uang yang pindah, ini cuma contoh.</p>

<p align="center">Dipimpin <a href="https://mudiadamz.github.io/speaking/">Adam Mudianto</a>, developer lead. <a href="#cara-project-ini-dipimpin">Cara project ini diputuskan</a></p>

## Cara membatasi izin AI agent

Jangan cuma lewat instruksi di prompt. Tulis aturannya di satu file, yaitu mana yang boleh jalan, mana yang minta persetujuan dulu, dan mana yang ditolak, lalu biarkan programnya yang menjaga.

AI sekarang bisa membayar tagihan, menghapus data, dan mengirim email. Kamu bisa menulis "jangan bayar lebih dari Rp 100.000" di instruksinya, tapi instruksi bisa salah dipahami.

Di sini larangannya bukan kalimat. Kalau AI mau bayar Rp 250.000, programnya berhenti di situ sampai ada manusia yang setuju.

Cara mengujinya, termasuk celah yang pernah ada di aturan saya sendiri: [cara membatasi izin AI agent](https://admuiux.com/blog/gate-ai-agent-lubang-di-policy-sendiri).

## Yang kamu dapat

- **Kamu yang pegang kendali.** Tentukan sendiri mana yang boleh jalan, mana yang tanya dulu, mana yang ditolak.
- **Ada batas uangnya.** Di atas batas, AI harus tanya.
- **Tidak mengulang tanpa akhir.** Sudah gagal 3 kali dengan cara yang sama, percobaan berikutnya ditolak.
- **Semua tercatat.** Setiap keputusan masuk catatan, dan ada cara mengecek apakah catatannya pernah diubah.
- **Kalau ragu, tidak.** Yang tidak ada di aturan otomatis ditolak.

## Contohnya di toko online

| AI mau | Jawabannya |
|---|---|
| Bayar supplier Rp 50.000 | Jalan |
| Bayar supplier Rp 250.000 | Tanya kamu dulu |
| Hapus data pelanggan | Tanya kamu dulu |
| Kirim email ke semua pelanggan | Ditolak |

Semua batas ini bisa kamu ubah di satu file.

## Yang sering ditanya

**AI-nya jadi pasti aman?** Yang dijaga hanya pekerjaan yang lewat pagar ini. Yang tidak dipasangi tetap terbuka. [Batasannya ditulis semua](docs/guide.md#batasan).

**Harus bisa coding?** Untuk memasangnya, iya. Untuk membaca aturannya, tidak.

---

## Cara project ini dipimpin

Saya [Adam Mudianto](https://mudiadamz.github.io/speaking/), developer lead. Membuat software sejak 2015, sekarang memimpin pembuatan aplikasi, alat untuk AI agent, game browser, dan [gaming.men](https://gaming.men), daftar game buatan Indonesia. Kalau ada yang mau ditanyakan, sapa saja di [Threads @adm.uiux](https://www.threads.com/@adm.uiux).

Empat keputusan yang membentuk project ini:

- **Salah ketik tidak boleh terbaca sebagai jawaban.** Di Python, perintah yang salah ketik biasanya keluar dengan kode 2. Di sini kode 2 berarti "tanya manusia dulu", jadi semua error dipindah ke kode 3.
- **Tidak bisa dicatat, tidak boleh jalan.** Kalau file catatannya gagal ditulis, jawabannya langsung ditolak.
- **Test yang lulus belum berarti aman.** Sampai v0.4.0, contoh aturannya meloloskan push ke `refs/heads/main`, padahal semua test lulus. Yang dicoba cuma `main` dan `master`, dua nama yang memang sudah dijaga. Sekarang contohnya menyebut branch yang boleh, dan file contoh itu ikut diuji.
- **Yang praktis tapi bocor ditunda dulu.** Pola `feature/*` lebih enak ditulis, tapi `feature/x:main` ikut lolos, dan itu push ke `main`. Jadi nama branch masih ditulis satu per satu, walau lebih repot.

Catatan lengkapnya, termasuk yang salah, ada di [NOTES.md](NOTES.md).

## Buat developer

Python 3, hanya library standar, tanpa dependensi. Salin folder `agent_gate/` ke proyekmu, lalu:

```python
from agent_gate import Gate

gate = Gate("policy.json")
d = gate.check("pay", {"amount": 250000})
print(d.outcome)  # ask
print(d.reason)   # amount Rp 250.000 melebihi batas Rp 100.000 (aturan #3)
```

Dari terminal:

```sh
python -m agent_gate check --policy policy.json --tool pay --args '{"amount": 250000}'
# ASK: amount Rp 250.000 melebihi batas Rp 100.000 (aturan #3)
```

- [Panduan lengkap](docs/guide.md): decorator `@guarded`, CLI, semua kunci kebijakan, pemutus sirkuit, dan rantai hash audit log.
- [Contoh kebijakan](examples/policy.json), sama dengan yang dipakai demo.
- [Pakai sebagai hook Claude Code](docs/guide.md#pakai-sebagai-hook-claude-code): setiap tool call diperiksa gate dulu sebelum jalan.
- [Perubahan di v0.5.0](docs/guide.md#perubahan-di-v050): kalau kamu menyalin contoh kebijakan lama, perbarui salinanmu.
- Demonya ada di `demo/`, jalan di browser saja. Semua jawabannya ditulis oleh library ini lewat `demo/answers.py`, dan test memastikan tetap sama.

Lisensi MIT.

## English summary

`agent-gate` is a tiny, dependency-free Python policy gate for AI agent tool calls. A JSON policy maps tools (with glob patterns and argument conditions) to `allow`, `deny` or `ask` (a human must approve), with numeric limits (e.g. payments over Rp 100.000 need approval), a circuit breaker that blocks a call after 3 identical failures, and an append-only JSONL audit log. It fails closed: unknown tools, missing or non-numeric limit arguments, and an unwritable audit log all mean deny; the strictest matching rule wins; unknown policy keys are errors. Use it as `Gate(policy).check(tool, args)`, as the `@guarded` decorator, or from the CLI (`python -m agent_gate check --policy policy.json --tool pay --args '{"amount": 250000}'`, exit 0 allow / 1 deny / 2 ask / 3 error). Reasons and error messages are in Bahasa Indonesia, amounts in Rupiah format. `examples/claude_code_hook.py` runs the gate as a Claude Code `PreToolUse` hook.

Since v0.3.0 each audit line carries the SHA-256 of the previous one; `python -m agent_gate verify <logfile>` exits 0 if the chain is intact, 1 if broken (naming the line), 3 on errors.

Since v0.4.0 `verify --head <hash>` compares the log with a last hash you kept elsewhere, so a cut-off or edited end is detected too (exit 1; a malformed hash exits 3). With `circuit_breaker.state_file` the failure counts survive restarts and are shared by processes; `record` and `reset` update them from the CLI. An unreadable or corrupt state file means deny.

v0.5.0 fixes holes in `examples/policy.json`: it allowed `git_push` to `refs/heads/main` or to no branch at all, and negative payments. The example now names what is allowed. **If you copied the old example, update your copy**: upgrading the code does not change your policy. New keys: `min` in `limits`, and `only_args` (any other argument means deny). A circuit breaker `reset` is now written to the audit log; deleting the state file also resets it and is not logged.

v0.2.0 renamed the project from `agent-gerbang` and every identifier and policy key to English (`Gerbang.periksa` -> `Gate.check`, `izinkan/tolak/minta_persetujuan` -> `allow/deny/ask`, ...). The old names are gone: this is a breaking change for v0.1.0 policies and code.
