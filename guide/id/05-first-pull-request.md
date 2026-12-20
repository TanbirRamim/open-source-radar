# 5. *Pull request* pertama Anda, langkah demi langkah

Berikut adalah alur kerja lengkapnya, mulai dari melakukan *fork* hingga membuka *pull request*. Ganti `OWNER/REPO` dengan proyek yang dituju dan `username-anda` dengan nama pengguna GitHub Anda.

## 1. Melakukan *fork* dan *clone*

***Fork*** adalah salinan repositori milik Anda sendiri di GitHub. Anda melakukan *push* ke ***fork*** tersebut, lalu meminta proyek asli (yang disebut ***upstream***) untuk menarik (***pull***) perubahan yang Anda buat.

```bash
gh repo fork OWNER/REPO --clone
cd REPO
git remote -v
# origin    https://github.com/your-username/REPO.git  (fork Anda)
# upstream  https://github.com/OWNER/REPO.git          (proyek asli)
```

Jika tidak menggunakan GitHub CLI: klik **Fork** pada halaman repositori, lalu:

```bash
git clone https://github.com/your-username/REPO.git
cd REPO
git remote add upstream https://github.com/OWNER/REPO.git
```

> Repositori berukuran besar? Gunakan `git clone --filter=blob:none URL` untuk mengunduh konten berkas hanya saat diperlukan; cara ini jauh lebih cepat.

## 2. Membuat *branch*

Jangan pernah mengerjakan perubahan langsung pada *branch* utama (*default branch*) di *fork* Anda. Awali setiap perubahan dengan mengambil kode terbaru dari upstream:

```bash
git fetch upstream
git switch -c fix-empty-username upstream/main   # gunakan nama branch default dari proyek tersebut
```

Beri nama *branch* sesuai dengan perubahan yang dilakukan, contohnya `fix-empty-username` atau `docs-install-windows`.

## 3. Lakukan build dan jalankan pengujian sebelum mengubah apa pun

Ikuti panduan dalam berkas `CONTRIBUTING.md` atau `DEVELOPMENT.md` pada proyek tersebut. [Panduan cepat bahasa pemrograman](../../languages/README.md) memuat perintah-perintah yang umum digunakan. Jalankan pengujian pada kode yang belum diubah terlebih dahulu:

- Jika semua pengujian berhasil (*pass*), berarti Anda memiliki dasar kode yang berfungsi dengan baik.
- Jika ada pengujian yang gagal, catat bagian mana yang gagal. Kegagalan tersebut bukan disebabkan oleh Anda; sebaiknya sebutkan hal ini dalam *pull request* (PR) Anda jika memang relevan. 

## 4. Reproduksi masalah

Sebelum melakukan perbaikan, buktikan bahwa bug tersebut memang ada di perangkat Anda dengan mengikuti langkah-langkah yang tercantum dalam laporan masalah (issue). Catat apa yang terjadi dan apa seharusnya yang terjadi. Jika Anda tidak dapat mereproduksinya, sampaikan hal tersebut pada laporan masalah (sertakan versi dan lingkungan sistem Anda) alih-alih menebak-nebak solusinya.

## 5. Buat pengujian yang gagal (failing test)

Temukan berkas pengujian untuk kode yang akan Anda ubah, lalu tambahkan pengujian yang menunjukkan keberadaan bug tersebut. Jalankan pengujian itu dan pastikan hasilnya gagal. Langkah ini menunjukkan kepada Anda—dan peninjau kode—bahwa pengujian yang Anda buat benar-benar mencakup bug tersebut.

Tidak semua perubahan memerlukan pengujian (misalnya, perbaikan dokumentasi), tetapi perbaikan bug hampir selalu memerlukannya. Banyak proyek tidak akan menerima (*merge*) perbaikan jika tidak disertai pengujian.

## 6. Lakukan perubahan seminimal mungkin untuk memperbaiki masalah

- Ubah hanya bagian yang diperlukan untuk mengatasi masalah tersebut. Hindari melakukan refaktorisasi, penggantian nama, atau pemformatan ulang kode yang tidak terkait; hal-hal tersebut akan membuat *pull request* Anda lebih sulit untuk ditinjau.
- Ikuti gaya penulisan kode yang sudah ada di sekitarnya, meskipun Anda mungkin akan menulisnya dengan cara yang berbeda.
- Jalankan kembali pengujian dari langkah 5. Kali ini, pengujian tersebut seharusnya berhasil (*pass*).

## 7. Jalankan pemeriksaan menyeluruh secara lokal

Jalankan proses yang sama dengan yang dilakukan oleh sistem CI (*Continuous Integration*) proyek tersebut, setidaknya untuk bagian kode yang Anda ubah:

- rangkaian pengujian (*test suite*) atau bagian yang relevan;
- alat pemformat kode (*formatter*), contohnya `prettier`, `black`/`ruff format`, `cargo fmt`, atau `gofmt`;
- alat analisis kode (*linter*), contohnya `eslint`, `ruff`, `clippy`, atau `go vet`;
- pemeriksaan tipe (*type checking*) jika proyek tersebut menggunakannya (misalnya `tsc` atau `mypy`).

Beberapa proyek juga mengharuskan adanya entri dalam *changelog* atau berkas *"changeset"*. Periksa panduan kontribusi (*contributing guide*) proyek tersebut untuk mengetahui ketentuannya.

## 8. Lakukan *commit*

```bash
git add path/to/changed/files
git commit
```

Tulis pesan *commit* yang jelas. Ikuti konvensi yang berlaku dalam proyek tersebut (lihat `git log --oneline -20` sebagai referensi). Contoh format yang umum digunakan:

```text
parser: menangani nama pengguna kosong pada prompt login

Nama pengguna yang kosong menyebabkan *prompt* terus berulang tanpa henti (*looping*)
karena validasi menolaknya tanpa memberikan pemberitahuan kepada pengguna. Tampilkan pesan kesalahan validasi dan
minta input ulang.

Memperbaiki #1234
```

- Baris pertama: ringkasan singkat, sering kali diawali dengan area terkait atau tipe [Conventional Commits](https://www.conventionalcommits.org) seperti `fix:` atau `docs:`.
- Isi (body): penjelasan mengenai masalah yang ada dan alasan perubahan ini dapat memperbaikinya.
- `Fixes #1234` akan menutup issue tersebut secara otomatis saat pull request (PR) digabungkan (merged).
- Jika proyek mengharuskan persetujuan DCO (DCO sign-off), gunakan `git commit -s` (lihat bab 6).

## 9. Lakukan push dan buka pull request

```bash
git push -u origin fix-empty-username
gh pr create --repo OWNER/REPO --fill   # atau buka tautan yang ditampilkan oleh git di peramban Anda
```

Isi templat pull request proyek tersebut jika tersedia. Bab 7 membahas seperti apa deskripsi yang baik. Singkatnya: jelaskan masalah yang terjadi, perubahan yang Anda buat, cara Anda mengujinya, serta issue yang diperbaiki oleh perubahan tersebut.

## 10. Pastikan branch Anda tetap mutakhir

Jika branch upstream mengalami perubahan sebelum PR Anda digabungkan dan terjadi konflik, perbarui branch Anda:

```bash
git fetch upstream
git rebase upstream/main
# perbaiki konflik yang muncul, lalu jalankan: git add <berkas> && git rebase --continue
git push --force-with-lease
```

`--force-with-lease` adalah cara yang aman untuk memperbarui branch yang telah Anda tulis ulang (rewritten); perintah ini mencegah penimpaan commit yang belum ada di repositori lokal Anda. Beberapa proyek lebih memilih untuk menggabungkan (merge) `upstream/main` ke dalam branch Anda alih-alih melakukan rebase; ikuti panduan yang ditetapkan oleh proyek tersebut.

## Perbaikan dokumentasi sederhana tanpa Git

Untuk memperbaiki kesalahan ketik (typo) atau tautan yang rusak, Anda tidak perlu melakukan kloning repositori; Anda bisa langsung melakukannya melalui peramban:

1. Buka berkas tersebut di GitHub pada repositori asli, lalu klik ikon pensil. Jika Anda tidak memiliki izin untuk melakukan push di sana, GitHub akan secara otomatis membuat fork repositori tersebut untuk Anda.
2. Lakukan perubahan yang diperlukan dan periksa tab Pratinjau (Preview).
3. Klik "Commit changes...", pilih "Create a new branch", lalu beri nama singkat seperti `fix-readme-typo`.
4. Klik "Propose changes", kemudian "Create pull request", dan lengkapi templat yang tersedia.

Cara ini hanya cocok untuk perubahan teks berskala kecil. Segala perubahan yang memerlukan proses *build* atau pengujian harus mengikuti langkah-langkah di atas, agar Anda dapat menjalankan pemeriksaan sebelum melakukan *push*.

## Daftar Periksa

- [ ] *Branch* dibuat berdasarkan *branch* utama (*default branch*) terbaru dari repositori asal (*upstream*).
- [ ] Pengujian telah lolos sebelum perubahan saya diterapkan (atau saya telah mencatat kegagalan yang sudah ada sebelumnya).
- [ ] Saya telah mereproduksi *bug* tersebut dan menulis pengujian yang gagal sebelum perbaikan dilakukan.
- [ ] *Diff* (perbedaan kode) hanya berisi perubahan yang diperlukan untuk masalah ini.
- [ ] Pengujian, *formatter*, dan *linter* semuanya lolos saat dijalankan secara lokal.
- [ ] Pesan *commit* mengikuti konvensi proyek dan merujuk pada masalah (*issue*) terkait.
- [ ] Templat *pull request* (PR) telah diisi.

Selanjutnya: [Aturan yang perlu diperiksa sebelum memulai](06-rules-before-you-start.md)