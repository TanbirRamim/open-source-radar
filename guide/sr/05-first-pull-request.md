# 5. Tvoj prvi pull request, korak po korak

Ovo je ceo postupak, od forkovanja do otvaranja pull request-a. Zameni `OWNER/REPO` projektom, a `your-username` svojim GitHub korisničkim imenom.

## 1. Fork i kloniranje

**Fork** je tvoja kopija repozitorijuma na GitHubu. Izmene šalješ u svoj fork, a zatim tražiš da ih originalni projekat (zvan **upstream**) preuzme.

```bash
gh repo fork OWNER/REPO --clone
cd REPO
git remote -v
# origin    https://github.com/your-username/REPO.git  (your fork)
# upstream  https://github.com/OWNER/REPO.git          (the original)
```

Bez GitHub CLI-ja: klikni **Fork** na stranici repozitorijuma, pa:

```bash
git clone https://github.com/your-username/REPO.git
cd REPO
git remote add upstream https://github.com/OWNER/REPO.git
```

> Veliki repozitorijum? `git clone --filter=blob:none URL` preuzima sadržaj fajlova tek kada zatreba, pa je mnogo brži.

## 2. Napravi granu

Nikada ne radi direktno na podrazumevanoj grani svog forka. Svaku izmenu započni od najnovijeg upstream koda:

```bash
git fetch upstream
git switch -c fix-empty-username upstream/main   # use the project's default branch name
```

Daj granama ime po izmeni, na primer `fix-empty-username` ili `docs-install-windows`.

## 3. Pokreni testove pre izmene

Prati `CONTRIBUTING.md` ili `DEVELOPMENT.md` projekta. [Kratka uputstva za jezike](../../languages/README.md) prikazuju uobičajene komande. Pokreni testove na neizmenjenom kodu:

- Ako prođu, imaš ispravnu polaznu tačku.
- Ako neki već padaju, zabeleži koji. To nisu tvoje greške i treba ih pomenuti u PR-u ako su bitne.

## 4. Reprodukuj problem

Pre popravke pokaži da se problem javlja na tvom računaru. Zapiši šta se dešava i šta bi trebalo da se desi. Ako ne možeš da ga reprodukuješ, reci to na issue-u (uz verziju i okruženje) umesto da nagađaš.

## 5. Napiši test koji pada

Pronađi testove za kod koji menjaš i dodaj test koji pokazuje grešku. Pokreni ga i proveri da pada. Tako i ti i reviewer znate da test zaista pokriva problem.

Ne zahteva svaka izmena test (na primer ispravka dokumentacije), ali ga ispravke grešaka gotovo uvek traže.

## 6. Napravi najmanju izmenu

- Menjaj samo ono što issue zahteva. Izbegni usputno preuređivanje, preimenovanje i formatiranje nepovezanog koda.
- Prati stil okolnog koda.
- Ponovo pokreni test iz prethodnog koraka. Sada treba da prođe.

## 7. Pokreni sve provere lokalno

Pokreni ono što projekat koristi u CI-ju, bar za oblast koju si menjao:

- testove (ili relevantni deo)
- formatter (na primer `prettier`, `black`/`ruff format`, `cargo fmt`, `gofmt`)
- linter (na primer `eslint`, `ruff`, `clippy`, `go vet`)
- proveru tipova ako je projekat koristi (na primer `tsc`, `mypy`)

Neki projekti traže i zapis promene ili changeset.

## 8. Napravi commit

```bash
git add path/to/changed/files
git commit
```

Napiši jasnu poruku. Pogledaj konvencije projekta (`git log --oneline -20`). Čest oblik je:

```text
parser: handle empty username in login prompt

An empty username made the prompt loop forever because validation
rejected it without telling the user. Show the validation error and
ask again instead.

Fixes #1234
```

- Prvi red je kratak sažetak, često sa prefiksom oblasti ili tipom kao `fix:` ili `docs:`.
- Telo objašnjava problem i zašto ga izmena rešava.
- `Fixes #1234` automatski zatvara issue kada se PR spoji.
- Ako projekat traži DCO potpis, koristi `git commit -s` (poglavlje 6).

## 9. Pošalji izmene i otvori pull request

```bash
git push -u origin fix-empty-username
gh pr create --repo OWNER/REPO --fill   # or open the link git prints, in your browser
```

Popuni PR šablon ako postoji. Ukratko: šta nije radilo, šta si promenio i kako si proverio izmenu (poglavlje 7).

## 10. Održavaj granu ažurnom

Ako se upstream promeni pre nego što PR bude spojen i pojave se konflikti:

```bash
git fetch upstream
git rebase upstream/main
# fix any conflicts, then: git add <files> && git rebase --continue
git push --force-with-lease
```

`--force-with-lease` je bezbedniji način da ažuriraš granu čiju si istoriju prepisao: odbija da pregazi commit-e koje nemaš lokalno. Koristi ga samo na svojim granama. Neki projekti više vole spajanje `upstream/main` u tvoju granu; prati njihova pravila.

## Male izmene dokumentacije bez Gita

Za slovnu grešku ili pokvaren link možeš preskočiti kloniranje i koristiti GitHub editor:

1. Otvori fajl na stranici originalnog repozitorijuma i klikni olovku.
2. Napravi izmenu i proveri Preview.
3. Klikni „Commit changes...“, izaberi novu granu i ime poput `fix-readme-typo`.
4. Klikni „Propose changes“, pa „Create pull request“ i popuni opis.

Ovo je samo za male izmene teksta. Za sve što traži build ili testove prođi prethodne korake.

## Lista za proveru

- [ ] Grana je napravljena od najnovije upstream podrazumevane grane.
- [ ] Testovi su prošli pre izmene (ili sam zabeležio postojeće greške).
- [ ] Reprodukovao sam problem i napisao test koji je pre popravke padao.
- [ ] Diff sadrži samo izmene potrebne za ovaj issue.
- [ ] Testovi, formatter i linter prolaze lokalno.
- [ ] Commit prati pravila projekta i pominje issue.
- [ ] Popunio sam PR šablon.

Nazad: [Pronađi issue koji možeš da završiš](04-find-an-issue.md) · Dalje: [Pravila koja treba proveriti pre početka](../06-rules-before-you-start.md) (na engleskom)
