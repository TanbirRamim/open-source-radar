# 3. Pilih sebuah proyek

Proyek lebih penting daripada issue yang Anda pilih. Proyek yang aktif dan terbuka akan meninjau pull request Anda dalam hitungan hari. Proyek yang tidak aktif atau memiliki terlalu banyak pekerjaan mungkin tidak akan pernah meninjaunya, seberapa bagus pun pull request tersebut.

## Mulai dari apa yang Anda gunakan

Proyek pertama yang terbaik adalah yang sudah Anda gunakan: sebuah library dalam kode Anda sendiri, alat yang Anda jalankan setiap hari, atau aplikasi yang Anda sukai. Anda memahami apa yang seharusnya dilakukannya, Anda dapat menguji perubahan Anda secara nyata, dan Anda peduli dengan hasilnya.

Jika tidak ada yang terlintas di pikiran, telusuri [daftar issue](../issues/README.md)  berdasarkan bahasa pemrograman yang paling Anda kuasai, dan perhatikan proyek mana yang terus muncul.

## Ciri-Ciri Proyek yang Sehat dan Terbuka

Periksa hal-hal berikut di halaman repositori. Lima menit di sini dapat menghemat waktu berminggu-minggu menunggu.

| Periksa  | Di mana harus mencarinya | Indikator yang Baik |
| --- | --- | --- |
| Aktivitas terbaru | Tab Commits, tanggal "last commit" | Terdapat commit dalam beberapa minggu terakhir. |
| Kontribusi dari luar yang telah digabungkan | **Pull requests → Closed**, gunakan filter `is:merged` dan perhatikan nama penulisnya | Pull request dari orang yang bukan maintainer berhasil di-merge dalam satu bulan terakhir. |
| Kecepatan speed | Buka beberapa PR yang baru-baru ini di-merge dari kontributor luar | Tanggapan pertama dalam hitungan hari, bukan bulan |
| Panduan kontribusi | `CONTRIBUTING.md` di direktori root atau utama, `.github/` atau `docs/` | Tersedia dan menjelaskan setup serta testing. |
| Label untuk pemula | Halaman Issues, gunakan filter `good first issue` atau `help wanted` | Label digunakan, dan masalah yang diberi label tersebut ditindaklanjuti |
| Sikap | Baca beberapa diskusi pada issue. | Maintainers bersikap sabar dan memberikan penjelasan yang spesifik, bahkan ketika menolak. |
| Kode Etik | `CODE_OF_CONDUCT.md` | Tersedia |
| CI | Periksa status PR terbaru. | Pengujian dijalankan secara otomatis pada pull request |

Pencarian cepat yang menampilkan PR yang telah digabungkan dari kontributor eksternal, untuk repositori mana pun (ganti `OWNER/REPO`):

```text
https://github.com/OWNER/REPO/pulls?q=is:pr+is:merged+-author:app/dependabot+sort:updated-desc
```

Perhatikan penulisnya: jika setiap PR yang telah digabungkan berasal dari dua orang yang sama, kontribusi dari luar mungkin bukan prioritas di proyek tersebut.

## Tanda-tanda peringatan

- **Ratusan pull request terbuka yang belum ditinjau.** Pull request Anda kemungkinan akan bergabung dalam antrean.
- **Panduan kontribusi yang menyatakan bahwa proyek tersebut tidak menerima pull request**, atau hanya menerimanya untuk issue dengan label tertentu. Beberapa proyek populer beroperasi dengan cara ini. Hormati aturan tersebut.
- **Setiap isu terbaru sudah memiliki beberapa pull request yang bersaing.** Proyek-proyek populer sering kali menerima pull request yang diajukan secara sembarangan dalam hitungan jam setelah bug dilaporkan. Anda tetap bisa berkontribusi di sana, tetapi pilihlah pekerjaan yang kurang diperebutkan (dokumentasi, pengujian, bug lama yang sudah dikonfirmasi) atau proyek yang lebih kecil.
- **Maintainers meminta orang-orang untuk berhenti membuka pull request yang tidak memerlukan usaha besar.** Baca diskusi tersebut: di sana dijelaskan dengan tepat apa yang tidak boleh Anda lakukan.
- **Tidak ada commit selama berbulan-bulan.** Proyek tersebut mungkin sudah selesai, atau ditinggalkan.

## Proyek Besar atau Proyek Kecil?

| | Proyek besar dan terkenal | Proyek yang lebih kecil namun aktif |
| --- | --- | --- |
| Persaingan untuk issue yang mudah | Sangat Tinggi | Rendah |
| Kecepatan Review | Sangat bervariasi; sering lambat bagi kontributor luar | Sering cepat dan bersifat personal |
| Proses | Formal: menggunakan template, CLA, dan CI yang ketat. | Lebih sederhana |
| Pendampingan (mentorship) | Terkadang ada program terstruktur | Kontak langsung dengan pengelola |
| Dampak pada profil Anda | Pengakuan nama yang kuat | Kuat jika Anda menjadi kontributor tetap |

Strategi yang baik: lakukan satu atau dua kontribusi pertama Anda di proyek yang lebih kecil dan aktif di mana Anda mendapatkan feedback cepat, lalu terapkan apa yang Anda pelajari ke proyek-proyek yang lebih besar.

## Checklist

- [ ] Proyek ini memiliki commit dalam sebulan terakhir.
- [ ] Proyek ini melakukan merge pull request dari kontributor eksternal baru-baru ini.
- [ ] Proyek ini memiliki panduan kontribusi, dan saya sudah membacanya.
- [ ] Saya dapat membangun dan menjalankannya di komputer saya (bab 5 membahas hal ini).

Selanjutnya: [Temukan masalah yang dapat Anda selesaikan](04-find-an-issue.md)
