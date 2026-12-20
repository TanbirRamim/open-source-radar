# 4. Temukan issue yang bisa Anda selesaikan

Issue pertama yang baik adalah Issue yang kecil, dijelaskan dengan jelas, dapat direproduksi, dan belum ditangani oleh orang lain. Poin terakhir inilah yang sering membuat para pemula kehilangan waktu.

## Di Mana Harus Mencari?

- **[Daftar Issue](../../issues/README.md) repositori ini** and [website](https://tanbirramim.github.io/open-source-radar/): issue yang diberi label “newcomer” dan masih terbuka, ang telah difilter untuk mengecualikan issue yang sudah memiliki penanggung jawab (assignee) atau pull request terbuka yang tertaut (linked open pull request).
- **Issue tracker milik proyek**, yang telah difilter berdasarkan label “newcomer”.
- **Pencarian GitHub**, misalnya:

```text
is:issue is:open no:assignee -linked:pr label:"good first issue" language:python
```

`no:assignee` menyembunyikan issue yang sudah memiliki assignee, and `-linked:pr` menyembunyikan issue yang sudah terhubung dengan pull request. Tambahkan `updated:>2026-06-01` (gunakan tanggal terbaru) untuk mengecualikan issue yang sudah lama tidak diperbarui.

## Label yang akan Anda temui

| Label | Biasanya berarti |
| --- | --- |
| `good first issue`, `first-timers-only`, `beginner`, `E-easy` | Maintainer menilai bahwa kontributor pemula dapat mengerjakannya, biasanya dengan arahan. |
| `help wanted`, `PR welcome`, `up-for-grabs` | Maintainer ingin orang lain yang mengerjakannya; tidak selalu tugas kecil |
| `bug`, `confirmed`, `has: repro` | Menunjukkan adanya masalah nyata pada proyek; `confirmed` berarti maintainer sudah berhasil mereproduksi masalah tersebut. |
| `needs-triage`, `needs-info`, `question` | Belum siap: masalahnya belum dipahami sepenuhnya |
| `design`, `rfc`, `discussion`, `blocked` | Belum siap untuk pull request; keputusan masih tertunda |

Setiap proyek memiliki definisi labelnya masing-masing. Periksa deskripsi label pada halaman **Issues → Labels** di repositori proyek tersebut.

## Apakah Ada Orang Lain yang Sedang Mengerjakannya?

Sebelum Anda menulis satu baris kode, periksa semua hal berikut:

1. **Assignees.** Jika issue sudah diberikan atau diassign kepada seseorang, berarti issue tersebut sudah diambil.
2. **Linked pull requests.** Periksa sidebar bagian kanan ("Development") dan linimasa (timeline) untuk menemukan aktivitas seperti "linked a pull request" atau "mentioned this issue" dari suatu PR. PR yang terbuka berarti issue tersebut sudah ada yang menangani;PR yang ditutup namun belum digabungkan mungkin berarti pendekatan tersebut ditolak, jadi bacalah alasannya.
3. **Komentar.** Look for "I'd like to work on this" or "working on it". Jika pernyataan tersebut baru (beberapa minggu) dan orang tersebut belum berhenti berkomunikasi, pilihlah issue lain.
4. **Cari pull request yang masih terbuka** menggunakan nomor issue atau kata kunci dari judulnya. Tidak semua PR mencantumkan tautan issue dengan benar.

Jika klaim tersebut sudah lama dan orang tersebut tidak memberikan kabar, biasanya tidak masalah untuk bertanya dengan sopan: “Hai @nama, apakah Anda masih mengerjakan ini? Jika tidak, saya dengan senang hati akan mengambil alih.” Kemudian tunggu beberapa hari.

## Bisakah anda menyelesaikannya?

Berikan perkiraan yang jujur. Good first issue yang cocok untuk anda:

- **Memiliki perilaku yang diharapkan dengan jelas.** Anda bisa menjelaskan dalam satu kalimat apa yang seharusnya terjadi.
- **Dapat direproduksi.** Issue memiliki langkah-langkah, potongan kode (snippet), atau perintah yang menunjukkan kegagalan. Jika tidak, mereproduksi issue tersebut dapat menjadi tugas pertama Anda, dan memposting cara mereproduksinya sudah merupakan kontribusi.
- **Masalahnya bersifat lokal.** Anda bisa menebak file atau fungsi mana yang terlibat.  Cari pesan kesalahan atau nama fungsi yang disebutkan dalam issue pada basis kode (Codebase).
- **Tidak memerlukan keputusan desain.** Jika maintainer masih mendiskusikan *bagaimana* fitur atau issue tersebut seharusnya bekerja, sebaiknya tunggu dulu.
- **Dapat dijalankan di mesin Anda.** A Hindari bug yang hanya terjadi di Windows jika Anda menggunakan macOS, bug GPU tanpa GPU, dan sebagainya.

## Cara Cepat Memperkirakan Tingkat Kesulitan Issue

Luangkan waktu 20 hingga 30 menit sebelum memutuskan untuk mengerjakannya:

1. Clone proyek dan jalankan seluruh rangkaian pengujiannya sekali (Bab 5).
2. Coba reproduksi bug atau temukan bagian kode yang berkaitan dengan fitur tersebut.
3. Temukan file pengujian yang sudah ada untuk bagian kode tersebut.

Jika Anda berhasil menyelesaikan ketiga langkah tersebut, kemungkinan besar issue tersebut memiliki tingkat kesulitan yang sesuai. Jika Anda masih bingung setelah 30 menit, cobalah issue lain, atau ajukan pertanyaan spesifik mengenai issue tersebut (bab 7).

## Checklist

- [ ] Tidak ada assignee, tidak ada PR terbuka yang terhubung, dan tidak ada klaim terbaru pada kolom komentar.
- [ ] Saya dapat menjelaskan perilaku yang diharapkan dalam satu kalimat.
- [ ] Saya sudah berhasil mereproduksi masalah atau mengetahui secara pasti bagian kode yang perlu diubah.
- [ ] Maintainers tidak sedang memperdebatkan pendekatan penyelesaiannya.

Selanjutnya: [*Pull request* pertama Anda, langkah demi langkah](05-first-pull-request.md)
