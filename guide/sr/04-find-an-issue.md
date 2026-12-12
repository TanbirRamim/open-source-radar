# 4. Pronađi issue koji možeš da završiš

Dobar prvi issue je mali, jasno opisan, može da se reprodukuje i niko drugi već ne radi na njemu. Upravo na poslednjoj tački većina novih saradnika gubi vreme.

## Gde da tražiš

- **[Indeks issue-a](../../issues/README.md) ovog repozitorijuma** (na engleskom) i [veb-sajt](https://tanbirramim.github.io/open-source-radar/): otvoreni issue-i sa oznakama za nove saradnike, već filtrirani tako da isključuju one koji imaju dodeljenu osobu (assignee) ili povezani otvoreni pull request.
- **Issue tracker samog projekta**, filtriran po njegovim oznakama za nove saradnike.
- **GitHub pretraga**, na primer:

```text
is:issue is:open no:assignee -linked:pr label:"good first issue" language:python
```

`no:assignee` sakriva issue-e koji već imaju dodeljenu osobu, a `-linked:pr` sakriva issue-e koji već imaju povezan pull request. Dodaj `updated:>2026-06-01` (koristi noviji datum) da preskočiš zastarele.

## Oznake koje ćeš viđati

| Oznaka | Šta obično znači |
| --- | --- |
| `good first issue`, `first-timers-only`, `beginner`, `E-easy` | Maintainer-i smatraju da novi saradnik može ovo da uradi, često uz smernice |
| `help wanted`, `PR welcome`, `up-for-grabs` | Maintainer-i žele da neko drugi ovo uradi; nije uvek malo |
| `bug`, `confirmed`, `has: repro` | Stvaran problem (bag); `confirmed` znači da ga je maintainer reprodukovao |
| `needs-triage`, `needs-info`, `question` | Nije spremno: problem još uvek nije razjašnjen |
| `design`, `rfc`, `discussion`, `blocked` | Nije spremno za pull request; čeka se odluka |

Svaki projekat definiše sopstvene oznake. Proveri opise oznaka na stranici **Issues → Labels** tog projekta.

## Da li neko već radi na tome?

Pre nego što napišeš ijedan red koda, proveri sve ovo:

1. **Assignees (dodeljene osobe).** Ako je nekome dodeljeno, zauzeto je.
2. **Povezani pull request-ovi.** Pogledaj desnu bočnu traku („Development“) i vremensku liniju (timeline) za događaje „linked a pull request“ ili „mentioned this issue“ iz PR-ova. Otvoren PR znači da je zauzeto; zatvoren PR koji nije merge-ovan može značiti da je pristup odbijen, zato pročitaj zašto.
3. **Komentari.** Potraži poruke poput „I'd like to work on this“ ili „working on it“. Ako je prijava (claim) skorašnja (par nedelja) i osoba nije prestala da se javlja, izaberi nešto drugo.
4. **Pretraži otvorene pull request-ove** po broju issue-a ili ključnim rečima iz naslova. Ne poveže svaki PR issue kako treba.

Ako je prijava stara i osoba se više ne javlja, obično je u redu ljubazno pitati: „Hi @name, are you still working on this? If not, I'd be happy to pick it up.“ Zatim sačekaj nekoliko dana.

## Možeš li da ga završiš?

Proceni iskreno. Dobar prvi issue za tebe:

- **Ima jasno očekivano ponašanje.** Možeš u jednoj rečenici da kažeš šta bi trebalo da se desi umesto toga.
- **Može da se reprodukuje.** Issue sadrži korake, isečak koda ili komandu koja ne uspeva. Ako nema, reprodukcija je tvoj prvi zadatak, a objavljivanje koraka za reprodukciju je već doprinos.
- **Lokalan je.** Možeš da pretpostaviš koji fajl ili funkcija su uključeni. Pretraži kodnu bazu po poruci o grešci ili nazivu funkcije pomenutim u issue-u.
- **Ne zahteva odluku o dizajnu.** Ako maintainer-i još uvek diskutuju *kako* bi to trebalo da radi, sačekaj.
- **Radi na tvom računaru.** Izbegavaj bagove samo za Windows ako koristiš macOS, bagove za GPU ako nemaš GPU, i slično.

## Brz način da proceniš obim issue-a

Odvoji 20 do 30 minuta pre nego što ga preuzmeš:

1. Kloniraj projekat i jednom pokreni njegove testove (poglavlje 5).
2. Reprodukuj bag ili pronađi mesto u kodu za tu funkcionalnost.
3. Pronađi postojeći test fajl za tu oblast.

Ako si uspeo da prođeš kroz sva tri koraka, issue je verovatno dobre veličine. Ako se i dalje ne snalaziš posle 30 minuta, probaj drugi issue ili postavi konkretno pitanje na samom issue-u (poglavlje 7).

## Lista za proveru

- [ ] Nema dodeljene osobe, nema povezanog otvorenog PR-a i nema skorašnje prijave u komentarima.
- [ ] Mogu u jednoj rečenici da navedem očekivano ponašanje.
- [ ] Reprodukovao sam problem ili tačno znam gde ide izmena.
- [ ] Maintainer-i više ne raspravljaju o pristupu.

Nazad: [Izaberi projekat](03-choose-a-project.md) · Dalje: [Tvoj prvi pull request, korak po korak](../05-first-pull-request.md) (na engleskom)
