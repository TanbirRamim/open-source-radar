# 7. תקשורת עם מתחזקים

מתחזקים הם בדרך כלל מתנדבים או מהנדסים עסוקים שסוקרים תרומות בנוסף לעבודה השוטפת שלהם. תקשורת ברורה, קצרה וממוקדת תביא לכם תשובות מהירות וידידותיות יותר.

## איך עושים claim ל-issue

חלק מהפרויקטים מבקשים שתגיבו לפני שמתחילים; אחרים אומרים "פשוט פתחו PR". בדקו את מדריך התרומה. כשאתם כן מגיבים, כתבו תגובה מועילה:

> I can reproduce this on 4.2.1: `tool --flag ""` loops forever instead of showing an error. The check in `src/prompt.ts` rejects empty input without printing the reason. I plan to print the validation message and re-prompt, with a test in `prompt.test.ts`. OK to go ahead?

זה עדיף בהרבה על "Can I work on this?" כי זה מראה שהבנתם את הבעיה, ונותן למתחזק הזדמנות לתקן את הגישה שלכם לפני שתשקיעו בה זמן.

אל תתפסו כמה issues במקביל, ואל תעשו claim ל-issue שלא תתחילו לעבוד עליו השבוע.

## איך לבקש עזרה

כשאתם נתקעים, שאלו ב-issue (או בצ'אט של הפרויקט, אם יש כזה), וכללו:

- מה אתם מנסים לעשות
- מה כבר ניסיתם
- מה קרה בפועל, כולל הודעת השגיאה או הפלט המדויק
- פרטי הסביבה שלכם כשזה רלוונטי (מערכת הפעלה, גרסת שפה, גרסת הפרויקט)

קשרו לשורת הקוד שאתם שואלים עליה. בזמן שאתם מחכים, המשיכו לחקור: אם מצאתם את התשובה, פרסמו אותה.

## כתיבת תיאור ל-pull request

סוקרים עוברים על הרבה pull requests. הפכו את שלכם לקל להבנה תוך 30 שניות.

**דוגמה טובה:**

> Fixes #1234.
>
> `login` re-prompted forever when the username was empty, because `validateUsername` returned an error that the prompt loop ignored. The loop now prints the validation message before asking again.
>
> Added a test in `prompt.test.ts` that fails without the change. `npm test` and `npm run lint` pass locally.

**למה זה עובד:** זה מקשר ל-issue, מסביר מה היה שבור ולמה, אומר מה שונה, ומפרט איך זה נבדק. בלי מלל מיותר.

הימנעו מ:

- סיכומים ארוכים שנוצרו אוטומטית, רשימות של כל קובץ שהשתנה, או כותרות בשביל שינוי של עשר שורות.
- שפה שיווקית ("This PR significantly improves...").
- טענות שלא בדקתם ("fixes all related issues").
- השארת טקסט לדוגמה מתבנית ה-PR.

אם יש משהו שחשוב שהסוקרים יידעו, כתבו אותו ישירות: "I wasn't sure whether empty usernames should be allowed for custom registries, so I kept the existing behaviour there."

## הטון הנכון

- היו מנומסים והניחו כוונה טובה, גם כשמישהו עונה בקצרה.
- הודו לסוקרים על הזמן שלהם, פעם אחת. אין צורך להודות על כל הערה בנפרד.
- אל תתייגו מתחזקים שוב ושוב עם @, ואל תתייגו אנשים שאינם מעורבים.
- נהלו את הדיון ב-issue או ב-pull request, לא בהודעות פרטיות, אלא אם הוזמנתם לכך.
- כתבו במילים שלכם. מתחזקים רוצים לדעת שאדם אמיתי מבין את השינוי.

## מעקב ותזכורת

אם אין תגובה במשך כשבוע, תזכורת מנומסת אחת היא לגיטימית לגמרי:

> Friendly ping: this is ready for review whenever someone has time. Happy to make changes.

אם לפרויקט יש ערוץ צ'אט לתורמים, אפשר לשאול שם פעם אחת. אחרי זה, הניחו לזה: יש פרויקטים שפשוט מתקדמים לאט.

## רשימת בדיקה

- [ ] תגובת ה-claim שלי (אם נדרשת) מראה שהבנתי את הבעיה.
- [ ] תיאור ה-PR מסביר מה היה שבור, מה השתנה, איך בדקתי, ומקשר ל-issue.
- [ ] הסרתי את טקסט התבנית המוכן מראש.
- [ ] הודעות המעקב שלי מרווחות ומנומסות.

הפרק הבא: [Reviews, feedback and rejection](../08-reviews.md) (באנגלית)
