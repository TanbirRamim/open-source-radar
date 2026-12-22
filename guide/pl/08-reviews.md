# 8. Recenzje, opinie i odrzucenie zmian

Otwarcie pull requesta to środek procesu, a nie jego koniec. To, jak podejdziesz do review, decyduje o tym, czy zmiana zostanie scalona.

## Gdy CI nie przechodzi

1. Otwórz niespełniający wymagań check i czytaj log od pierwszego błędu, a nie od ostatniej linii.
2. Ustal, czy to Twoja zmiana go spowodowała:
   - **Błąd formatowania lub lintera:** uruchom formater lub linter lokalnie i zatwierdź wynik.
   - **Nie przechodzi test, którego dotykałeś/dotykałaś:** napraw go lokalnie i wypchnij poprawkę.
   - **Nie przechodzi niepowiązany test**, który nie przechodzi również na domyślnej gałęzi, albo zadanie wygląda na niestabilne (timeouty, błędy sieciowe): napisz o tym w komentarzu wraz z linkiem do tego samego błędu w innym miejscu. Nie próbuj naprawiać niepowiązanych błędów w swoim PR, chyba że zostaniesz o to poproszony/poproszona.
3. Wypychaj poprawki jako nowe commity, chyba że projekt prosi o ich spłaszczenie/squash — zobacz [jak wykonać squash](../faq.md#the-maintainer-asked-me-to-squash-my-commits-how-do-i-do-that) (po angielsku).

Wiele projektów wymaga, aby opiekun zatwierdził uruchomienie CI dla osób wnoszących wkład po raz pierwszy. Jeśli przy checkach widnieje status „awaiting approval”, to normalne: poczekaj.

## Gdy otrzymujesz prośby o zmiany

- **Przeczytaj każdy komentarz, zanim odpowiesz.** Niektóre mogą od siebie zależeć.
- **Wprowadź wymagane zmiany albo wyjaśnij, dlaczego tego nie robisz.** Nie zgadzać się jest w porządku, jeśli podasz powód; ignorowanie komentarza nie jest.
- **Odpowiedz na każdy komentarz**, opisując, co zrobiłeś/zrobiłaś („Zrobione w abc123” albo „Zmienione na użycie istniejącej funkcji pomocniczej”). Pozwól recenzentowi zamykać wątki (resolve conversations), chyba że projekt prosi, byś robił(a) to samodzielnie.
- **Wypchnij zmiany, a potem ponownie poproś o review** za pomocą przycisku w pull requeście albo zostaw krótki komentarz, że wszystko jest znów gotowe.
- **Trzymaj się zakresu.** Jeśli recenzent prosi o coś znacznie większego, zaproponuj osobne zadanie (follow-up issue), zamiast rozbudowywać ten pull request.

Komentarze z review dotyczą kodu, nie Ciebie. Nawet doświadczeni współtwórcy przechodzą w nowym projekcie przez wiele rund opinii.

## Automatyczni recenzenci

Niektóre projekty używają botów, które publikują automatyczne review. Traktuj ich komentarze jako sugestie: naprawiaj realne problemy, które znajdują, i uprzejmie zaznaczaj, gdy dana sugestia nie ma zastosowania. Ostateczną decyzję podejmują ludzie — opiekunowie projektu.

## Gdy nic się nie dzieje

Cisza jest częsta i zazwyczaj oznacza „zajęci”, a nie „nie”.

- Po tygodniu lub dwóch napisz jedno uprzejme przypomnienie ([rozdział 7](07-communication.md#przypomnienie-follow-up)).
- Sprawdź, czy projekt ma kolejkę review albo etykiety w rodzaju `waiting-on-review`.
- Pilnuj, żeby Twoja gałąź dała się scalić: rozwiązuj konflikty, gdy się pojawią.
- Po miesiącu lub dłużej możesz zapytać, czy zmiana jest nadal potrzebna. Jeśli nie, jej samodzielne zamknięcie jest w porządku i bywa doceniane.

## Gdy Twój pull request zostanie zamknięty

Zdarza się to każdemu. Najczęstsze powody:

| Powód | Co zrobić |
| --- | --- |
| Ktoś inny naprawił to pierwszy | Zamknij swój PR, podziękuj im i następnym razem wybierz zadanie wcześniej po jego zgłoszeniu |
| Opiekunowie chcą innego podejścia | Zapytaj, czy zaakceptowaliby poprawioną wersję, albo pozwól im zrobić to po swojemu |
| Poza zakresem projektu | Zaakceptuj to; zapytaj, czy sens miałby plugin albo osobny pakiet |
| Niska jakość lub niejasność | Przeczytaj uważnie feedback; Twój następny PR w tym projekcie musi być wyraźnie lepszy |
| Zamknięty przez automatyzację | Przeczytaj wiadomość bota i plik workflow; popraw to, o co prosi, albo skontaktuj się z opiekunami |
| Brak odpowiedzi, zamknięty jako nieaktualny (stale) | Uprzejmie zapytaj, czy chcieliby go ponownie otworzyć; jeśli nie, idź dalej |

Zamknięty pull request z uprzejmą, konstruktywną odpowiedzią nadal zostawia dobre wrażenie.

## Po scaleniu

- Usuń swoją gałąź (GitHub udostępnia do tego przycisk).
- Zaktualizuj domyślną gałąź swojego forka: `git fetch upstream && git switch main && git rebase upstream/main && git push`.
- Zanotuj, czego się nauczyłeś/nauczyłaś o procesie projektu. Twój drugi pull request w tym miejscu pójdzie znacznie szybciej.

## Lista kontrolna

- [ ] Przeczytałem/przeczytałam logi CI od pierwszego błędu i oddzieliłem/oddzieliłam własne błędy od wcześniej istniejących.
- [ ] Odpowiedziałem/odpowiedziałam na każdy komentarz z review i ponownie poprosiłem/poprosiłam o review.
- [ ] Utrzymałem/utrzymałam mały zakres pull requesta.
- [ ] Przypominałem/przypominałam się uprzejmie, najwyżej raz w tygodniu.

Wstecz: [Rozmowy z opiekunami projektu](07-communication.md) · Dalej: [Kontynuuj swoją przygodę](../09-keep-going.md) (po angielsku)
