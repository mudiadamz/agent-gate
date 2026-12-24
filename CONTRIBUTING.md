# Ikut mengerjakan agent-gate

Yang kamu perlukan cuma Python 3 dan git. Tidak ada paket yang harus diinstal.

```sh
git clone https://github.com/mudiadamz/agent-gate
cd agent-gate
python -m unittest discover -s tests
```

Kalau baris terakhirnya `OK`, kamu siap mulai.

## Memilih pekerjaan

- Mulai dari issue berlabel [good first issue](https://github.com/mudiadamz/agent-gate/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22). Tulis komentar di sana kalau mau mengambilnya, supaya tidak dikerjakan dua orang.
- Punya ide lain? Buka issue dulu sebelum menulis kodenya.
- Menemukan aturan yang bisa dilewati? Tulis kebijakan dan perintahnya, supaya bisa dicoba ulang.

## Sebelum mengirim pull request

- Satu pull request untuk satu hal.
- Tulis test yang gagal dulu, baru perbaikannya. Test di sini memakai `unittest` bawaan Python.
- Tanpa dependensi baru.
- Kalau ragu, jawabannya `deny`. Perubahan yang membuat sesuatu lolos padahal dulu ditolak perlu alasan di pull request-nya.
- Kode, komentar, dan pesan commit memakai bahasa Inggris. Pesan yang dibaca pengguna memakai bahasa Indonesia.

Alasan di balik keputusan lama, termasuk yang salah, ada di [NOTES.md](NOTES.md).
