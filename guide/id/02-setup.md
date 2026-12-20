# 2. Siapkan peralatan Anda

Anda memerlukan Git, akun GitHub, metode otentikasi, editor, dan toolchain untuk bahasa pemrograman proyek yang Anda pilih.  Proses persiapan ini, jika dilakukan sekali, memakan waktu sekitar satu jam.

## Git

Install Git:

- **macOS:** `xcode-select --install` (instal Git bersama dengan Command Line Tools), atau `brew install git` menggunakan [Homebrew](https://brew.sh).
- **Windows:** [Git for Windows](https://git-scm.com/download/win). Di dalamnya sudah menyertakan Git Bash, sebuah terminal yang digunakan untuk menjalankan perintah-perintah dalam panduan ini.
- **Linux:** package manager anda, misalnya `sudo apt install git` atau `sudo dnf install git`.

Beritahu Git siapa Anda. Gunakan alamat email yang sama dengan akun GitHub Anda (atau alamat email noreply pribadi GitHub, lihat di bawah) agar commit Anda terhubung ke profil Anda:

```bash
git config --global user.name "Your Name"
git config --global user.email "you@example.com"
git config --global init.defaultBranch main
git config --global pull.rebase true
```

### Jaga kerahasiaan email Anda (opsional)

GitHub memberikan alamat noreply kepada setiap akun, misalnya  `12345678+username@users.noreply.github.com`. Temukan milik anda di bagian **Settings → Emails**, aktifkan opsi **Keep my email addresses private**, lalu gunakan alamat tersebut sebagai `user.email`. Commit akan tetap terhitung di profil Anda.

> **Kesalahan umum:** Melakukan commit menggunakan alamat email yang belum ditambahkan ke akun GitHub. Commit tersebut akan muncul tanpa avatar Anda dan tidak terhitung di profil Anda. Periksa dengan perintah `git config user.email` dan bandingkan dengan **Settings → Emails**.

## Akun GitHub dan Autentikasi

1. Buat akun di [github.com](https://github.com). Pilih nama pengguna yang profesional; nama tersebut akan muncul di setiap kontribusi Anda.
2. Aktifkan autentikasi dua faktor (two-factor authentication) melalui **Settings → Password and authentication**. Banyak organisasi mewajibkan hal ini.
3. Siapkan cara agar Git dapat melakukan autentikasi. Cara termudah adalah menggunakan GitHub CLI:

```bash
# macOS: brew install gh   Windows: winget install GitHub.cli   Linux: see cli.github.com
gh auth login          # Pilih GitHub.com, HTTPS, lalu masuk melalui browser
gh auth setup-git      # Memungkinkan git push melalui HTTPS menggunakan autentikasi tersebut
```

Sebagai alternatif, [tambahkan SSH key](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/generating-a-new-ssh-key-and-adding-it-to-the-ssh-agent) dan lakukan clone menggunakan URL `git@github.com:`.

## Editor

Gunakan apa pun yang Anda rasa nyaman. [VS Code](https://code.visualstudio.com) adalah pilihan yang umum: aplikasi ini memiliki integrasi Git yang baik, dan ekstensi bahasa resmi menyediakan fitur pemformatan serta pemeriksaan kesalahan. IDE JetBrains, Neovim, Zed, dan Emacs juga bisa digunakan.

Dua pengaturan ini dapat membantu anda untuk menghindari komentar review:

- **Format on save** menggunakan formatter proyek (Prettier, Black, rustfmt, gofmt, and so on).
- **Respect `.editorconfig`**. Banyak proyek menyertakan berkas ini untuk mengatur indentasi dan akhir baris.

## Perintah Git yang benar-benar akan Anda gunakan

| Command | Fungsinya  |
| --- | --- |
| `git clone URL` | Mengunduh repositori |
| `git status` | Melihat perubahan yang terjadi |
| `git switch -c fix-typo` | Membuat dan beralih ke branch baru|
| `git add path/to/file` | Menandai perubahan untuk commit berikutnya |
| `git commit -m "message"` | Merekam perubahan yang telah ditandai |
| `git push -u origin fix-typo` | Mengunggah branch |
| `git fetch upstream` | Mengunduh perubahan terbaru dari proyek asli |
| `git rebase upstream/main` | Menerapkan ulang komit Anda di atas perubahan tersebut. |
| `git log --oneline -10` | Melihat commit terbaru |
| `git diff` | Melihat perubahan yang belum ditambahkan ke staging area (`git diff --staged` untuk perubahan yang sudah ditambahkan ke stage) |

Jika Anda belum pernah menggunakan Git, luangkan waktu 30 menit untuk mempelajari [Learn Git Branching](https://learngitbranching.js.org) terlebih dahulu. Hal ini dilakukan secara interaktif dan membahas tepat apa yang Anda butuhkan.

## Perangkat Pengembangan Bahasa Pemrograman

Instal perangkat pengembangan (toolchain) sesuai dengan proyek yang Anda pilih, dengan menggunakan versi yang diminta oleh proyek tersebut (cari berkas seperti `.nvmrc`, `.python-version`, `rust-toolchain.toml`, `go.mod`, `.tool-versions`).[Panduan cepat bahasa pemrograman](../../languages/README.md) mencantumkan perintah-perintah umum untuk setiap bahasa.

Version managers membuat proses ini jadi mudah::

- **Beberapa bahasa pemrograman:** [mise](https://mise.jdx.dev) atau [asdf](https://asdf-vm.com)
- **Node.js:** [fnm](https://github.com/Schniz/fnm) atau nvm. Lihat [panduan cepat JavaScript](../../languages/javascript.md#setup) untuk pengaturan pnpm, Yarn, dan Corepack.
- **Python:** [uv](https://docs.astral.sh/uv/) (`uv python install 3.12`)
- **Rust:** [rustup](https://rustup.rs)
- **Go:** installer resmi, atau package manager anda; Go Go dapat mengunduh versi toolchain yang lebih baru secara otomatis ketika `go.mod` memintanya.

## Checklist

- [ ] `git --version` berhasil dijalankan `git config user.email` sesuai dengan salah satu alamat email yang terdaftar pada akun GitHub saya.
- [ ] Autentikasi dua faktor sudah diaktifkan.
- [ ] `gh auth status` (atau `ssh -T git@github.com`) menunjukkan bahwa saya berhasil melakukan autentikasi.
- [ ] Editor saya melakukan pemformatan saat menyimpan.

Selanjutnya: [Pilih sebuah proyek](03-choose-a-project.md)
