# 2. Налаштуйте свої інструменти

Вам знадобляться Git, обліковий запис GitHub, спосіб автентифікації, редактор та toolchain для мови обраного вами проєкту. Налаштування всього цього один раз забирає близько години.

## Git

Встановіть Git:

- **macOS:** `xcode-select --install` (встановлює Git разом із Command Line Tools) або `brew install git` через [Homebrew](https://brew.sh).
- **Windows:** [Git for Windows](https://git-scm.com/download/win). Він містить Git Bash — термінал, у якому працюють команди з цього посібника.
- **Linux:** ваш менеджер пакетів, наприклад `sudo apt install git` або `sudo dnf install git`.

Представтеся Git. Використовуйте ту саму електронну адресу, що й у вашому обліковому записі GitHub (або приватну noreply-адресу GitHub, див. нижче), щоб ваші commit-и прив'язувалися до профілю:

```bash
git config --global user.name "Your Name"
git config --global user.email "you@example.com"
git config --global init.defaultBranch main
git config --global pull.rebase true
```

### Приховайте свою електронну пошту (необов'язково)

GitHub надає кожному обліковому запису noreply-адресу на кшталт `12345678+username@users.noreply.github.com`. Знайдіть свою в розділі **Settings → Emails**, увімкніть **Keep my email addresses private** та вкажіть цю адресу як `user.email`. Ваші commit-и все одно зараховуватимуться у профілі.

> **Поширена помилка:** створювати commit-и з електронною адресою, не доданою до вашого облікового запису GitHub. Такі commit-и відображаються без вашого аватара й не зараховуються у профілі. Перевірте це командою `git config user.email` та порівняйте з **Settings → Emails**.

## Обліковий запис GitHub та автентифікація

1. Створіть обліковий запис на [github.com](https://github.com). Оберіть професійне ім'я користувача — воно відображатиметься в кожному вашому внеску.
2. Увімкніть двофакторну автентифікацію в розділі **Settings → Password and authentication**. Багато організацій її вимагають.
3. Налаштуйте спосіб автентифікації для Git. Найпростіший варіант — GitHub CLI:

```bash
# macOS: brew install gh   Windows: winget install GitHub.cli   Linux: див. cli.github.com
gh auth login          # оберіть GitHub.com, HTTPS і увійдіть через браузер
gh auth setup-git      # дозволяє git push через HTTPS із цим входом
```

Як альтернативу можна [додати SSH-ключ](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/generating-a-new-ssh-key-and-adding-it-to-the-ssh-agent) і клонувати репозиторії за URL-адресами `git@github.com:`.

## Редактор коду

Користуйтеся тим, що вам зручно. [VS Code](https://code.visualstudio.com) — поширений вибір: у ньому добра інтеграція з Git, а офіційні розширення для мов програмування забезпечують форматування та перевірку помилок. IDE від JetBrains, Neovim, Zed та Emacs також чудово підійдуть.

Два налаштування вбережуть вас від зайвих зауважень на review:

- **Format on save** (форматування при збереженні) за допомогою formatter-а проєкту (Prettier, Black, rustfmt, gofmt тощо).
- **Дотримуйтеся `.editorconfig`**. Багато проєктів додають цей файл, щоб задати відступи та символи закінчення рядків.

## Команди Git, якими ви справді користуватиметеся

| Команда | Що робить |
| --- | --- |
| `git clone URL` | Завантажує репозиторій |
| `git status` | Показує, що змінилося |
| `git switch -c fix-typo` | Створює нову гілку (branch) і перемикається на неї |
| `git add path/to/file` | Додає зміну до індексу (stage) для наступного commit-у |
| `git commit -m "message"` | Фіксує підготовлені зміни |
| `git push -u origin fix-typo` | Надсилає вашу гілку |
| `git fetch upstream` | Завантажує останні зміни з оригінального проєкту |
| `git rebase upstream/main` | Переносить ваші commit-и поверх цих змін |
| `git log --oneline -10` | Показує останні commit-и |
| `git diff` | Показує непідготовлені зміни (`git diff --staged` — підготовлені) |

Якщо ви ніколи раніше не користувалися Git, спершу приділіть 30 хвилин тренажеру [Learn Git Branching](https://learngitbranching.js.org). Він інтерактивний і охоплює саме те, що вам знадобиться.

## Інструменти для мов програмування

Встановіть toolchain для обраного проєкту саме тієї версії, якої він потребує (шукайте файли на кшталт `.nvmrc`, `.python-version`, `rust-toolchain.toml`, `go.mod`, `.tool-versions`). У [швидких стартах для мов](../../languages/README.md) (англійською) наведено типові команди для кожної мови.

Менеджери версій роблять це безболісно:

- **Кілька мов:** [mise](https://mise.jdx.dev) або [asdf](https://asdf-vm.com)
- **Node.js:** [fnm](https://github.com/Schniz/fnm) або nvm. Про налаштування pnpm, Yarn та Corepack див. у [швидкому старті для JavaScript](../../languages/javascript.md#setup) (англійською).
- **Python:** [uv](https://docs.astral.sh/uv/) (`uv python install 3.12`)
- **Rust:** [rustup](https://rustup.rs)
- **Go:** офіційний інсталятор або ваш менеджер пакетів; Go сам завантажує новіші версії toolchain, коли цього вимагає `go.mod`

## Чекліст

- [ ] `git --version` працює, а `git config user.email` збігається з електронною адресою в моєму обліковому записі GitHub.
- [ ] Двофакторна автентифікація увімкнена.
- [ ] `gh auth status` (або `ssh -T git@github.com`) показує, що я можу автентифікуватися.
- [ ] Мій редактор форматує код при збереженні.

Назад: [Навіщо долучатися і що вважається внеском](01-why-contribute.md) · Далі: [Оберіть проєкт](../03-choose-a-project.md) (англійською)
