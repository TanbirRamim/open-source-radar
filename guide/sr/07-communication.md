# 7. Komunikacija sa održavaocima projekta

Održavaoci projekta su obično volonteri ili zauzeti inženjeri koji pregledaju doprinose pored svog redovnog posla. Jasna, kratka i konkretna komunikacija pomaže da dobijete brže i ljubaznije odgovore.

## Preuzimanje issue-a

Neki projekti traže da ostavite komentar pre nego što počnete da radite, dok drugi kažu da jednostavno otvorite pull request. Proverite vodič za doprinos. Kada ostavljate komentar, neka bude koristan:

> Mogu da reprodukujem ovaj problem u verziji 4.2.1: `tool --flag ""` ulazi u beskonačnu petlju umesto da prikaže grešku. Provera u `src/prompt.ts` odbacuje prazan unos bez prikazivanja razloga. Planiram da prikažem poruku o validaciji i ponovo zatražim unos, uz test u `prompt.test.ts`. Da li mogu da nastavim?

To je bolje od pitanja „Mogu li da radim na ovome?” jer pokazuje da ste razumeli problem i omogućava održavaocu da ispravi vaš pristup pre nego što potrošite vreme na njega.

Nemojte preuzimati više issue-a odjednom i nemojte preuzimati issue na kojem nećete početi da radite ove nedelje.

## Traženje pomoći

Kada naiđete na problem, pitajte u okviru issue-a (ili u četu projekta, ako postoji) i navedite:

- šta pokušavate da uradite
- šta ste već pokušali
- šta se dogodilo, uz tačnu poruku o grešci ili izlaz programa
- svoje okruženje kada je to važno (operativni sistem, verzija jezika, verzija projekta)

Dodajte link ka liniji koda na koju se odnosi vaše pitanje. Zatim nastavite da istražujete dok čekate odgovor: ako pronađete rešenje, objavite ga.

## Pisanje opisa pull request-a

Recenzenti pregledaju mnogo pull request-ova. Neka vaš bude lak za razumevanje za 30 sekundi.

**Dobar primer:**

> Fixes #1234.
>
> `login` je beskonačno ponavljao zahtev za unos kada je korisničko ime bilo prazno, jer je `validateUsername` vraćao grešku koju petlja za unos nije obrađivala. Petlja sada prikazuje poruku o validaciji pre nego što ponovo zatraži unos.
>
> Dodat je test u `prompt.test.ts` koji pada bez ove izmene. `npm test` i `npm run lint` uspešno prolaze lokalno.

**Zašto ovo funkcioniše:** povezuje issue, objašnjava šta nije bilo u redu i zašto, navodi šta je promenjeno i kako je izmena proverena. Bez suvišnog teksta.

Izbegavajte:

- Dugačke automatski generisane sažetke, liste svake izmenjene datoteke ili naslove za izmenu od deset linija.
- Marketinški jezik („Ovaj PR značajno unapređuje...”).
- Tvrdnje koje niste proverili („rešava sve povezane probleme”).
- Ostavljanje teksta za zamenu iz šablona.

Ako postoji nešto što bi recenzenti trebalo da znaju, navedite to direktno: „Nisam bio siguran da li prazna korisnička imena treba dozvoliti za prilagođene registre, pa sam tu zadržao postojeće ponašanje.”

## Ton komunikacije

- Budite ljubazni i pretpostavite dobre namere, čak i kada je neko kratak u komunikaciji.
- Zahvalite recenzentima na izdvojenom vremenu jednom. Nema potrebe da im zahvaljujete za svaki komentar.
- Nemojte stalno označavati održavaoce pomoću @-pominjanja niti slati obaveštenja ljudima koji nisu uključeni.
- Vodite diskusiju u okviru issue-a ili pull request-a, a ne privatnim porukama, osim ako vas neko na to pozove.
- Pišite svojim rečima. Održavaoci žele da znaju da osoba koja doprinosi razume izmenu.

## Naknadno javljanje

Ako ne dobijete odgovor nakon otprilike nedelju dana, jedno ljubazno podsećanje je sasvim u redu:

> Samo ljubazno podsećanje: ovo je spremno za pregled kada neko bude imao vremena. Rado ću uneti izmene.

Ako projekat ima kanal za čet namenjen saradnicima, u redu je da jednom pitate i tamo. Nakon toga sačekajte: neki projekti jednostavno sporo odgovaraju.

## Lista za proveru

- [ ] Moj komentar za preuzimanje issue-a (ako je potreban) pokazuje da sam razumeo problem.
- [ ] Opis mog PR-a objašnjava šta nije bilo u redu, šta je promenjeno, kako sam testirao izmenu i sadrži link ka issue-u.
- [ ] Uklonio sam tekst za zamenu iz šablona.
- [ ] Moja naknadna javljanja su pristojna i dovoljno vremenski razmaknuta.

Prethodno: [Pravila koja treba proveriti pre početka](06-rules-before-you-start.md) · Sledeće: [Pregledi, povratne informacije i odbijanje](../08-reviews.md) (na engleskom)