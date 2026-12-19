# FAQ untuk Pemula

Jawaban singkat atas pertanyaan yang paling sering diajukan sebelum dan sesudah pull request pertama. Setiap jawaban menautkan ke bab yang membahasnya secara lengkap.

## Sebelum mulai

### Apakah aku perlu bertanya dulu sebelum mengerjakan sebuah issue?

Tergantung proyeknya. Lihat `CONTRIBUTING.md`: sebagian proyek ingin ada komentar dulu, sebagian meng-assign issue lewat perintah `/claim` atau `/assign`, dan sebagian lagi bilang "langsung saja buka PR". Jika panduannya tidak menyebut apa-apa dan issue-nya kecil, langsung membuka pull request biasanya tidak masalah. Untuk yang lebih besar, beri komentar dulu supaya tidak ada waktu yang terbuang. Lihat [bab 7](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/07-communication.md#claiming-an-issue).

### Bagaimana cara mengklaim issue tanpa terdengar seperti orang lain?

Lewati kalimat "Boleh aku kerjakan ini?". Sampaikan apa yang kamu temukan dan apa yang rencananya kamu ubah, dalam dua atau tiga kalimat. Dengan begitu maintainer bisa menjawab ya, atau mengarahkanmu ke pendekatan yang lebih baik sebelum kamu menulis kode. Ada contohnya di [bab 7](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/07-communication.md#claiming-an-issue).

### Seseorang berkomentar "Aku ambil ini" berminggu-minggu lalu dan tidak pernah membuka PR. Bolehkah aku mengambilnya?

Tanyakan dulu di issue-nya: "Apakah kamu masih mengerjakan ini? Kalau tidak, aku ingin mengambilnya." Jika tidak ada jawaban setelah beberapa hari, minta maintainer untuk meng-assign ulang. Jangan membuka pull request tandingan tanpa bertanya. Lihat [bab 4](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/04-find-an-issue.md#is-anyone-already-working-on-it).

### Berapa banyak issue yang boleh kuklaim sekaligus?

Satu. Klaim yang berikutnya setelah pull request pertamamu terbuka.

### Aku tidak yakin bisa menyelesaikannya. Tetap coba?

Ya, tetapi pilih sesuatu yang bisa kamu perkirakan besarnya. Jika kamu bisa mereproduksi masalahnya dan menemukan kode terkait dalam satu jam, kemungkinan itu cocok untukmu. Jika buntu, tidak apa-apa menyampaikannya di issue dan melepas assign-mu. Lihat [bab 4](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/04-find-an-issue.md#can-you-finish-it).

### Bagaimana cara menjaga fork-ku tetap mutakhir?

Di halaman GitHub fork-mu, pilih **Sync fork → Update branch**. Lalu tarik (pull) `main` yang sudah diperbarui ke clone lokalmu sebelum membuat branch baru.

Atau, jika kamu sudah [mengatur remote `upstream`](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/05-first-pull-request.md#1-fork-and-clone) untuk repo aslinya, jalankan perintah berikut dengan working tree yang bersih:

```
git fetch upstream
git switch main
git merge --ff-only upstream/main
git push origin main
```

Ganti `main` jika default branch-nya bernama lain. Kamu juga bisa melewati sinkronisasi dan langsung membuat branch dari upstream dengan `git switch -c my-fix upstream/main` setelah fetch, seperti di [bab 5](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/05-first-pull-request.md#2-create-a-branch). Jika merge ditolak karena branch-nya sudah bercabang (diverged), berhenti dulu dan jangan force-push. Lihat [panduan sinkronisasi fork dari GitHub](https://docs.github.com/en/pull-requests/how-tos/work-with-forks/syncing-a-fork).

## Aturan dan administrasi

### Sebuah bot memintaku menandatangani CLA. Apakah itu normal?

Ya. Contributor License Agreement memberi proyek hak untuk menggunakan perubahanmu. Kamu menandatanganinya sekali secara online dan berlaku untuk kontribusi berikutnya. Bacalah, dan jika kamu berkontribusi atas nama perusahaan tempatmu bekerja, periksa apakah mereka juga perlu menandatangani. Lihat [bab 6](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/06-rules-before-you-start.md#contributor-license-agreements-cla).

### Pemeriksaan DCO gagal. Bagaimana memperbaikinya?

Setiap commit memerlukan baris `Signed-off-by:` yang cocok dengan author commit-mu. Tambahkan ke semua commit di branch-mu lalu push lagi:

```
git rebase --signoff upstream/main
git push --force-with-lease
```

Mulai sekarang gunakan `git commit -s`. Lihat [bab 6](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/06-rules-before-you-start.md#developer-certificate-of-origin-dco).

### Bolehkah aku memakai alat AI?

Periksa kebijakan proyek sebelum mulai. Sebagian melarang kontribusi yang dihasilkan AI, sebagian meminta kamu mengungkapkannya, dan banyak yang tidak menyebut apa-apa. Apa pun aturannya, kamu bertanggung jawab atas setiap baris: pahami, uji, dan mampu menjelaskannya saat review. Lihat [bab 6](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/06-rules-before-you-start.md#ai-assisted-contributions).

### Sebuah bot menutup PR-ku atau melabelinya sebagai spam. Sekarang bagaimana?

Baca pesan dari bot-nya. Banyak proyek menutup pull request dari kontributor pertama kali yang tidak tertaut ke sebuah issue, atau yang melewatkan template. Perbaiki apa yang diminta, atau balas dengan sopan dan minta maintainer untuk melihatnya. Lihat [bab 6](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/06-rules-before-you-start.md#anti-spam-and-first-time-contributor-automation).

## Setelah membuka pull request

### Belum ada yang membalas. Berapa lama sebaiknya aku menunggu?

Satu atau dua minggu itu wajar. Setelah itu, tinggalkan satu komentar singkat dan sopan yang menanyakan apakah ada yang perlu kamu lengkapi. Jaga branch tetap bebas konflik selama menunggu. Setelah sebulan, tanyakan apakah perubahan itu masih diinginkan. Lihat [bab 8](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/08-reviews.md#when-nothing-happens).

### CI-nya merah dan aku tidak mengerti kenapa.

Buka job yang gagal dan gulir ke error pertama, bukan yang terakhir. Jalankan perintah yang sama di komputermu. Jika kegagalannya ada di kode yang tidak kamu sentuh, sampaikan hal itu di pull request; bisa jadi itu test yang flaky atau masalah di main branch. Lihat [bab 8](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/08-reviews.md#when-ci-fails).

### Maintainer meminta perubahan. Apakah aku membuka PR baru?

Tidak. Push commit tambahan ke branch yang sama dan pull request-nya akan ikut diperbarui. Balas setiap komentar agar reviewer tahu itu sudah dikerjakan. Lihat [bab 8](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/08-reviews.md#when-you-get-change-requests).

### Maintainer memintaku men-squash commit. Bagaimana caranya?

Banyak proyek meng-squash commit secara otomatis saat merge, jadi kamu hanya perlu melakukannya ketika maintainer memintanya. Dari branch PR-mu, lakukan reset soft ke titik tempat branch-mu bercabang dari upstream, buat satu commit, lalu force-push dengan aman:

```
git fetch upstream
git branch backup-before-squash   # salinan cadangan yang bisa kamu kembalikan
git reset --soft "$(git merge-base HEAD upstream/main)"
git commit -m "pesan commit kamu"
git push --force-with-lease
```

`git reset --soft` mempertahankan perubahanmu dalam keadaan staged, dan `--force-with-lease` mencegahmu menimpa commit yang belum kamu tarik. Ganti `main` dengan default branch repo jika namanya berbeda. Jika ada yang terlihat salah, `git reset --hard backup-before-squash` mengembalikan branch-mu seperti semula; hapus cadangannya dengan `git branch -D backup-before-squash` setelah PR di-merge. Lihat [bab 8](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/08-reviews.md#when-you-get-change-requests).

### PR-ku mengalami merge conflict.

Perbarui branch-mu dari main branch proyek, perbaiki baris yang berkonflik, lalu push:

```
git fetch upstream
git rebase upstream/main
# perbaiki file-nya, lalu: git add <file> && git rebase --continue
git push --force-with-lease
```

Lihat [bab 5](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/05-first-pull-request.md).

### PR-ku ditutup tanpa di-merge. Apakah aku melakukan kesalahan?

Belum tentu. Mungkin ada orang lain yang memperbaikinya lebih dulu, atau proyek menginginkan pendekatan yang berbeda. Baca alasannya, ucapkan terima kasih, dan tanyakan apakah versi yang direvisi akan membantu. Lihat [bab 8](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/08-reviews.md#when-your-pull-request-is-closed).

## Setelah merge

### Apakah PR yang di-merge di proyek kecil dihitung?

Ya. Pull request yang di-merge adalah pekerjaan nyata yang terlihat publik, berapa pun ukuran proyeknya. Beberapa perubahan yang di-merge di satu proyek yang kamu pedulikan lebih bernilai daripada banyak perbaikan satu baris yang tersebar di berbagai repositori. Lihat [bab 9](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/09-keep-going.md).

### Apa yang sebaiknya kulakukan selanjutnya?

Tetaplah di proyek yang sama. Kamu sudah tahu cara membangunnya dan cara maintainer-nya me-review. Pilih issue yang sedikit lebih besar, bantu melakukan triage issue baru, atau review pull request orang lain. Lihat [bab 9](https://github.com/TanbirRamim/open-source-radar/blob/main/guide/09-keep-going.md).
