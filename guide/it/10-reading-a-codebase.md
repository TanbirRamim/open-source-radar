# 10. Leggere una codebase

Un ostacolo comune all'inizio è aprire un progetto con migliaia di file senza sapere da dove cominciare. Non devi capirlo tutto, ti basta il percorso che porta dalla issue al codice che modificherai.

## Da dove iniziare a guardare

Quando scarichi un nuovo repository, non cercare di leggere ogni file. Usa invece questi punti di ingresso:

- **Leggi la documentazione di base:**
  - **`README.md`:** spiega cosa fa davvero il progetto, come è strutturato e come installarlo ed eseguirlo sul tuo computer.
  - **`CONTRIBUTING.md`:** spiega le regole del progetto per chi contribuisce, comprese le linee guida sullo stile del codice, come aprire le pull request e come i manutentori si aspettano che tu invii le modifiche.
- **Trova ed esegui i test:**
  - **Cosa sono i test?** I test sono file di codice separati, scritti per verificare automaticamente che l'app funzioni correttamente, senza dover provare a mano ogni funzionalità con i clic.
  - **Dove si trovano?** Cerca una cartella dedicata `tests/` o `test/` nella root del progetto, oppure controlla accanto ai file sorgente nomi come `auth.test.js` o `auth_spec.rb`.
  - **Come eseguirli:** controlla `README.md` o `CONTRIBUTING.md` per trovare il comando esatto (come `npm test`, `pytest` o `cargo test`). Eseguirli ti conferma che la tua configurazione funziona.
- **Cerca il testo dell'errore o la stringa dell'interfaccia indicati nella issue:** se la tua issue cita un messaggio di errore specifico o l'etichetta di un pulsante, usa la ricerca globale del tuo editor (`Ctrl+Shift+F` oppure `Cmd+Shift+F`) per trovare esattamente dove quel testo è definito nel codice.

## Archeologia con Git

Quando hai trovato il file da modificare, Git può mostrarti la sua storia:

| Comando | Cosa fa |
| --- | --- |
| `git log -p path/to/file` | Mostra ogni modifica fatta a un file e il motivo |
| `git blame path/to/file` | Mostra chi ha scritto ogni riga e in quale commit |

## Seguire l'esecuzione e la cronologia

- **Parti dal punto di ingresso:** individua dove inizia l'esecuzione (per esempio `main()`, un gestore di route di un'API o il componente principale dell'interfaccia) e segui le chiamate di funzione fino alla logica.
- **Guarda le pull request unite di recente:** cerca tra le PR chiuse del repository quelle che hanno toccato la stessa area. Ti mostrano come i manutentori si aspettano che le modifiche vengano formattate e testate.

## Checklist

- [ ] Ho letto `README.md` per capire cosa fa il progetto e come eseguirlo.
- [ ] Ho letto `CONTRIBUTING.md` per conoscere le regole e le linee guida di stile del progetto.
- [ ] Ho trovato la suite di test, l'ho eseguita e mi sono assicurato che tutti i test passino in locale.
- [ ] Ho cercato il testo dell'errore o la stringa dell'interfaccia indicati nella issue per individuare i file rilevanti.
- [ ] Ho controllato le pull request unite di recente o la cronologia di Git per capire le convenzioni.

Torna all'[indice della guida](README.md) · Trova la tua prossima issue nell'[indice delle issue](../../issues/README.md).
