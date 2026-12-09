# 2. Podešavanje alata

Potrebni su ti Git, GitHub nalog, način autentifikacije, editor i alati za programski jezik projekta koji izabereš. Ovo podešavanje radiš samo jednom i traje oko sat vremena.

## Git

Instaliraj Git:

- **macOS:** `xcode-select --install` (instalira Git zajedno sa Command Line Tools), ili `brew install git` uz [Homebrew](https://brew.sh).
- **Windows:** [Git for Windows](https://git-scm.com/download/win). Uključuje Git Bash, terminal u kome rade komande iz ovog vodiča.
- **Linux:** tvoj package manager, na primer `sudo apt install git` ili `sudo dnf install git`.

Reci Gitu ko si. Koristi isti email kao na GitHub nalogu (ili GitHub-ovu privatnu noreply adresu, pogledaj ispod) da bi se tvoji commit-ovi povezali sa tvojim profilom:

```bash
git config --global user.name "Your Name"
git config --global user.email "you@example.com"
git config --global init.defaultBranch main
git config --global pull.rebase true
```

### Sakrij svoj email (opciono)

GitHub svakom nalogu daje noreply adresu poput `12345678+username@users.noreply.github.com`. Svoju pronađi u **Settings → Emails**, uključi **Keep my email addresses private** i tu adresu koristi kao `user.email`. Commit-ovi se i dalje računaju na tvom profilu.

> **Česta greška:** commit sa email adresom koja nije dodata na tvoj GitHub nalog. Takvi commit-ovi se prikazuju bez tvog avatara i ne računaju se na profilu. Proveri sa `git config user.email` i uporedi sa **Settings → Emails**.

## GitHub nalog i autentifikacija

1. Napravi nalog na [github.com](https://github.com). Izaberi ozbiljno korisničko ime; pojavljuje se uz svaki doprinos.
2. Uključi dvofaktorsku autentifikaciju u **Settings → Password and authentication**. Mnoge organizacije je zahtevaju.
3. Podesi način na koji se Git autentifikuje. Najlakši je GitHub CLI:

```bash
# macOS: brew install gh   Windows: winget install GitHub.cli   Linux: pogledaj cli.github.com
gh auth login          # izaberi GitHub.com, HTTPS i prijavi se preko browser-a
gh auth setup-git      # omogućava git push preko HTTPS-a sa tom prijavom
```

Alternativa je da [dodaš SSH ključ](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/generating-a-new-ssh-key-and-adding-it-to-the-ssh-agent) i kloniraš preko `git@github.com:` URL-ova.

## Editor

Koristi ono što ti prija. [VS Code](https://code.visualstudio.com) je čest izbor: ima dobru Git integraciju, a zvanična proširenja za jezike daju formatiranje i proveru grešaka. JetBrains IDE-ovi, Neovim, Zed i Emacs su takođe u redu.

Dva podešavanja štede te komentara na review-u:

- **Format on save** sa formatterom projekta (Prettier, Black, rustfmt, gofmt i slično).
- **Poštuj `.editorconfig`**. Mnogi projekti ga imaju da bi podesili uvlačenje i završetke redova.

## Git komande koje ćeš stvarno koristiti

| Komanda | Šta radi |
| --- | --- |
| `git clone URL` | Preuzima repozitorijum |
| `git status` | Prikazuje šta je promenjeno |
| `git switch -c fix-typo` | Pravi novi branch i prebacuje te na njega |
| `git add path/to/file` | Priprema (stage) izmenu za sledeći commit |
| `git commit -m "message"` | Snima pripremljene izmene |
| `git push -u origin fix-typo` | Šalje tvoj branch na GitHub |
| `git fetch upstream` | Preuzima najnovije izmene iz originalnog projekta |
| `git rebase upstream/main` | Primenjuje tvoje commit-ove povrh tih izmena |
| `git log --oneline -10` | Prikazuje poslednje commit-ove |
| `git diff` | Prikazuje izmene koje nisu pripremljene (`git diff --staged` za pripremljene) |

Ako nikad nisi koristio Git, prvo odvoji 30 minuta za [Learn Git Branching](https://learngitbranching.js.org). Interaktivan je i pokriva tačno ono što ti treba.

## Alati za programske jezike

Instaliraj alate za projekat koji izabereš, u verziji koju projekat traži (potraži fajlove kao što su `.nvmrc`, `.python-version`, `rust-toolchain.toml`, `go.mod`, `.tool-versions`). [Brzi vodiči po jezicima](../../languages/README.md) (na engleskom) navode uobičajene komande za svaki jezik.

Version manager-i sve to olakšavaju:

- **Više jezika:** [mise](https://mise.jdx.dev) ili [asdf](https://asdf-vm.com)
- **Node.js:** [fnm](https://github.com/Schniz/fnm) ili nvm. Za podešavanje pnpm-a, Yarn-a i Corepack-a pogledaj [JavaScript quickstart](../../languages/javascript.md#setup) (na engleskom).
- **Python:** [uv](https://docs.astral.sh/uv/) (`uv python install 3.12`)
- **Rust:** [rustup](https://rustup.rs)
- **Go:** zvanični installer ili tvoj package manager; Go sam preuzima novije verzije kad ih `go.mod` zahteva

## Lista za proveru

- [ ] `git --version` radi, a `git config user.email` odgovara email adresi na mom GitHub nalogu.
- [ ] Dvofaktorska autentifikacija je uključena.
- [ ] `gh auth status` (ili `ssh -T git@github.com`) pokazuje da mogu da se autentifikujem.
- [ ] Moj editor formatira kod pri snimanju.

Nazad: [Zašto doprinositi i šta se računa](01-why-contribute.md) · Dalje: [Izbor projekta](../03-choose-a-project.md) (na engleskom)
