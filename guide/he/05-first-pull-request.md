# 5. ה-pull request הראשון שלכם, צעד אחר צעד

זהו התהליך המלא, מה-fork ועד לפתיחת pull request. החליפו את `OWNER/REPO` בשם הפרויקט ואת `your-username` בשם המשתמש שלכם ב-GitHub.

## 1. Fork ו-clone

**Fork** הוא העותק שלכם של המאגר ב-GitHub. אתם דוחפים (push) שינויים ל-fork שלכם, ואז מבקשים מהפרויקט המקורי (שנקרא **upstream**) למשוך את השינויים שלכם.

```bash
gh repo fork OWNER/REPO --clone
cd REPO
git remote -v
# origin    https://github.com/your-username/REPO.git  (your fork)
# upstream  https://github.com/OWNER/REPO.git          (the original)
```

בלי GitHub CLI: לחצו על **Fork** בעמוד המאגר, ואז הריצו:

```bash
git clone https://github.com/your-username/REPO.git
cd REPO
git remote add upstream https://github.com/OWNER/REPO.git
```

> מאגר גדול? `git clone --filter=blob:none URL` מוריד את תוכן הקבצים רק כשצריך, כך שזה מהיר הרבה יותר.

## 2. צרו branch

לעולם אל תעבדו ישירות על ה-branch ברירת המחדל של ה-fork שלכם. התחילו כל שינוי מהקוד העדכני ביותר של upstream:

```bash
git fetch upstream
git switch -c fix-empty-username upstream/main   # use the project's default branch name
```

תנו ל-branches שמות שמתארים את השינוי, כמו `fix-empty-username` או `docs-install-windows`.

## 3. בנו והריצו את הבדיקות לפני שמשנים משהו

פעלו לפי `CONTRIBUTING.md` או `DEVELOPMENT.md` של הפרויקט. [המדריכים המהירים לשפות](../../languages/README.md) (באנגלית) מציגים את הפקודות הנפוצות. הריצו קודם את הבדיקות על הקוד המקורי:

- אם הן עוברות, יש לכם נקודת פתיחה תקינה.
- אם חלק מהן כבר נכשלות, רשמו אילו. הכשלים האלה אינם שלכם, וכדאי להזכיר אותם ב-PR אם הם רלוונטיים.

## 4. שחזרו את הבעיה

לפני התיקון, הוכיחו שהבאג קיים על המחשב שלכם בעזרת השלבים מה-issue. רשמו מה קורה בפועל ומה אמור לקרות במקום. אם אינכם מצליחים לשחזר אותו, ציינו זאת ב-issue (עם הגרסה והסביבה שלכם) במקום לנחש תיקון.

## 5. כתבו בדיקה שנכשלת

מצאו את קובץ הבדיקות עבור הקוד שאתם משנים והוסיפו בדיקה שמציגה את הבאג. הריצו אותה וודאו שהיא נכשלת. כך גם אתם וגם ה-reviewer יודעים שהבדיקה באמת מכסה את הבאג.

לא כל שינוי דורש בדיקה (תיקוני תיעוד, למשל), אבל תיקוני באגים כמעט תמיד כן. פרויקטים רבים לא יעשו merge לתיקון בלי בדיקה כזו.

## 6. בצעו את השינוי הקטן ביותר שמתקן את הבעיה

- שנו רק את מה שה-issue דורש. אל תעשו refactoring צדדי, שינויי שמות או עיצוב מחדש של קוד לא קשור: זה מקשה על ה-review של ה-pull request שלכם.
- שמרו על סגנון הקוד שסביבכם, גם אם הייתם כותבים את זה אחרת.
- הריצו שוב את הבדיקה משלב 5. עכשיו היא אמורה לעבור.

## 7. הריצו את כל הבדיקות מקומית

הריצו את מה שה-CI של הפרויקט מריץ, לפחות עבור האזור שנגעתם בו:

- חבילת הבדיקות (או החלק הרלוונטי ממנה)
- ה-formatter (לדוגמה `prettier`, `black`/`ruff format`, `cargo fmt`, `gofmt`)
- ה-linter (לדוגמה `eslint`, `ruff`, `clippy`, `go vet`)
- בדיקת טיפוסים אם הפרויקט משתמש בה (`tsc`, `mypy`)

חלק מהפרויקטים מבקשים גם רשומת changelog או קובץ "changeset". מדריך התרומה יציין זאת.

## 8. בצעו commit

```bash
git add path/to/changed/files
git commit
```

כתבו הודעה ברורה. פעלו לפי המוסכמות של הפרויקט (הציצו ב-`git log --oneline -20`). מבנה נפוץ:

```text
parser: handle empty username in login prompt

An empty username made the prompt loop forever because validation
rejected it without telling the user. Show the validation error and
ask again instead.

Fixes #1234
```

- שורה ראשונה: סיכום קצר, לעיתים קרובות עם תחילית של האזור או סוג לפי [Conventional Commits](https://www.conventionalcommits.org) כמו `fix:` או `docs:`.
- גוף ההודעה: מה היה לא תקין ולמה השינוי הזה מתקן את זה.
- `Fixes #1234` סוגר את ה-issue אוטומטית כשה-PR עובר merge.
- אם הפרויקט דורש חתימת DCO, השתמשו ב-`git commit -s` ([פרק 6](../06-rules-before-you-start.md), באנגלית).

## 9. דחפו ופתחו את ה-pull request

```bash
git push -u origin fix-empty-username
gh pr create --repo OWNER/REPO --fill   # or open the link git prints, in your browser
```

מלאו את תבנית ה-pull request של הפרויקט אם יש כזו. [פרק 7](../07-communication.md) (באנגלית) מסביר איך נראה תיאור טוב. בקצרה: מה היה לא תקין, מה שיניתם, איך בדקתם את זה ואיזה issue זה מתקן.

## 10. שמרו על ה-branch שלכם מעודכן

אם ה-branch של upstream התקדם לפני שה-PR שלכם עבר merge ונוצרו קונפליקטים, עדכנו את ה-branch שלכם:

```bash
git fetch upstream
git rebase upstream/main
# fix any conflicts, then: git add <files> && git rebase --continue
git push --force-with-lease
```

`--force-with-lease` הוא הדרך הבטוחה לעדכן branch ששכתבתם את ההיסטוריה שלו; הוא מסרב לדרוס commits שאין לכם מקומית. חלק מהפרויקטים מעדיפים merge של `upstream/main` לתוך ה-branch שלכם במקום rebase; פעלו לפי המדריך שלהם.

## תיקוני תיעוד קטנים בלי Git

בשביל שגיאת כתיב או קישור שבור אפשר לדלג לגמרי על ה-clone ולעשות הכול בדפדפן:

1. פתחו את הקובץ ב-GitHub במאגר המקורי ולחצו על אייקון העיפרון. אם אין לכם הרשאת דחיפה לשם, GitHub ייצור עבורכם fork.
2. בצעו את השינוי ובדקו בלשונית Preview.
3. לחצו על "Commit changes...", בחרו ב-"Create a new branch", ותנו שם קצר כמו `fix-readme-typo`.
4. לחצו על "Propose changes", ואז על "Create pull request" ומלאו את התבנית.

זה מתאים רק לשינויי טקסט קטנים. כל דבר שדורש build או בדיקות צריך לעבור דרך השלבים שלמעלה, כדי שתוכלו להריץ את הבדיקות לפני הדחיפה.

## רשימת בדיקה

- [ ] יצרתי branch מה-branch ברירת המחדל העדכני ביותר של upstream.
- [ ] הבדיקות עברו לפני השינוי שלי (או שציינתי כשלים קיימים).
- [ ] שחזרתי את הבאג וכתבתי בדיקה שנכשלה לפני התיקון.
- [ ] ה-diff כולל רק שינויים שנחוצים עבור ה-issue הזה.
- [ ] הבדיקות, ה-formatter וה-linter עוברים מקומית.
- [ ] הודעת ה-commit עוקבת אחר מוסכמות הפרויקט ומקשרת ל-issue.
- [ ] מילאתי את תבנית ה-PR.

הפרק הבא: [כללים לבדוק לפני שמתחילים](../06-rules-before-you-start.md) (באנגלית)
