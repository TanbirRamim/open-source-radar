# 6. Pravila koja treba proveriti pre početka

Svaki projekat ima pravila za doprinošenje. Neka su samo dogovori (konvencije), dok druga odlučuju da li tvoj pull request uopšte može da bude merge-ovan ili će biti automatski zatvoren. Proveri ih **pre** nego što napišeš kod.

[Indeks issue-a](../../issues/README.md) (na engleskom) prikazuje automatski otkrivene napomene za svaki projekat. One su samo smernice, ne i garancija: uvek pročitaj fajlove samog projekta.

| Napomena u indeksu | Značenje |
| --- | --- |
| ⚠️ AI restricted | Izgleda da fajlovi za doprinos projekta zabranjuju ili strogo ograničavaju doprinose generisane pomoću AI-ja |
| 🤖 disclose AI use | Projekat traži da navedeš ako si koristio AI |
| 📄 AI policy | Projekat ima politiku za korišćenje AI-ja; pročitaj je |
| ✍️ CLA | Verovatno treba da potpišeš Contributor License Agreement |
| 🔏 DCO | Commit-i verovatno treba da sadrže red `Signed-off-by` |

## Gde se nalaze pravila

Pogledaj sve ove fajlove, ne samo README:

- `CONTRIBUTING.md` (u root-u, `.github/` ili `docs/`)
- `.github/PULL_REQUEST_TEMPLATE.md` i šablone za issue-e
- `CODE_OF_CONDUCT.md`
- `AI_POLICY.md`, `AGENTS.md`, `.github/copilot-instructions.md`, `.github/instructions/`, `.claude/`, `.cursor/rules`
- `DEVELOPMENT.md`, `docs/development/` ili stranicu o doprinošenju na sajtu projekta
- `.github/workflows/` (automatizacija koja označava, proverava ili zatvara pull request-ove)

## Contributor License Agreements (CLA)

CLA je pravni ugovor kojim projektu (ili kompaniji koja stoji iza njega) daješ pravo da koristi tvoj doprinos. Mnogi projekti iza kojih stoje kompanije zahtevaju potpisivanje ovog ugovora.

- Obično bot ostavi komentar sa linkom na tvom prvom pull request-u. Potpišeš ga jednom, onlajn, i to važi i za buduće doprinose tom projektu ili organizaciji.
- Neki CLA ugovori su vezani za nalog na nivou cele organizacije, kao što je EasyCLA fondacije Linux Foundation (koriste ga mnogi CNCF projekti) ili Google-ov CLA.
- **Pročitaj šta potpisuješ.** Ako doprinosiš u ime poslodavca, možda će tvoj poslodavac morati da potpiše korporativni CLA.

## Developer Certificate of Origin (DCO)

DCO je jednostavnija alternativa CLA ugovoru: potvrđuješ da imaš pravo da pošalješ taj kod. To radiš dodavanjem sign-off reda u svaki commit:

```bash
git commit -s -m "fix: handle empty username"
# adds: Signed-off-by: Your Name <you@example.com>
```

DCO bot proverava svaki commit u pull request-u. Ako si zaboravio, ispravi to sa:

```bash
git rebase --signoff upstream/main
git push --force-with-lease
```

Ime i email u sign-off redu moraju da se poklapaju sa autorom commit-a.

## Doprinosi uz pomoć AI-ja

Maintainer-i su zatrpani nekvalitetnim pull request-ovima generisanim pomoću AI-ja, pa mnogi projekti sada imaju jasna pravila. Ona se dosta razlikuju:

- **Dozvoljeno uz uobičajene standarde.** Odgovoran si za svaki red koda i moraš da umeš da ga objasniš.
- **Dozvoljeno uz napomenu.** Moraš u opisu PR-a da navedeš koji alat si koristio i za šta, ili da u commit-e dodaš red poput `Assisted-by:`.
- **Samo komunikacija koju piše čovek.** AI može da pomogne oko koda, ali komentare na issue-ima i opise PR-ova moraš da napišeš sam.
- **Ograničeno ili zabranjeno.** Neki projekti uopšte ne prihvataju kod ili dokumentaciju generisane pomoću AI-ja, niti dozvoljavaju AI agentima da otvaraju pull request-ove.

Bez obzira na pravila, sledeće važi svuda:

- Moraš da razumeš i umeš da obrazložiš svaku izmenu koju šalješ.
- Nikada ne dozvoli alatu da otvara pull request-ove ili ostavlja komentare u tvoje ime bez tvoje prethodne provere.
- Dosledno prati pravila o navođenju AI-ja kada ih projekat ima. Skrivanje korišćenja AI-ja tamo gde je obavezno navođenje najbrži je način da dobiješ zabranu pristupa projektu.

## Automatizacija protiv spama i za nove saradnike

Zbog spama, neki projekti pokreću workflow-ove koji automatski zatvaraju ili označavaju pull request-ove. Pravila viđena u stvarnim projektima uključuju:

- zatvaranje pull request-ova sa naloga koji su u kratkom vremenu otvorili PR-ove u mnogo nepovezanih repozitorijuma
- zatvaranje PR-ova od autora čiji su pull request-ovi nedavno odbijeni negde drugde
- zatvaranje PR-ova sa grana nazvanih po AI alatima (na primer `claude/...` ili `codex/...`)
- zahtevanje povezanog issue-a ili oznake poput `help wanted` pre nego što PR bude prihvaćen
- zahtevanje popunjenog PR šablona sa označenim svim poljima
- pauziranje CI-ja dok ga maintainer ne odobri za nove saradnike (ovo je uobičajeno i bezopasno)

Pogledaj u `.github/workflows/` fajlove sa nazivima poput `close-spam`, `first-interaction` ili `pr-checks` da vidiš šta važi. Praktičan savet: doprinosi redovno nekolicini projekata umesto da otvaraš pull request-ove u desetinama repozitorijuma za jednu nedelju.

## Pravne izjave i licenciranje

Nekoliko projekata traži da u pull request uključiš izjavu, na primer da si sam napisao kod i da ga licenciraš pod uslovima projekta. Daj samo izjave koje su istinite. Slanjem doprinosa po pravilu ga licenciraš pod licencom projekta, pa proveri da je ta licenca prihvatljiva za tebe (i za tvog poslodavca, ako je relevantno).

## Lista za proveru

- [ ] Pročitao sam vodič za doprinos, PR šablon i sva pravila za AI ili uputstva za agente.
- [ ] Znam da li je potreban CLA ili DCO potpis.
- [ ] Znam konvencije projekta za poruke commit-a i naslove PR-ova.
- [ ] Proverio sam `.github/workflows/` da vidim postoji li automatizacija koja bi mogla da zatvori moj PR.
- [ ] Ako mi je AI pomogao, znam da li i kako moram to da navedem.

Nazad: [Tvoj prvi pull request, korak po korak](05-first-pull-request.md) · Dalje: [Komunikacija sa maintainer-ima](../07-communication.md) (na engleskom)
