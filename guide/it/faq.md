<a id="newcomer-faq"></a>
# Domande frequenti per chi inizia

Risposte brevi alle domande che le persone si pongono più spesso prima e dopo la prima pull request. Ogni risposta rimanda al capitolo che racconta tutta la storia.

<a id="before-you-start"></a>
## Prima di iniziare

<a id="do-i-need-to-ask-before-working-on-an-issue"></a>
### Devo chiedere prima di lavorare su una issue?

Dipende dal progetto. Guarda `CONTRIBUTING.md`: alcuni progetti vogliono un commento prima, altri assegnano le issue con un comando `/claim` o `/assign`, altri ancora dicono «apri pure una PR». Se la guida non dice nulla e la issue è piccola, di solito va bene aprire direttamente una pull request. Per qualcosa di più grande, commenta prima, così nessuno perde tempo. Vedi il [capitolo 7](07-communication.md#prendere-in-carico-una-issue).

<a id="how-do-i-claim-an-issue-without-sounding-like-everyone-else"></a>
### Come prendo in carico una issue senza sembrare uguale a tutti gli altri?

Evita il solito «Posso lavorare su questa issue?». Scrivi cosa hai trovato e cosa intendi modificare, in due o tre frasi. Così il manutentore può dirti di sì, oppure suggerirti un approccio migliore prima che tu scriva codice. Nel [capitolo 7](07-communication.md#prendere-in-carico-una-issue) trovi un esempio.

<a id="someone-commented-ill-take-this-weeks-ago-and-never-opened-a-pr-can-i-take-it"></a>
### Qualcuno ha scritto «ci penso io» settimane fa e non ha mai aperto una PR. Posso prenderla io?

Chiedi prima nella issue: «Stai ancora lavorando a questo? Se no, vorrei occuparmene io.» Se dopo qualche giorno non risponde nessuno, chiedi a un manutentore di riassegnarla. Non aprire una pull request concorrente senza chiedere. Vedi il [capitolo 4](04-find-an-issue.md#qualcun-altro-ci-sta-già-lavorando).

<a id="how-many-issues-should-i-claim-at-once"></a>
### Quante issue dovrei prendere in carico contemporaneamente?

Una. Prendi in carico la successiva quando la tua prima pull request è aperta.

<a id="im-not-sure-i-can-finish-it-should-i-still-try"></a>
### Non sono sicuro di riuscire a finirla. Provo lo stesso?

Sì, ma scegli qualcosa di cui riesci a stimare la dimensione. Se in un'ora riesci a riprodurre il problema e a trovare il codice coinvolto, probabilmente è adatta a te. Se ti blocchi, va benissimo dirlo nella issue e liberarla. Vedi il [capitolo 4](04-find-an-issue.md#riesci-a-completarla).

<a id="rules-and-paperwork"></a>
## Regole e burocrazia

<a id="a-bot-asked-me-to-sign-a-cla-is-that-normal"></a>
### Un bot mi ha chiesto di firmare un CLA. È normale?

Sì. Un Contributor License Agreement dà al progetto il diritto di usare la tua modifica. Lo firmi una volta sola, online, e vale anche per i contributi successivi. Leggilo e, se contribuisci per conto di un'azienda, verifica se deve firmare anche lei. Vedi il [capitolo 6](06-rules-before-you-start.md#contributor-license-agreement-cla).

<a id="the-dco-check-failed-how-do-i-fix-it"></a>
### Il controllo DCO è fallito. Come lo risolvo?

Ogni commit deve avere una riga `Signed-off-by:` che corrisponda all'autore del commit. Aggiungila a tutti i commit del tuo branch e fai di nuovo il push:

```bash
git rebase --signoff upstream/main
git push --force-with-lease
```

D'ora in poi usa `git commit -s`. Vedi il [capitolo 6](06-rules-before-you-start.md#developer-certificate-of-origin-dco).

<a id="can-i-use-ai-tools"></a>
### Posso usare strumenti di IA?

Controlla la policy del progetto prima di iniziare. Alcuni vietano i contributi generati dall'IA, altri chiedono di dichiararlo, e molti non dicono nulla. Qualunque sia la regola, sei responsabile di ogni riga: capiscila, testala e sii in grado di spiegarla durante la review. Vedi il [capitolo 6](06-rules-before-you-start.md#contributi-assistiti-dallia).

<a id="a-bot-closed-my-pr-or-labeled-it-as-spam-what-now"></a>
### Un bot ha chiuso la mia PR o l'ha etichettata come spam. E ora?

Leggi il messaggio del bot. Molti progetti chiudono le pull request di chi contribuisce per la prima volta se non sono collegate a una issue o se ignorano il template. Correggi ciò che chiede, oppure rispondi con cortesia e chiedi a un manutentore di dare un'occhiata. Vedi il [capitolo 6](06-rules-before-you-start.md#automazioni-anti-spam-e-per-chi-contribuisce-per-la-prima-volta).

<a id="after-you-open-the-pull-request"></a>
## Dopo aver aperto la pull request

<a id="nobody-has-replied-how-long-should-i-wait"></a>
### Nessuno ha risposto. Quanto devo aspettare?

Una o due settimane sono normali. Poi lascia un breve commento cortese per chiedere se serve qualcosa da parte tua. Nel frattempo tieni il branch senza conflitti. Dopo un mese, chiedi se la modifica è ancora desiderata. Vedi il [capitolo 8](08-reviews.md#quando-non-succede-nulla).

<a id="ci-is-red-and-i-dont-understand-why"></a>
### La CI è rossa e non capisco perché.

Apri il job che è fallito e scorri fino al primo errore, non all'ultimo. Esegui lo stesso comando in locale. Se l'errore è in codice che non hai toccato, scrivilo nella pull request: potrebbe essere un test instabile (flaky) o un problema del branch principale. Vedi il [capitolo 8](08-reviews.md#quando-la-ci-fallisce).

<a id="the-maintainer-asked-for-changes-do-i-open-a-new-pr"></a>
### Il manutentore ha chiesto delle modifiche. Devo aprire una nuova PR?

No. Fai il push di altri commit sullo stesso branch e la pull request si aggiorna. Rispondi a ogni commento, così il revisore sa che è fatto. Vedi il [capitolo 8](08-reviews.md#quando-ricevi-richieste-di-modifica).

<a id="my-pr-has-merge-conflicts"></a>
### La mia PR ha dei merge conflict.

Aggiorna il tuo branch dal branch principale del progetto, risolvi le righe in conflitto e fai il push:

```bash
git fetch upstream
git rebase upstream/main
# risolvi i file, poi: git add <file> && git rebase --continue
git push --force-with-lease
```

Vedi il [capitolo 5](05-first-pull-request.md).

<a id="my-pr-was-closed-without-merging-did-i-do-something-wrong"></a>
### La mia PR è stata chiusa senza essere unita. Ho sbagliato qualcosa?

Non sempre. Magari qualcuno l'ha risolta prima di te, oppure il progetto preferisce un approccio diverso. Leggi il motivo, ringrazia e chiedi se una versione rivista potrebbe essere utile. Vedi il [capitolo 8](08-reviews.md#quando-la-tua-pull-request-viene-chiusa).

<a id="after-the-merge"></a>
## Dopo il merge

<a id="does-a-merged-pr-in-a-small-project-count"></a>
### Una PR unita in un piccolo progetto conta?

Sì. Una pull request unita è un lavoro vero, fatto in pubblico, a prescindere dalle dimensioni del progetto. Poche modifiche unite in un progetto a cui tieni valgono più di tante correzioni di una riga sparse tra molti repository. Vedi il [capitolo 9](../09-keep-going.md) (in inglese).

<a id="what-should-i-do-next"></a>
### Cosa devo fare dopo?

Resta nello stesso progetto. Sai già come si fa la build e come lavorano i manutentori nelle review. Scegli una issue un po' più grande, aiuta a fare il triage di quelle nuove o fai la review della pull request di qualcun altro. Vedi il [capitolo 9](../09-keep-going.md) (in inglese).
