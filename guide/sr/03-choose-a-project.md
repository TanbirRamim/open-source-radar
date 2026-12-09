# 3. Izaberi projekat

Projekat je važniji od issue-a. Aktivan projekat u kom su novi saradnici dobrodošli pregledaće tvoj pull request za nekoliko dana. Neaktivan ili preopterećen projekat možda ga nikada neće pregledati, čak i ako je odličan.

## Počni od onoga što koristiš

Najbolji prvi projekat je onaj koji već koristiš: biblioteka u svom kodu, alat koji koristiš svakog dana ili aplikacija koja ti se dopada. Znaš kako bi trebalo da radi, možeš da proveriš svoju izmenu u praksi i stalo ti je do rezultata.

Ako ti ništa ne pada na pamet, pregledaj [indeks issue-a](../../issues/README.md) (na engleskom) prema jeziku koji najbolje poznaješ i pogledaj koji se projekti stalno pojavljuju.

## Znaci zdravog projekta u kom su novi saradnici dobrodošli

Proveri ovo na stranici repozitorijuma. Pet minuta provere može da ti uštedi nedelje čekanja.

| Provera | Gde da pogledaš | Dobar znak |
| --- | --- | --- |
| Nedavna aktivnost | Kartica Commits, datum „last commit“ | Ima commit-ova iz poslednjih nekoliko nedelja |
| Merge-ovani pull request-ovi spoljnih saradnika | **Pull requests → Closed**, filtriraj po `is:merged` i pogledaj autore | Tokom poslednjeg meseca merge-ovani su pull request-ovi ljudi koji nisu maintainer-i |
| Brzina review-a | Otvori nekoliko nedavno merge-ovanih PR-ova spoljnih saradnika | Prvi odgovor stiže za nekoliko dana, a ne meseci |
| Vodič za doprinos | `CONTRIBUTING.md` u root-u, `.github/` ili `docs/` | Postoji i objašnjava podešavanje i testiranje |
| Oznake za nove saradnike | Issues, filtriraj po `good first issue` ili `help wanted` | Oznake se dosledno koriste, a issue-i sa njima dobijaju pažnju |
| Ton komunikacije | Pročitaj nekoliko issue niti | Maintainer-i su strpljivi i konkretni, čak i kada kažu ne |
| Kodeks ponašanja | `CODE_OF_CONDUCT.md` | Postoji |
| CI | Provere na nedavnim PR-ovima | Testovi se automatski pokreću za pull request-ove |

Brza pretraga koja prikazuje merge-ovane PR-ove spoljnih saradnika za bilo koji repozitorijum (zameni `OWNER/REPO`):

```text
https://github.com/OWNER/REPO/pulls?q=is:pr+is:merged+-author:app/dependabot+sort:updated-desc
```

Pogledaj autore: ako su svi merge-ovani PR-ovi od iste dve osobe, doprinosi spoljnih saradnika možda nisu prioritet tom projektu.

## Znaci upozorenja

- **Stotine otvorenih pull request-ova bez review-a.** I tvoj pull request će čekati pregled.
- **Vodič za doprinos kaže da projekat ne prima pull request-ove** ili da ih prihvata samo za issue-e sa određenom oznakom. Neki popularni projekti tako rade. Poštuj to.
- **Za svaki noviji issue već postoji nekoliko pull request-ova.** U popularnim projektima drugi često pošalju pull request već nekoliko sati nakon prijave baga. I dalje možeš da doprinosiš, ali izaberi manje konkurentan posao, kao što su dokumentacija, testovi ili stariji potvrđeni bagovi, ili manji projekat.
- **Maintainer-i traže od ljudi da prestanu da otvaraju pull request-ove sa premalo uloženog truda.** Pročitaj te diskusije da saznaš šta treba izbegavati.
- **Mesecima nema commit-ova.** Projekat je možda završen ili napušten.

## Veliki ili mali projekat?

| | Veliki, poznat projekat | Manji, aktivan projekat |
| --- | --- | --- |
| Konkurencija za jednostavne issue-e | Veoma velika | Mala |
| Brzina review-a | Veoma promenljiva; često spora za spoljne saradnike | Često brza, uz direktan odgovor od maintainer-a |
| Proces | Formalan: šabloni, CLA ugovori i strogi CI | Jednostavniji |
| Mentorstvo | Ponekad postoje strukturisani programi | Direktan kontakt sa maintainer-om |
| Uticaj na profil | Poznato ime projekta | Značajan ako postaneš redovan saradnik |

Dobra strategija je da u početku doprineseš manjem, aktivnom projektu. Tamo možeš brzo da dobiješ povratne informacije, a zatim ono što si naučio da preneseš na veće projekte.

## Lista za proveru

- [ ] Projekat je imao commit-ove tokom poslednjeg meseca.
- [ ] Nedavno je merge-ovao pull request-ove spoljnih saradnika.
- [ ] Pročitan je vodič za doprinos projekta.
- [ ] Mogu da ga build-ujem i pokrenem na svom računaru ([poglavlje 5](../05-first-pull-request.md) (na engleskom) objašnjava kako).

Nazad: [Podešavanje alata](02-setup.md) · Dalje: [Pronađi issue koji možeš da završiš](../04-find-an-issue.md) (na engleskom)
