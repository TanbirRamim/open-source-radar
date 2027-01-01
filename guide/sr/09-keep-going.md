# 9. Nastavi dalje

Jedan spojen pull request je odličan početak. Ono što zaista gradi veštine i reputaciju jeste da postaneš redovan saradnik na nekom projektu.

## Idi dublje, ne šire

Posle prvog doprinosa na nekom projektu, uradi još jedan baš tu. Tvoj drugi pull request biće mnogo brži: već znaš podešavanje, testove, konvencije i ljude. Do petog, održavaoci će prepoznavati tvoje ime i brže pregledati tvoje izmene.

Znaci da postaješ redovan saradnik:

- Održavaoci te pominju u issue-ima iz tvoje oblasti.
- Možeš da trijažiraš nove issue-e: da ih reprodukuješ, označiš i ukažeš na duplikate.
- Drugi saradnici ti postavljaju pitanja.

## Proširuj svoje doprinose

Prirodan napredak:

1. **Ispravke bagova i dokumentacija** sa jasnim opsegom.
2. **Testovi** za netestirane delove i **trijaža** novih issue-a.
3. **Male funkcionalnosti** oko kojih su se održavaoci već složili u issue-u.
4. **Pregledi (reviews)** tuđih pull request-ova. Prvo pitaj održavaoce da li su spoljni pregledi dobrodošli.
5. **Veći rad**: predlozi dizajna, refaktorisanja, izdanja. Diskutuj o ovome pre nego što napišeš kod.

## Preuzimanje zaustavljenog pull request-a

Ponekad pull request koji rešava stvaran problem utihne jer autoru ponestane vremena. Završavanje takvog rada može biti dobar sledeći doprinos, sve dok prvo pitaš. Ostavi ljubazan komentar na pull request-u sa pitanjem da li autor i dalje radi na njemu i daj mu oko nedelju dana da odgovori. Ako ne dobiješ odgovor, ili ti autor rado prepusti posao, reci održavaocima tog projekta da želiš da ga preuzmeš. Da pronađeš kandidate, pogledaj [Zaustavljeni pull request-ovi koje možeš da preuzmeš](https://radar.tanbirramim.com/adopt/) (na engleskom): otvorene pull request-ove koji rešavaju otvorene issue-e, ali su utihnuli.

Kreni od autorove grane umesto da kopiraš njegove izmene, kako bi njegovi commit-i ostali u istoriji pod njegovim imenom. Sa GitHub CLI-jem, `gh pr checkout 123` (broj njegovog pull request-a) prebacuje te na tu granu. Ako spajaš (squash) commit-e, sačuvaj zasluge dodavanjem ovakvog reda na kraju poruke commit-a:

```text
Co-authored-by: Sam Example <12345678+sam-example@users.noreply.github.com>
```

Koristi autorovu noreply adresu (istu vrstu kao tvoja u [Podešavanju](02-setup.md)), tako da GitHub poveže commit sa njegovim profilom. Broj je `id` na adresi `https://api.github.com/users/<their-username>`.

Linkuj stari pull request iz svog novog i napiši šta si zadržao, a šta si izmenio.

## Programi koji plaćaju ili mentorišu saradnike

Radar održava [listu programa i njihovih rokova](https://radar.tanbirramim.com/programs/): ko može da se prijavi, koliko plaćaju i sledeće datume, od kojih je svaki proveren na zvaničnom sajtu programa. Odatle možeš da dodaš svaki rok u svoj kalendar. Najpoznatiji su:

- [Google Summer of Code](https://summerofcode.withgoogle.com): plaćeni, mentorisani letnji projekti sa open source organizacijama.
- [Outreachy](https://www.outreachy.org): plaćene prakse za ljude iz grupa koje su nedovoljno zastupljene u tehnologiji.
- [LFX Mentorship](https://mentorship.lfx.linuxfoundation.org): mentorisani projekti u okviru Linux Foundation i CNCF projekata.
- [Hacktoberfest](https://hacktoberfest.com): godišnji oktobarski događaj, otvoren za sve. Od 2026. godine fokusiran je na pravljenje projekata uz open source AI, onlajn i na lokalnim događajima.
- Ako održavaš projekat, grantovi kao što su [NLnet](https://nlnet.nl/funding/) i [Sovereign Tech Agency](https://www.sovereign.tech/) nalaze se na istoj stranici.
- [GitHub Sponsors](https://github.com/sponsors): neki održavaoci i saradnici dobijaju sponzorstvo kada se već afirmišu.
- Mnoge fondacije i kompanije imaju sopstvene programe ili nagrade (bounties); README fajlovi projekata obično sadrže linkove ka njima.

## Prikazivanje svog rada

- Zakači (pin) svoje najbolje doprinose na GitHub profilu ili ih navedi u README fajlu profila.
- Linkuj konkretne spojene pull request-ove u svom CV-ju, ne samo profil: „Ispravljena beskonačna petlja u login promptu (owner/project#1234)”.
- Piši o tome šta si naučio. Kratak tekst o otklanjanju stvarnog baga u stvarnom projektu zanimljiv je za čitanje.

## Pokretanje sopstvenog projekta

Kada objaviš nešto svoje, sve ono što je projekte činilo prijatnim za tebe sada važi obrnuto: README sa koracima za podešavanje, `CONTRIBUTING.md`, licenca, oznake issue-a za početnike i brzi, ljubazni odgovori prvim ljudima koji se pojave.

## Izbegni sagorevanje (burnout)

- Doprinosi kada je to održivo za tebe. Open source nije posao osim ako te neko ne plaća za to.
- U redu je da se odrekneš issue-a koji ne možeš da završiš. Samo to napiši na issue-u.
- U redu je da praviš pauze.

## Lista za proveru

- [ ] Izabrao sam jedan projekat na kojem želim da postanem redovan saradnik.
- [ ] Imam listu svojih spojenih doprinosa sa linkovima.
- [ ] Znam na koje mentorske ili plaćene programe bih mogao da se prijavim i kada se otvaraju.

Nazad na [sadržaj vodiča](README.md) · Pronađi sledeći issue u [indeksu issue-a](../../issues/README.md).

Dalje: [Čitanje kodne baze](../10-reading-a-codebase.md) (na engleskom)
