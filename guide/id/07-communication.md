# 7. Berkomunikasi dengan pengelola (maintainer)

Pengelola proyek biasanya adalah sukarelawan atau insinyur yang sibuk; mereka meninjau kontribusi di sela-sela pekerjaan utama mereka. Komunikasi yang jelas, singkat, dan spesifik akan membuat respons yang Anda terima lebih cepat dan lebih ramah.

## Mengambil tugas (issue)

Beberapa proyek mengharuskan Anda untuk berkomentar terlebih dahulu sebelum mulai mengerjakan, sementara proyek lain mungkin berkata, "langsung saja buat *pull request* (PR)". Periksa panduan kontribusi (*contributing guide*) proyek tersebut. Jika Anda berkomentar, pastikan komentar Anda bermanfaat:

> Saya bisa mereproduksi masalah ini di versi 4.2.1: `tool --flag ""` menyebabkan *loop* (perulangan) tak terbatas alih-alih menampilkan pesan kesalahan. Pemeriksaan di `src/prompt.ts` menolak input kosong tanpa mencetak alasannya. Saya berencana untuk menampilkan pesan validasi dan meminta input kembali, serta menambahkan pengujian di `prompt.test.ts`. Apakah boleh saya lanjutkan?

Pendekatan ini jauh lebih baik daripada sekadar bertanya, "Bolehkah saya mengerjakan ini?" karena menunjukkan bahwa Anda memahami masalahnya, sekaligus memberi kesempatan kepada pengelola untuk mengoreksi pendekatan Anda sebelum Anda menghabiskan waktu untuk mengerjakannya.

Jangan mengambil beberapa tugas sekaligus, dan jangan mengambil tugas jika Anda tidak berencana untuk mulai mengerjakannya minggu ini.

## Meminta bantuan

Jika Anda mengalami kebuntuan, ajukan pertanyaan pada *issue* terkait (atau melalui saluran obrolan proyek, jika ada), dengan menyertakan informasi berikut:

- apa yang ingin Anda lakukan
- apa saja yang sudah Anda coba
- apa yang terjadi, termasuk pesan kesalahan atau *output* yang muncul
- lingkungan pengembangan Anda jika relevan (sistem operasi, versi bahasa pemrograman, versi proyek)

Sertakan tautan ke baris kode yang Anda tanyakan. Sembari menunggu jawaban, teruslah melakukan investigasi; jika Anda menemukan solusinya, silakan bagikan di sana.

## Menulis deskripsi *pull request*

Pihak peninjau (*reviewer*) membaca banyak *pull request*. Buatlah deskripsi yang mudah dipahami dalam waktu 30 detik.

**Contoh yang baik:**

> Memperbaiki #1234.
>
> Proses `login` terus berulang tanpa henti saat nama pengguna kosong, karena `validateUsername` mengembalikan kesalahan yang diabaikan oleh *loop* permintaan input. Sekarang, *loop* tersebut akan menampilkan pesan validasi sebelum meminta input kembali.
>
> Menambahkan pengujian di `prompt.test.ts` yang akan gagal jika perubahan ini tidak diterapkan. Perintah `npm test` dan `npm run lint` telah berhasil dijalankan di lingkungan lokal. **Mengapa cara ini efektif:** Pendekatan ini menghubungkan ke masalah yang relevan, menjelaskan apa yang salah dan mengapa, merinci perubahan yang dilakukan, serta memaparkan bagaimana perubahan tersebut diverifikasi. Tanpa basa-basi.

Hindari:

- Ringkasan panjang yang dibuat secara otomatis, daftar poin untuk setiap berkas yang diubah, atau penggunaan judul untuk perubahan yang hanya terdiri dari sepuluh baris.
- Bahasa pemasaran (contoh: "PR ini secara signifikan meningkatkan...").
- Klaim yang belum Anda verifikasi (contoh: "memperbaiki semua masalah terkait").
- Membiarkan teks penampung (*placeholder*) dari templat tetap ada.

Jika ada sesuatu yang perlu diketahui oleh peninjau, sampaikan secara langsung: "Saya tidak yakin apakah nama pengguna kosong diperbolehkan untuk registri kustom, jadi saya tetap mempertahankan perilaku yang sudah ada."

## Nada Bicara

- Bersikaplah sopan dan asumsikan niat baik, bahkan jika seseorang merespons dengan singkat atau ketus.
- Ucapkan terima kasih kepada peninjau atas waktu mereka—cukup sekali saja. Anda tidak perlu berterima kasih untuk setiap komentar yang diberikan.
- Jangan terus-menerus menyebut (*mention*) pengelola (*maintainer*) atau menghubungi orang yang tidak terlibat dalam diskusi tersebut.
- Lakukan diskusi di dalam topik masalah (*issue*) atau *pull request* terkait, bukan melalui pesan pribadi, kecuali jika diminta.
- Gunakan kata-kata Anda sendiri. Pengelola ingin memastikan bahwa Anda benar-benar memahami perubahan yang dibuat.

## Tindak Lanjut (*Follow-up*)

Jika tidak ada tanggapan setelah sekitar satu minggu, Anda boleh mengirimkan satu pesan tindak lanjut yang sopan:

> Sekadar mengingatkan: PR ini sudah siap untuk ditinjau kapan pun ada waktu. Saya terbuka untuk melakukan perubahan jika diperlukan.

Jika proyek tersebut memiliki saluran obrolan (*chat channel*) untuk kontributor, Anda juga boleh bertanya di sana satu kali saja. Setelah itu, biarkan saja; beberapa proyek memang berjalan dengan lebih lambat.

## Daftar Periksa

- [ ] Penjelasan saya (jika diperlukan) menunjukkan bahwa saya memahami masalahnya.
- [ ] Deskripsi *pull request* saya memuat informasi mengenai apa yang salah, apa yang diubah, bagaimana cara saya mengujinya, serta tautan ke masalah yang relevan.
- [ ] Saya telah menghapus teks penampung (*placeholder*) dari templat.
- [ ] Pesan tindak lanjut yang saya kirimkan dilakukan dengan jeda waktu yang cukup dan disampaikan dengan sopan.

Selanjutnya: [Peninjauan, umpan balik, dan penolakan](08-reviews.md)