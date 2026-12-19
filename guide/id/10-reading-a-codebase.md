# 10. Membaca codebase

Tembok pertama yang sering dihadapi adalah membuka proyek dengan ribuan file dan tidak tahu harus mulai dari mana. Kamu tidak perlu memahami semuanya, cukup jalur dari issue sampai ke kode yang akan kamu ubah.

## Dari mana mulai mencari

Saat mengunduh repositori baru, jangan mencoba membaca setiap file. Gunakan titik masuk berikut:

- **Baca dokumentasi dasarnya:**
  * **`README.md`:** Menjelaskan apa sebenarnya fungsi proyek ini, bagaimana strukturnya, serta cara menyiapkan dan menjalankan aplikasinya di komputermu.
  * **`CONTRIBUTING.md`:** Menjelaskan aturan proyek bagi kontributor, termasuk pedoman gaya kode, cara membuka pull request, dan bagaimana maintainer mengharapkan perubahan diajukan.
- **Temukan dan jalankan test:**
  * **Apa itu test?** Test adalah file kode terpisah yang ditulis untuk memeriksa secara otomatis apakah aplikasi berjalan benar, tanpa perlu mengklik setiap fitur secara manual.
  * **Di mana letaknya?** Cari folder `tests/` atau `test/` di level root, atau periksa di sebelah file sumber dengan nama seperti `auth.test.js` atau `auth_spec.rb`.
  * **Cara menjalankannya:** Lihat `README.md` atau `CONTRIBUTING.md` untuk perintah yang tepat (misalnya `npm test`, `pytest`, atau `cargo test`). Menjalankannya memastikan setup-mu sudah benar.
- **Cari teks error atau teks UI dari issue:** Jika issue menyebut pesan error atau label tombol tertentu, gunakan pencarian global di editormu (`Ctrl+Shift+F` atau `Cmd+Shift+F`) untuk menemukan di mana teks itu didefinisikan dalam kode.

## Git archaeology

Setelah menemukan file yang perlu kamu ubah, Git bisa menceritakan riwayatnya:

| Perintah | Fungsinya |
| --- | --- |
| `git log -p path/to/file` | Melihat setiap perubahan yang pernah dibuat pada sebuah file beserta alasannya |
| `git blame path/to/file` | Melihat siapa yang menulis setiap baris dan di commit mana |

## Menelusuri eksekusi dan riwayat

- **Telusuri dari entry point:** Temukan tempat eksekusi dimulai (seperti `main()`, API route handler, atau komponen UI utama) lalu ikuti pemanggilan fungsi ke dalam logikanya.
- **Lihat pull request lama yang sudah di-merge:** Cari di PR yang sudah ditutup pada repositori yang menyentuh area yang sama. PR tersebut menjadi contoh bagaimana maintainer mengharapkan perubahan diformat dan diuji.

## Checklist

- [ ] Aku membaca `README.md` untuk memahami fungsi proyek dan cara menjalankannya.
- [ ] Aku membaca `CONTRIBUTING.md` untuk mempelajari aturan dan pedoman gaya proyek.
- [ ] Aku menemukan test suite, menjalankannya, dan memastikan semua test lulus di komputerku.
- [ ] Aku mencari teks error atau teks UI dari issue untuk menemukan file yang relevan.
- [ ] Aku memeriksa PR lama yang sudah di-merge atau riwayat git untuk memahami konvensi yang dipakai.

Kembali ke [indeks panduan](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/README.md) · Temukan issue berikutnya di [indeks issue](https://github.com/TanbirRamim/open-source-radar/blob/main/issues/README.md).
