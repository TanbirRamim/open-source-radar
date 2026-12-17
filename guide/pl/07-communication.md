# 7. Rozmowy z opiekunami projektu

Opiekunowie (maintainers) to zazwyczaj wolontariusze albo zapracowani inżynierowie, którzy przeglądają zgłoszenia obok własnej pracy. Jasna, krótka i konkretna komunikacja pozwala szybciej uzyskać przyjazną odpowiedź.

## Zgłaszanie chęci pracy nad zadaniem (claiming)

Niektóre projekty proszą o komentarz przed rozpoczęciem pracy, a inne mówią po prostu „otwórz PR”. Sprawdź przewodnik współtworzenia. Jeśli zostawiasz komentarz, zadbaj o to, żeby był konkretny:

> Odtworzyłem ten błąd w wersji 4.2.1: `tool --flag ""` zapętla się w nieskończoność zamiast wyświetlić błąd. Sprawdzenie w `src/prompt.ts` odrzuca puste wejście bez wypisania powodu. Planuję wypisać komunikat walidacji i zapytać ponownie, wraz z testem w `prompt.test.ts`. Czy mogę się tym zająć?

To działa znacznie lepiej niż samo „Czy mogę nad tym popracować?”, bo pokazuje, że rozumiesz problem, i pozwala opiekunowi skorygować podejście, zanim poświęcisz na nie czas.

Nie rezerwuj kilku zadań naraz i nie zgłaszaj się do zadania, którego nie zaczniesz w tym tygodniu.

## Proszenie o pomoc

Gdy utkniesz, zapytaj pod zadaniem (albo na czacie projektu, jeśli istnieje) i dołącz:

- co próbujesz zrobić
- czego już próbowałeś/próbowałaś
- co się stało, wraz z dokładnym komunikatem błędu lub wynikiem
- swoje środowisko, gdy ma znaczenie (system operacyjny, wersja języka, wersja projektu)

Podlinkuj konkretną linię kodu, o którą pytasz. A czekając na odpowiedź, szukaj dalej: jeśli sam/sama znajdziesz rozwiązanie, opisz je w komentarzu.

## Pisanie opisu pull requesta

Recenzenci przeglądają wiele pull requestów. Spraw, by Twój był łatwy do zrozumienia w 30 sekund.

**Dobrze:**

> Fixes #1234.
>
> `login` pytał o login w nieskończoność, gdy nazwa użytkownika była pusta, ponieważ `validateUsername` zwracało błąd ignorowany przez pętlę. Pętla teraz wypisuje komunikat walidacji przed ponownym zapytaniem.
>
> Dodano test w `prompt.test.ts`, który nie przechodzi bez tej zmiany. `npm test` i `npm run lint` przechodzą lokalnie.

**Dlaczego to działa:** wskazuje powiązane zadanie, wyjaśnia co było nie tak i dlaczego, opisuje zmianę oraz sposób weryfikacji. Bez lania wody.

Unikaj:

- Długich wygenerowanych podsumowań, list punktowanych dla każdego zmienionego pliku czy rozbudowanych nagłówków przy dziesięciolinijkowej zmianie.
- Marketingowego języka („Ten PR znacząco ulepsza...”).
- Twierdzeń, których nie sprawdziłeś/sprawdziłaś („naprawia wszystkie powiązane problemy”).
- Zostawiania tekstu zastępczego z szablonu PR.

Jeśli jest coś, o czym recenzenci powinni wiedzieć, napisz to wprost: „Nie byłem pewien, czy puste nazwy użytkowników powinny być dozwolone dla własnych rejestrów, więc zostawiłem tam dotychczasowe zachowanie”.

## Ton wypowiedzi

- Bądź uprzejmy/uprzejma i zakładaj dobre intencje, nawet gdy ktoś odpowiada krótko.
- Podziękuj recenzentom za poświęcony czas raz. Nie musisz dziękować pod każdym pojedynczym komentarzem.
- Nie oznaczaj opiekunów wielokrotnie za pomocą `@` i nie pinguj osób niezwiązanych ze zmianą.
- Prowadź dyskusję pod zadaniem lub pull requestem, a nie w wiadomościach prywatnych, chyba że zostaniesz o to poproszony/poproszona.
- Pisz własnymi słowami. Opiekunowie chcą mieć pewność, że autor rozumie wprowadzaną zmianę.

## Przypomnienie (follow-up)

Jeśli po około tygodniu nie ma odpowiedzi, jedno uprzejme przypomnienie jest w porządku:

> Uprzejme przypomnienie: ten PR jest gotowy do review, gdy tylko ktoś znajdzie chwilę. Chętnie wprowadzę ewentualne poprawki.

Jeśli projekt ma kanał na czacie dla współtwórców, jednorazowe zapytanie tam również jest w porządku. Potem odpuść: niektóre projekty po prostu działają wolniej.

## Lista kontrolna

- [ ] Mój komentarz zgłaszający chęć pracy (jeśli jest wymagany) pokazuje, że rozumiem problem.
- [ ] Mój opis PR wyjaśnia, co było nie tak, co się zmieniło, jak to przetestowałem/przetestowałam, i linkuje do zadania.
- [ ] Usunąłem/usunęłam tekst zastępczy z szablonu.
- [ ] Moje przypomnienia są uprzejme i odpowiednio rozłożone w czasie.

Wstecz: [Zasady, które należy sprawdzić przed rozpoczęciem](06-rules-before-you-start.md) · Dalej: [Recenzje, opinie i odrzucenie zmian](../08-reviews.md) (po angielsku)
