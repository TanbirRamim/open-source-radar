# 8. Ulasan, masukan, dan penolakan

Membuka *pull request* hanyalah bagian tengah dari proses, bukan akhirnya. Cara Anda menangani ulasan akan menentukan apakah *pull request* tersebut akan digabungkan (*merged*) atau tidak.

## Saat CI gagal

1. Buka pemeriksaan (*check*) yang gagal dan baca log mulai dari kesalahan pertama, bukan dari baris terakhir.
2. Tentukan apakah perubahan Anda yang menyebabkannya:
- **Kegagalan pemformatan (*formatting*) atau *linter*:** jalankan alat pemformat atau *linter* secara lokal, lalu lakukan *commit* atas hasilnya. 
- **Pengujian (*test*) yang Anda ubah mengalami kegagalan:** perbaiki secara lokal, lalu lakukan *push* kembali. 
- **Pengujian yang tidak terkait mengalami kegagalan** (yang juga gagal di *branch* utama/default), atau proses (*job*) yang tampak tidak stabil (*flaky*—misalnya karena *timeout* atau kesalahan jaringan): sampaikan hal ini dalam komentar, sertakan tautan yang menunjukkan kegagalan serupa di tempat lain. Jangan mencoba memperbaiki kegagalan yang tidak terkait dalam *pull request* Anda, kecuali jika diminta.
3. Kirim perbaikan sebagai *commit* baru, kecuali jika proyek tersebut meminta Anda untuk melakukan *squash* ([cara melakukan *squash*](faq.md#the-maintainer-asked-me-to-squash-my-commits-how-do-i-do-that)).

Banyak proyek mengharuskan *maintainer* (pengelola proyek) untuk menyetujui proses CI bagi kontributor baru. Jika pemeriksaan menunjukkan status "menunggu persetujuan" (*awaiting approval*), itu adalah hal yang wajar: silakan tunggu.

## Saat menerima permintaan perubahan

- **Baca setiap komentar sebelum membalas.** Beberapa komentar mungkin saling berkaitan.
- **Lakukan perubahan yang diminta, atau jelaskan alasannya jika tidak dilakukan.** Tidak masalah untuk tidak setuju selama Anda memberikan alasan; namun, mengabaikan komentar adalah tindakan yang tidak tepat.
- **Balas setiap komentar** dengan penjelasan mengenai apa yang telah Anda lakukan (contoh: "Sudah diperbaiki di abc123" atau "Diubah agar menggunakan *helper* yang sudah ada"). Biarkan peninjau (*reviewer*) yang menyelesaikan percakapan tersebut, kecuali jika proyek meminta Anda untuk melakukannya.
- **Lakukan *push*, lalu ajukan kembali permintaan ulasan** menggunakan tombol yang tersedia pada *pull request*, atau tulis komentar singkat yang menyatakan bahwa perubahan sudah siap untuk ditinjau kembali.
- **Jaga cakupan (*scope*) pekerjaan.** Jika peninjau meminta perubahan yang jauh lebih besar, sarankan untuk membuat *issue* baru sebagai tindak lanjut, alih-alih memperluas cakupan *pull request* yang sedang berjalan.

Komentar dalam ulasan ditujukan untuk kode Anda, bukan untuk diri Anda secara pribadi. Bahkan kontributor berpengalaman pun sering kali menerima banyak masukan saat terlibat dalam proyek baru.

## Peninjau otomatis

Beberapa proyek menggunakan *bot* yang memberikan ulasan secara otomatis. Anggap komentar mereka sebagai saran: perbaiki masalah nyata yang mereka temukan, dan sampaikan dengan sopan jika suatu saran tidak relevan atau tidak dapat diterapkan. Keputusan akhir tetap berada di tangan pengelola (maintainer) proyek.

## Saat tidak ada respons

Keheningan adalah hal yang lumrah dan biasanya berarti "sedang sibuk", bukan berarti "penolakan".

- Setelah satu atau dua minggu, Anda boleh mengirimkan satu pesan tindak lanjut (ping) dengan sopan (lihat bab 7).
- Periksa apakah proyek tersebut memiliki antrean peninjauan (review queue) atau label khusus seperti `waiting-on-review`.
- Pastikan *branch* Anda tetap dalam kondisi yang bisa digabungkan (*mergeable*): selesaikan konflik jika muncul.
- Setelah satu bulan atau lebih, Anda bisa menanyakan apakah perubahan tersebut masih diperlukan. Jika tidak, menutup *pull request* (PR) tersebut sendiri adalah tindakan yang baik dan akan dihargai.

## Saat *pull request* Anda ditutup

Hal ini bisa terjadi pada siapa saja. Berikut adalah alasan yang umum:

| Alasan | Tindakan yang perlu dilakukan |
| --- | --- |
| Masalah sudah diperbaiki oleh orang lain | Tutup PR Anda, ucapkan terima kasih kepada mereka, dan lain kali cobalah untuk mengambil *issue* lain lebih cepat setelah *issue* tersebut dilaporkan. |
| Pengelola menginginkan pendekatan yang berbeda | Tanyakan apakah mereka bersedia menerima versi yang telah direvisi, atau biarkan mereka menanganinya dengan cara mereka sendiri. |
| Di luar cakupan (*scope*) proyek | Terima keputusan tersebut; tanyakan apakah solusi tersebut lebih cocok dibuat sebagai *plugin* atau paket terpisah. |
| Kualitas rendah atau tidak jelas | Baca masukan dengan saksama; pastikan PR Anda berikutnya untuk proyek tersebut jauh lebih baik. |
| Ditutup oleh sistem otomatis | Baca pesan dari *bot* dan periksa berkas alur kerja (*workflow file*); perbaiki sesuai permintaan atau hubungi pengelola proyek. |
| Tidak ada respons, ditutup karena dianggap tidak aktif (*stale*) | Tanyakan dengan sopan apakah PR tersebut bisa dibuka kembali; jika tidak, lanjutkan ke hal lain. |

*Pull request* yang ditutup dengan disertai tanggapan yang sopan dan konstruktif tetap akan meninggalkan kesan yang baik.

## Setelah *merge*

- Hapus *branch* Anda (GitHub menyediakan tombol khusus untuk ini).
- Perbarui *branch* utama pada *fork* Anda: `git fetch upstream && git switch main && git rebase upstream/main && git push`.
- Catat apa yang telah Anda pelajari mengenai proses dalam proyek tersebut. *Pull request* kedua Anda di proyek yang sama akan berjalan jauh lebih cepat.

## Daftar periksa (*Checklist*)

- [ ] Saya telah membaca log CI mulai dari kesalahan pertama, serta memisahkan kegagalan yang disebabkan oleh perubahan saya dengan kegagalan yang memang sudah ada sebelumnya.
- [ ] Saya telah menanggapi setiap komentar peninjauan dan mengajukan kembali permintaan peninjauan (*re-request review*). 
- [ ] Saya menjaga cakupan *pull request* agar tetap kecil.
- [ ] Saya menindaklanjuti dengan sopan, paling sering seminggu sekali.

Selanjutnya: [Terus melangkah](09-keep-going.md)