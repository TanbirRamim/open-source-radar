# 8. Pregledi, povratne informacije i odbijanje

Otvaranje pull request-a je sredina procesa, a ne kraj. Način na koji se nosiš sa pregledom odlučuje da li će on biti spojen.

## Kada CI ne prođe

1. Otvori neuspešnu proveru i pročitaj log počevši od prve greške, a ne od poslednjeg reda.
2. Proceni da li je tvoja izmena izazvala problem:
   - **Greška u formatiranju ili linteru:** pokreni formatter ili linter lokalno i pošalji rezultat kao commit.
   - **Test koji si menjao ne prolazi:** popravi ga lokalno i ponovo pošalji izmene.
   - **Nepovezan test ne prolazi** i na podrazumevanoj grani, ili posao deluje nestabilno (istek vremena, mrežne greške): napiši komentar i dodaj link ka istom neuspehu na drugom mestu. Ne pokušavaj da popravljaš nepovezane probleme u svom PR-u, osim ako se to od tebe ne zatraži.
3. Pošalji ispravke kao nove commit-e, osim ako projekat traži da ih spojiš ([kako da spojiš commit-e](../faq.md#the-maintainer-asked-me-to-squash-my-commits-how-do-i-do-that), na engleskom).

Mnogi projekti zahtevaju da održavalac odobri CI pokretanja za saradnike koji prvi put doprinose. Ako provere kažu „awaiting approval” („čeka se odobrenje”), to je uobičajeno: sačekaj.

## Kada dobiješ zahteve za izmene

- **Pročitaj svaki komentar pre odgovora.** Neki komentari zavise jedni od drugih.
- **Unesi tražene izmene ili objasni zašto nećeš.** U redu je da se ne slažeš, ako navedeš razlog; ignorisanje komentara nije.
- **Odgovori na svaki komentar** i napiši šta si uradio („Urađeno u abc123” ili „Izmenjeno tako da koristi postojeći pomoćni alat”). Prepusti recenzentu da razreši razgovore, osim ako projekat ne traži drugačije.
- **Pošalji izmene, pa ponovo zatraži pregled** pomoću dugmeta na pull request-u ili ostavi kratak komentar da je ponovo spreman za pregled.
- **Zadrži uzak opseg izmena.** Ako recenzent zatraži nešto mnogo veće, predloži da se otvori zaseban issue umesto da proširuješ pull request.

Komentari na pregledu odnose se na kod, ne na tebe. Čak i iskusni saradnici prolaze kroz više krugova pregleda u novom projektu.

## Automatski recenzenti

Neki projekti koriste botove koji ostavljaju automatske recenzije. Tretiraj njihove komentare kao predloge: ispravi stvarne probleme koje pronađu i ljubazno objasni kada se predlog ne odnosi na tvoj slučaj. Konačnu odluku donose ljudski održavaoci.

## Kada se ništa ne dešava

Tišina je česta i obično znači „zauzeti su”, a ne „ne”.

- Posle nedelju ili dve, pošalji jedno ljubazno podsećanje (poglavlje 7).
- Proveri da li projekat ima red za pregled ili oznake poput `waiting-on-review`.
- Ako prođe mesec dana ili više, možeš da pitaš da li je izmena i dalje dobrodošla. Ako nije, sasvim je u redu i biće cenjeno da sam zatvoriš PR.
- Održavaj svoju granu spremnom za spajanje: rešavaj konflikte čim se pojave.

## Kada je tvoj pull request zatvoren

To se dešava svima. Evo uobičajenih razloga:

| Razlog | Šta da uradiš |
| --- | --- |
| Neko drugi je prvi rešio problem | Zatvori svoj PR, zahvali se i sledeći put ranije izaberi drugi issue nakon što bude prijavljen |
| Održavaoci žele drugačiji pristup | Pitaj da li bi prihvatili izmenjenu verziju ili prepusti njima da urade po svom |
| Izmena je van opsega projekta | Prihvati to; pitaj da li bi odgovarao dodatak ili zaseban paket |
| Nizak kvalitet ili nejasnoće | Pažljivo pročitaj povratne informacije; tvoj sledeći PR u tom projektu treba da bude znatno bolji |
| Automatizacija je zatvorila PR | Pročitaj poruku bota i workflow datoteku; ispravi ono što traži ili kontaktiraj održavaoce |
| Nema odgovora, zatvoren je kao zastareo | Ljubazno pitaj da li žele da ga ponovo otvore; ako ne, nastavi dalje |

Ljubazan i konstruktivan odgovor na zatvoren pull request i dalje ostavlja dobar utisak.

## Posle spajanja

- Obriši svoju granu (GitHub nudi dugme).
- Ažuriraj podrazumevanu granu svog fork-a: `git fetch upstream && git switch main && git rebase upstream/main && git push`.
- Zabeleži šta si naučio o procesu projekta. Tvoj drugi pull request u tom projektu biće mnogo brži.

## Lista za proveru

- [ ] Pročitao sam CI logove počevši od prve greške i razlikovao svoje greške od postojećih.
- [ ] Odgovorio sam na svaki komentar pregleda i ponovo zatražio pregled.
- [ ] Zadržao sam uzak opseg izmena u pull request-u.
- [ ] Javio sam se ljubazno i najviše jednom nedeljno.

Nazad: [Komunikacija sa održavaocima projekta](07-communication.md) · Dalje: [Nastavi dalje](09-keep-going.md)
