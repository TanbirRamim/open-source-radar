# 7. Komunikacija sa maintainer-ima

Maintainer-i su uglavnom volonteri ili zauzeti in?enjeri koji pregledaju doprinose pored svog redovnog posla. Jasna, kratka i konkretna komunikacija poma?e da dobije? br?e i ljubaznije odgovore.

## Preuzimanje issue-a

Neki projekti ?ele da ostavi? komentar pre nego ?to po?ne?, dok drugi ka?u: ?Samo otvori PR?. Proveri vodi? za doprino?enje. Kada ostavlja? komentar, potrudi se da bude koristan:

> Mogu da reprodukujem ovaj problem u verziji 4.2.1: `tool --flag ""` ulazi u beskona?nu petlju umesto da prika?e gre?ku. Provera u `src/prompt.ts` odbacuje prazan unos, ali ne prikazuje razlog. Planiram da prika?em poruku o validaciji i ponovo zatra?im unos, uz test u `prompt.test.ts`. Da li mogu da nastavim?

Ovo je mnogo bolje od komentara ?Mogu li da radim na ovome?? jer pokazuje da si razumeo problem i omogu?ava maintainer-u da ispravi tvoj pristup pre nego ?to potro?i? vreme na rad.

Nemoj preuzimati vi?e issue-a odjednom i nemoj preuzimati issue koji ne planira? da zapo?ne? ove nedelje.

## Tra?enje pomo?i

Kada zapne?, pitaj na issue-u (ili u chatu projekta, ako postoji) i uklju?i slede?e informacije:

- ?ta poku?ava? da uradi?
- ?ta si ve? poku?ao
- ?ta se dogodilo, uz ta?nu poruku o gre?ci ili izlaz
- tvoje okru?enje kada je va?no (operativni sistem, verzija jezika, verzija projekta)

Dodaj link do linije koda o kojoj pita?. Zatim nastavi da istra?uje? dok ?eka? odgovor: ako prona?e? re?enje, objavi ga.

## Pisanje opisa pull request-a

Revieweri pregledaju mnogo pull request-ova. Olak?aj im da razumeju tvoj PR za 30 sekundi.

**Dobar primer:**

> Fixes #1234.
>
> `login` je beskona?no ponavljao zahtev za unos kada je korisni?ko ime bilo prazno, jer je `validateUsername` vra?ao gre?ku koju je petlja za unos ignorisala. Sada petlja prikazuje poruku o validaciji pre nego ?to ponovo zatra?i unos.
>
> Dodat je test u `prompt.test.ts` koji ne prolazi bez ove izmene. `npm test` i `npm run lint` uspe?no prolaze lokalno.

**Za?to je ovo dobro:** povezuje issue, obja?njava ?ta nije bilo u redu i za?to, navodi ?ta je promenjeno i kako je izmena proverena. Bez suvi?nog teksta.

Izbegavaj:

- Duga?ke automatski generisane sa?etke, liste svake izmenjene datoteke ili naslove za izmenu od deset linija.
- Marketin?ki jezik (?Ovaj PR zna?ajno unapre?uje...?).
- Tvrdnje koje nisi proverio (?re?ava sve povezane probleme?).
- Ostavljanje teksta za zamenu iz PR ?ablona.

Ako postoji ne?to ?to bi revieweri trebalo da znaju, reci to direktno: ?Nisam bio siguran da li prazna korisni?ka imena treba dozvoliti za prilago?ene registre, pa sam tamo zadr?ao postoje?e pona?anje.?

## Ton komunikacije

- Budi ljubazan i pretpostavi dobre namere, ?ak i kada je neko kratak u komunikaciji.
- Zahvali reviewerima na vremenu, jednom. Nema potrebe da se zahvaljuje? za svaki komentar.
- Nemoj stalno ozna?avati maintainer-e pomo?u @ niti slati podsetnike ljudima koji nisu uklju?eni.
- Diskusiju vodi na issue-u ili pull request-u, a ne u privatnim porukama, osim ako te neko na to ne pozove.
- Pi?i svojim re?ima. Maintainer-i ?ele da znaju da osoba razume izmenu.

## Naknadno javljanje

Ako nema odgovora nakon otprilike nedelju dana, u redu je poslati jedan ljubazan podsetnik:

> Samo ljubazan podsetnik: ovo je spremno za review kada neko bude imao vremena. Rado ?u uneti izmene.

Ako projekat ima kanal za chat saradnika, mo?e? i tamo jednom da pita?. Nakon toga sa?ekaj: neki projekti jednostavno sporo odgovaraju.

## Lista za proveru

- [ ] Moj komentar za preuzimanje issue-a (ako je potreban) pokazuje da sam razumeo problem.
- [ ] Opis mog PR-a obja?njava ?ta nije bilo u redu, ?ta je promenjeno, kako sam testirao izmenu i povezuje issue.
- [ ] Uklonio sam tekst za zamenu iz ?ablona.
- [ ] Moji naknadni podsetnici su pristojni i dovoljno vremenski razmaknuti.

Nazad: [Pravila koja treba proveriti pre po?etka](06-rules-before-you-start.md) ? Dalje: [Review, povratne informacije i odbijanje](../08-reviews.md) (na engleskom)
