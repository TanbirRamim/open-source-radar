# 6. Zasady, które należy sprawdzić przed rozpoczęciem

Każdy projekt ma zasady dotyczące współtworzenia. Niektóre to tylko konwencje; inne decydują o tym, czy Twój pull request w ogóle może zostać scalony, albo czy zostanie automatycznie zamknięty. Sprawdź je **zanim** napiszesz kod.

[Indeks zgłoszeń](../../issues/README.md) pokazuje automatycznie wykryte wskazówki dla każdego projektu. To wskazówki, a nie gwarancje: zawsze czytaj własne pliki projektu.

| Oznaczenie w indeksie | Znaczenie |
| --- | --- |
| ⚠️ AI restricted | Pliki współtworzenia projektu wydają się zabraniać lub mocno ograniczać wkład wygenerowany przez AI |
| 🤖 disclose AI use | Projekt prosi o ujawnienie użycia AI |
| 📄 AI policy | Projekt ma politykę dotyczącą AI; przeczytaj ją |
| ✍️ CLA | Prawdopodobnie musisz podpisać umowę Contributor License Agreement (CLA) |
| 🔏 DCO | Commity prawdopodobnie wymagają linii `Signed-off-by` |

## Gdzie znajdują się zasady

Sprawdź wszystkie poniższe miejsca, nie tylko README:

- `CONTRIBUTING.md` (w katalogu głównym, `.github/` lub `docs/`)
- `.github/PULL_REQUEST_TEMPLATE.md` oraz szablony zgłoszeń
- `CODE_OF_CONDUCT.md`
- `AI_POLICY.md`, `AGENTS.md`, `.github/copilot-instructions.md`, `.github/instructions/`, `.claude/`, `.cursor/rules`
- `DEVELOPMENT.md`, `docs/development/` lub strona o współtworzeniu na witrynie projektu
- `.github/workflows/` (automatyzacja, która oznacza, sprawdza lub zamyka pull requesty)

## Umowy Contributor License Agreement (CLA)

CLA to umowa prawna, która daje projektowi (lub stojącej za nim firmie) prawa do korzystania z Twojego wkładu. Wiele projektów wspieranych przez firmy wymaga jej podpisania.

- Zwykle bot komentuje Twój pierwszy pull request z linkiem. Podpisujesz raz, online, i obejmuje to przyszłe wkłady do tego projektu lub organizacji.
- Niektóre CLA są powiązane z kontem dla całej organizacji, np. EasyCLA fundacji Linux Foundation (używane przez wiele projektów CNCF) lub CLA Google.
- **Czytaj to, co podpisujesz.** Jeśli współtworzysz w imieniu pracodawcy, Twój pracodawca może musieć podpisać korporacyjne CLA.

## Developer Certificate of Origin (DCO)

DCO to lżejsza alternatywa dla CLA: poświadczasz, że masz prawo przesłać kod. Robisz to, dodając linię podpisu do każdego commita:

```bash
git commit -s -m "fix: handle empty username"
# dodaje: Signed-off-by: Your Name <you@example.com>
```

Bot DCO sprawdza każdy commit w pull requeście. Jeśli zapomniałeś, napraw to poleceniem:

```bash
git rebase --signoff upstream/main
git push --force-with-lease
```

Imię i adres e-mail w podpisie muszą być zgodne z autorem commita.

## Wkład wspomagany przez AI

Opiekunowie projektów widzieli zalew niskiej jakości pull requestów wygenerowanych przez AI i wiele projektów ma teraz wyraźne zasady. Bardzo się one różnią:

- **Dozwolone na zwykłych zasadach.** Odpowiadasz za każdą linię i musisz umieć ją wyjaśnić.
- **Dozwolone z ujawnieniem.** Musisz napisać w opisie PR, jakiego narzędzia użyłeś i do czego, albo dodać trailer np. `Assisted-by:` do commitów.
- **Wyłącznie komunikacja napisana przez człowieka.** AI może pomagać w kodzie, ale komentarze w zgłoszeniach i opisy PR muszą być napisane przez Ciebie.
- **Ograniczone lub zakazane.** Niektóre projekty w ogóle nie przyjmują kodu ani dokumentacji wygenerowanej przez AI albo nie pozwalają agentom AI otwierać pull requestów.

Niezależnie od polityki, te zasady obowiązują wszędzie:

- Musisz rozumieć i potrafić obronić każdą zmianę, którą wysyłasz.
- Nigdy nie pozwalaj narzędziu otwierać pull requestów ani pisać komentarzy w Twoim imieniu bez własnego sprawdzenia.
- Dokładnie przestrzegaj zasad ujawniania, gdy projekt je ma. Ukrywanie użycia AI tam, gdzie jest wymagane jego ujawnienie, to szybka droga do blokady w projekcie.

## Automatyzacja antyspamowa i dla nowych współtwórców

Z powodu spamu niektóre projekty uruchamiają workflow, które automatycznie zamykają lub oznaczają pull requesty. W prawdziwych projektach spotyka się takie reguły:

- zamykanie pull requestów z kont, które otworzyły PR-y w wielu niepowiązanych repozytoriach w krótkim czasie
- zamykanie PR-ów od autorów z niedawno odrzuconymi pull requestami gdzie indziej
- zamykanie PR-ów z branchy nazwanych od narzędzi AI (np. `claude/...` lub `codex/...`)
- wymaganie powiązanego zgłoszenia lub etykiety takiej jak `help wanted`, zanim PR zostanie przyjęty
- wymaganie wypełnionego szablonu PR z zaznaczonym każdym polem
- wstrzymywanie CI do czasu zatwierdzenia przez opiekuna dla nowych współtwórców (to jest normalne i nieszkodliwe)

Zajrzyj do `.github/workflows/` po pliki o nazwach takich jak `close-spam`, `first-interaction` lub `pr-checks`, żeby zobaczyć, co obowiązuje. Praktyczna rada: współtwórz regularnie kilka projektów, zamiast otwierać pull requesty w dziesiątkach repozytoriów w jeden tydzień.

## Oświadczenia prawne i licencjonowanie

Kilka projektów prosi o dołączenie oświadczenia w pull requeście, na przykład że napisałeś kod i udostępniasz go na warunkach licencji projektu. Składaj wyłącznie prawdziwe oświadczenia. Wysyłając wkład, zazwyczaj udostępniasz go na licencji projektu, więc sprawdź, czy ta licencja jest dla Ciebie akceptowalna (oraz dla Twojego pracodawcy, jeśli ma to znaczenie).

## Lista kontrolna

- [ ] Przeczytałem/przeczytałam przewodnik współtworzenia, szablon PR oraz politykę AI lub instrukcje dla agentów.
- [ ] Wiem, czy wymagane jest CLA lub podpis DCO.
- [ ] Znam konwencje wiadomości commitów i tytułów PR w projekcie.
- [ ] Sprawdziłem/sprawdziłam `.github/workflows/` pod kątem automatyzacji, która mogłaby zamknąć mój PR.
- [ ] Jeśli pomagało mi AI, wiem czy i jak muszę to ujawnić.

Dalej: [Rozmowy z opiekunami projektu](07-communication.md)
