# 6. Aturan yang perlu diperiksa sebelum memulai

Setiap proyek memiliki aturan untuk kontribusi. Beberapa aturan hanyalah konvensi, sementara yang lain menentukan apakah *pull request* Anda dapat digabungkan (*merged*) atau justru akan ditutup secara otomatis. Periksalah aturan-aturan tersebut **sebelum** Anda menulis kode.

[Indeks *issue*](../../issues/README.md) menampilkan petunjuk yang dideteksi secara otomatis untuk setiap proyek. Ini hanyalah petunjuk, bukan jaminan; pastikan untuk selalu membaca berkas-berkas yang disediakan oleh proyek tersebut.

| Catatan dalam indeks | Arti |
| --- | --- |
| ⚠️ AI dibatasi | Berkas kontribusi proyek tersebut tampaknya melarang atau membatasi dengan ketat kontribusi yang dihasilkan oleh AI |
| 🤖 Ungkap penggunaan AI | Proyek tersebut meminta Anda untuk mengungkapkan penggunaan bantuan AI |
| 📄 Kebijakan AI | Proyek tersebut memiliki kebijakan terkait AI; harap dibaca |
| ✍️ CLA | Anda mungkin perlu menandatangani *Contributor License Agreement* (Perjanjian Lisensi Kontributor) |
| 🔏 DCO | *Commit* mungkin memerlukan baris `Signed-off-by` |

## Di mana aturan tersebut dapat ditemukan

Periksa semua lokasi berikut, jangan hanya terpaku pada berkas `README`:

- `CONTRIBUTING.md` (di direktori akar, `.github/`, atau `docs/`)
- `.github/PULL_REQUEST_TEMPLATE.md` dan templat untuk *issue*
- `CODE_OF_CONDUCT.md` (Kode Etik)
- `AI_POLICY.md`, `AGENTS.md`, `.github/copilot-instructions.md`, `.github/instructions/`, `.claude/`, `.cursor/rules`
- `DEVELOPMENT.md`, `docs/development/`, atau halaman kontribusi di situs web proyek tersebut
- `.github/workflows/` (otomatisasi yang memberikan label, memeriksa, atau menutup *pull request*)

## Contributor License Agreement (CLA)

CLA adalah perjanjian hukum yang memberikan hak kepada proyek (atau perusahaan di baliknya) untuk menggunakan kontribusi Anda. Banyak proyek yang didukung oleh perusahaan mewajibkan adanya perjanjian ini.

- Biasanya, sebuah *bot* akan memberikan komentar pada *pull request* pertama Anda yang berisi tautan. Anda cukup menandatanganinya satu kali secara daring (*online*), dan perjanjian tersebut akan berlaku untuk kontribusi-kontribusi Anda selanjutnya pada proyek atau organisasi tersebut. - Beberapa CLA terikat pada akun berskala organisasi, seperti EasyCLA dari Linux Foundation (yang digunakan oleh banyak proyek CNCF) atau CLA dari Google.
- **Baca apa yang Anda tandatangani.** Jika Anda berkontribusi atas nama perusahaan tempat Anda bekerja, perusahaan tersebut mungkin perlu menandatangani CLA korporat.

## Developer Certificate of Origin (DCO) / Sertifikat Asal Pengembang

DCO merupakan alternatif yang lebih ringan daripada CLA: Anda menyatakan bahwa Anda memiliki hak untuk mengirimkan kode tersebut. Hal ini dilakukan dengan menambahkan baris *sign-off* pada setiap *commit*:

```bash
git commit -s -m "fix: handle empty username"
# menambahkan: Signed-off-by: Nama Anda <you@example.com>
```

Sebuah *bot* DCO akan memeriksa setiap *commit* dalam *pull request*. Jika Anda lupa menambahkannya, perbaiki dengan cara berikut:

```bash
git rebase --signoff upstream/main
git push --force-with-lease
```

Nama dan alamat surel pada *sign-off* harus sama dengan informasi penulis *commit* Anda.

## Kontribusi dengan bantuan AI

Para pengelola proyek (*maintainers*) kini sering menerima banyak *pull request* berkualitas rendah yang dihasilkan oleh AI, sehingga banyak proyek menetapkan aturan yang jelas. Aturan-aturan ini sangat bervariasi:

- **Diizinkan dengan standar seperti biasanya.** Anda bertanggung jawab atas setiap baris kode dan harus mampu menjelaskannya.
- **Diizinkan dengan pengungkapan (*disclosure*).** Anda wajib mencantumkan alat apa yang digunakan dan untuk tujuan apa dalam deskripsi *pull request*, atau menambahkan keterangan seperti `Assisted-by:` pada *commit* Anda.
- **Komunikasi harus ditulis oleh manusia.** AI boleh membantu dalam penulisan kode, tetapi komentar pada *issue* dan deskripsi *pull request* harus ditulis oleh Anda sendiri.
- **Dibatasi atau dilarang.** Beberapa proyek sama sekali tidak menerima kode atau dokumentasi yang dihasilkan oleh AI, atau tidak mengizinkan agen AI untuk membuat *pull request*.

Apa pun kebijakannya, prinsip-prinsip berikut tetap berlaku di mana saja:

- Anda harus memahami dan mampu mempertanggungjawabkan setiap perubahan yang Anda kirimkan.
- Jangan pernah membiarkan alat apa pun membuat *pull request* atau mengirim komentar atas nama Anda tanpa Anda tinjau terlebih dahulu.
- Patuhi aturan pengungkapan (*disclosure*) dengan saksama jika proyek tersebut memilikinya. Menyembunyikan penggunaan AI dalam situasi yang mengharuskan pengungkapan adalah cara cepat untuk terkena larangan (banned) dari suatu proyek.

## Otomatisasi anti-spam dan kontributor baru

Demi menangani spam, beberapa proyek menjalankan alur kerja (workflow) yang secara otomatis menutup atau melabeli *pull request* (PR). Aturan yang diterapkan dalam proyek nyata antara lain:

- menutup *pull request* dari akun yang membuat PR di banyak repositori yang tidak saling berkaitan dalam waktu singkat;
- menutup PR dari penulis yang *pull request*-nya baru saja ditolak di tempat lain;
- menutup PR yang berasal dari *branch* dengan nama yang merujuk pada perangkat AI (contohnya `claude/...` atau `codex/...`);
- mengharuskan adanya *issue* yang ditautkan, atau label *issue* seperti `help wanted`, sebelum PR dapat diterima;
- mengharuskan pengisian templat PR dengan semua kotak centang (*checkbox*) telah ditandai;
- menahan proses CI (*Continuous Integration*) sampai ada *maintainer* yang memberikan persetujuan bagi kontributor baru (hal ini merupakan praktik yang wajar dan tidak berbahaya).

Periksa direktori `.github/workflows/` untuk melihat berkas dengan nama seperti `close-spam`, `first-interaction`, atau `pr-checks` guna mengetahui aturan apa saja yang berlaku. Saran praktisnya: berkontribusilah secara konsisten pada beberapa proyek tertentu, alih-alih membuat *pull request* di puluhan repositori berbeda dalam satu minggu.

## Pernyataan hukum dan lisensi

Beberapa proyek meminta Anda untuk menyertakan pernyataan dalam *pull request* Anda—misalnya, pernyataan bahwa Anda sendiri yang menulis kode tersebut dan melisensikannya sesuai dengan ketentuan proyek. Pastikan untuk hanya memberikan pernyataan yang benar. Dengan mengirimkan kontribusi, Anda umumnya melisensikan karya tersebut di bawah lisensi proyek yang bersangkutan; oleh karena itu, pastikan lisensi tersebut dapat diterima oleh Anda (dan oleh pemberi kerja Anda, jika relevan).

## Daftar periksa

- [ ] Saya telah membaca panduan kontribusi, templat PR, serta kebijakan terkait AI atau instruksi khusus lainnya.
- [ ] Saya mengetahui kapan diperlukan persetujuan CLA atau DCO.
- [ ] Saya memahami konvensi penulisan pesan *commit* dan judul *pull request* (PR) untuk proyek ini.
- [ ] Saya telah memeriksa `.github/workflows/` untuk melihat apakah ada otomatisasi yang dapat menutup PR saya.
- [ ] Jika saya mendapatkan bantuan dari AI, saya mengetahui apakah dan bagaimana saya harus mengungkapkannya.

Selanjutnya: [Berinteraksi dengan pengelola proyek](07-communication.md)