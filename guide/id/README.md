# Panduan kontribusi Open Source

Jalur praktis dari "aku ingin berkontribusi" sampai "pull request-ku sudah di-merge", ditulis untuk orang yang baru pertama kali melakukannya dan tetap berguna bagi siapa pun sesudahnya.

Baca secara berurutan pada kali pertama. Setiap bab diakhiri dengan checklist singkat yang bisa kamu buka kembali kapan saja.

## penerjemahan

Translations, and how much of each is done (the rest falls back to English):

<!-- translation-progress:start -->
| Bahasa | Sudah diterjemahkan | Masih dalam bahasa Inggris |
| --- | --- | --- |
| [বাংলা (Bengali)](bn/README.md) | 12 dari 12 halaman (100%) | tidak ada |
| [Español (Spanyol)](es/README.md) | 12 dari 12 halaman (100%) | tidak ada |
| [हिंदी (Hindi)](hi/README.md) | 12 dari 12 halaman (100%) | tidak ada |
| [Italiano (Italia)](it/README.md) | 12 dari 12 halaman (100%) | tidak ada |
| [Português (Portugis)](pt-BR/README.md) | 12 dari 12 halaman (100%) | tidak ada |
| [Tiếng Việt (Vietnam)](vi/README.md) | 12 dari 12 halaman (100%) | tidak ada |
| [Bahasa (Indonesia)](id/README.md) | 12 dari 12 halaman (100%) | tidak ada |
| [العربية (Arab)](ar/README.md) | 11 dari 12 halaman (92%) | 10 |
| [Polski (Polandia)](pl/README.md) | 8 dari 12 halaman (67%) | 8, 9, 10, FAQ |
| [עברית (Ibrani)](he/README.md) | 5 dari 12 halaman (42%) | 5, 6, 7, 8, 9, 10, FAQ |
| [Srpski (Serbia)](sr/README.md) | 5 dari 12 halaman (42%) | 6, 7, 8, 9, 10, glosarium, FAQ |
| [Українська (Ukraina)](uk/README.md) | 5 dari 12 halaman (42%) | 6, 7, 8, 9, 10, glosarium, FAQ |
| [ไทย (Thai)](th/README.md) | 1 dari 12 halaman (8%) | 2, 3, 4, 5, 6, 7, 8, 9, 10, glosarium, FAQ |
<!-- translation-progress:end -->

| # | Bab | Yang akan kamu pelajari |
| --- | --- | --- |
| 1 | [Mengapa berkontribusi, dan apa saja yang dihitung](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/01-why-contribute.md) | Manfaat yang kamu dapat, dan berbagai jenis kontribusi selain kode |
| 2 | [Siapkan peralatanmu](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/02-setup.md) | Git, akun GitHub, SSH key, editor, dan dasar-dasar command line yang benar-benar akan kamu pakai |
| 3 | [Pilih proyek](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/03-choose-a-project.md) | Cara membedakan proyek yang sehat dan ramah dari proyek yang akan mengabaikanmu |
| 4 | [Temukan issue yang bisa kamu selesaikan](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/04-find-an-issue.md) | Membaca label, memeriksa apakah sudah ada yang mengklaimnya, dan memperkirakan besar pekerjaan |
| 5 | [Pull request pertamamu, langkah demi langkah](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/05-first-pull-request.md) | Fork, clone, branch, build, test, commit, push, dan membuka PR |
| 6 | [Aturan yang perlu dicek sebelum mulai](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/06-rules-before-you-start.md) | Panduan kontribusi, CLA, sign-off DCO, kebijakan AI, dan bot anti-spam |
| 7 | [Berkomunikasi dengan maintainer](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/07-communication.md) | Mengklaim issue, mengajukan pertanyaan yang baik, dan menulis deskripsi PR yang enak di-review |
| 8 | [Review, masukan, dan penolakan](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/08-reviews.md) | Menangani permintaan perubahan, CI yang gagal, tidak adanya respons, dan jawaban "tidak" |
| 9 | [Terus berkembang](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/09-keep-going.md) | Dari satu PR menjadi rekam jejak: menjadi kontributor tetap, reviewer, hingga maintainer |

Yang juga berguna:

- [Glosarium](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/glossary.md): fork, upstream, rebase, squash, CI, DCO, dan istilah lainnya, masing-masing dalam satu baris.
- [Panduan singkat per bahasa pemrograman](https://github.com/TanbirRamim/open-source-radar/blob/main/languages/README.md): bagaimana proyek dalam tiap bahasa biasanya di-build dan diuji.
- [Indeks issue](https://github.com/TanbirRamim/open-source-radar/blob/main/issues/README.md): issue terbuka yang belum diklaim, diurutkan berdasarkan bahasa dan topik, diperbarui secara otomatis.


## Versi singkatnya

1. Pilih proyek yang kamu pakai atau pedulikan, dan yang dalam sebulan terakhir pernah me-merge pull request dari orang luar.
2. Pilih issue berlabel untuk pemula yang belum di-assign ke siapa pun dan belum memiliki pull request terkait.
3. Baca panduan kontribusinya. Ikuti persis.
4. Reproduksi masalahnya sebelum mengubah apa pun.
5. Buat perubahan sekecil mungkin yang memperbaikinya, lengkap dengan test.
6. Jalankan test, formatter, dan linter milik proyek itu di komputermu.
7. Buka pull request yang menjelaskan apa yang salah, apa yang kamu ubah, dan bagaimana kamu memeriksanya.
8. Tanggapi review dengan sopan dan cepat. Ulangi.
