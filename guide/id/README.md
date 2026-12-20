# Panduan kontribusi Open Source

Jalur praktis dari "aku ingin berkontribusi" sampai "pull request-ku sudah di-merge", ditulis untuk orang yang baru pertama kali melakukannya dan tetap berguna bagi siapa pun sesudahnya.

Baca secara berurutan pada kali pertama. Setiap bab diakhiri dengan checklist singkat yang bisa kamu buka kembali kapan saja.

[Versi bahasa Inggris](../README.md) · Terjemahan bahasa Indonesia.

| # | Bab | Yang akan kamu pelajari |
| --- | --- | --- |
| 1 | [Mengapa berkontribusi, dan apa saja yang dihitung](01-why-contribute.md) | Manfaat yang kamu dapat, dan berbagai jenis kontribusi selain kode |
| 2 | [Siapkan peralatanmu](02-setup.md) | Git, akun GitHub, SSH key, editor, dan dasar-dasar command line yang benar-benar akan kamu pakai |
| 3 | [Pilih proyek](03-choose-a-project.md) | Cara membedakan proyek yang sehat dan ramah dari proyek yang akan mengabaikanmu |
| 4 | [Temukan issue yang bisa kamu selesaikan](04-find-an-issue.md) | Membaca label, memeriksa apakah sudah ada yang mengklaimnya, dan memperkirakan besar pekerjaan |
| 5 | [Pull request pertamamu, langkah demi langkah](05-first-pull-request.md) | Fork, clone, branch, build, test, commit, push, dan membuka PR |
| 6 | [Aturan yang perlu dicek sebelum mulai](06-rules-before-you-start.md) | Panduan kontribusi, CLA, sign-off DCO, kebijakan AI, dan bot anti-spam |
| 7 | [Berkomunikasi dengan maintainer](07-communication.md) | Mengklaim issue, mengajukan pertanyaan yang baik, dan menulis deskripsi PR yang enak di-review |
| 8 | [Review, masukan, dan penolakan](08-reviews.md) | Menangani permintaan perubahan, CI yang gagal, tidak adanya respons, dan jawaban "tidak" |
| 9 | [Terus berkembang](09-keep-going.md) | Dari satu PR menjadi rekam jejak: menjadi kontributor tetap, reviewer, hingga maintainer |
| 10 | [Membaca codebase](10-reading-a-codebase.md) | Cara menjelajahi kode yang belum kamu kenal, menemukan titik masuk, dan menelusuri logikanya |

Yang juga berguna:

- [FAQ untuk pemula](faq.md): cara mengklaim issue, apa yang harus dilakukan kalau tidak ada yang membalas, perbaikan CLA dan DCO, konflik merge.
- [Glosarium](glossary.md): fork, upstream, rebase, squash, CI, DCO, dan istilah lainnya, masing-masing dalam satu baris.
- [Panduan singkat per bahasa pemrograman](../../languages/README.md): bagaimana proyek dalam tiap bahasa biasanya di-build dan diuji.
- [Indeks issue](../../issues/README.md): issue terbuka yang belum diklaim, diurutkan berdasarkan bahasa dan topik, diperbarui secara otomatis.


## Versi singkatnya

1. Pilih proyek yang kamu pakai atau pedulikan, dan yang dalam sebulan terakhir pernah me-merge pull request dari orang luar.
2. Pilih issue berlabel untuk pemula yang belum di-assign ke siapa pun dan belum memiliki pull request terkait.
3. Baca panduan kontribusinya. Ikuti persis.
4. Reproduksi masalahnya sebelum mengubah apa pun.
5. Buat perubahan sekecil mungkin yang memperbaikinya, lengkap dengan test.
6. Jalankan test, formatter, dan linter milik proyek itu di komputermu.
7. Buka pull request yang menjelaskan apa yang salah, apa yang kamu ubah, dan bagaimana kamu memeriksanya.
8. Tanggapi review dengan sopan dan cepat. Ulangi.
