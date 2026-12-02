<a id="newcomer-faq"></a>
# নতুনদের সাধারণ প্রশ্ন (FAQ)

প্রথম pull request খোলার আগে ও পরে মানুষ সবচেয়ে বেশি যে প্রশ্নগুলো করে, তার ছোট ছোট উত্তর। প্রতিটি উত্তরের সঙ্গে সেই অধ্যায়ের link দেওয়া আছে, যেখানে পুরো বিবরণ পাবেন।

<a id="before-you-start"></a>
## শুরু করার আগে

<a id="do-i-need-to-ask-before-working-on-an-issue"></a>
### কোনো issue-তে কাজ শুরু করার আগে কি জিজ্ঞেস করতে হবে?

এটা প্রজেক্টের ওপর নির্ভর করে। `CONTRIBUTING.md` দেখুন: কিছু প্রজেক্ট আগে মন্তব্য করতে বলে, কিছু প্রজেক্ট `/claim` বা `/assign` command দিয়ে issue assign করে, আবার কিছু প্রজেক্ট বলে "সরাসরি একটি PR খুলুন"। গাইডে কিছু লেখা না থাকলে এবং issue ছোট হলে সাধারণত সরাসরি pull request খুলে দেওয়াই ঠিক। বড় কিছুর ক্ষেত্রে আগে মন্তব্য করুন, যাতে কারও সময় নষ্ট না হয়। [অধ্যায় ৭](07-communication.md#একটি-issue-নিজের-নামে-নেওয়া) দেখুন।

<a id="how-do-i-claim-an-issue-without-sounding-like-everyone-else"></a>
### অন্য সবার মতো না শুনিয়ে কীভাবে একটি issue claim করব?

"Can I work on this?" লেখা এড়িয়ে যান। আপনি কী খুঁজে পেয়েছেন এবং কী বদলাতে চান, তা দুই-তিন বাক্যে লিখুন। তাহলে maintainer হ্যাঁ বলতে পারবেন, অথবা আপনি কোড লেখার আগেই আরও ভালো একটি উপায় দেখিয়ে দিতে পারবেন। [অধ্যায় ৭](07-communication.md#একটি-issue-নিজের-নামে-নেওয়া)-এ একটি উদাহরণ আছে।

<a id="someone-commented-ill-take-this-weeks-ago-and-never-opened-a-pr-can-i-take-it"></a>
### কেউ কয়েক সপ্তাহ আগে "I'll take this" লিখে গেছেন, কিন্তু কোনো PR খোলেননি। আমি কি issue-টি নিতে পারি?

আগে issue-তে জিজ্ঞেস করুন: "Are you still working on this? If not I'd like to pick it up." কয়েক দিনেও উত্তর না এলে কোনো maintainer-কে issue-টি আপনার নামে reassign করতে বলুন। জিজ্ঞেস না করে প্রতিদ্বন্দ্বী pull request খুলবেন না। [অধ্যায় ৪](04-find-an-issue.md#কেউ-কি-ইতিমধ্যে-এটিতে-কাজ-করছেন) দেখুন।

<a id="how-many-issues-should-i-claim-at-once"></a>
### একসঙ্গে কয়টি issue claim করা উচিত?

একটি। প্রথম pull request খোলার পর পরেরটি claim করুন।

<a id="im-not-sure-i-can-finish-it-should-i-still-try"></a>
### আমি শেষ করতে পারব কি না নিশ্চিত নই। তবুও কি চেষ্টা করব?

হ্যাঁ, তবে এমন কিছু বেছে নিন, যার আকার আপনি আন্দাজ করতে পারেন। এক ঘণ্টার মধ্যে সমস্যাটি reproduce করতে পারলে এবং সংশ্লিষ্ট কোড খুঁজে পেলে সেটি সম্ভবত আপনার জন্য ঠিক আছে। আটকে গেলে issue-তে তা জানিয়ে নিজেকে unassign করে নেওয়া যায়। [অধ্যায় ৪](04-find-an-issue.md#আপনি-কি-এটি-শেষ-করতে-পারবেন) দেখুন।

<a id="rules-and-paperwork"></a>
## নিয়ম ও আনুষ্ঠানিকতা

<a id="a-bot-asked-me-to-sign-a-cla-is-that-normal"></a>
### একটি bot আমাকে CLA স্বাক্ষর করতে বলেছে। এটা কি স্বাভাবিক?

হ্যাঁ। Contributor License Agreement প্রজেক্টকে আপনার পরিবর্তন ব্যবহারের অধিকার দেয়। অনলাইনে একবার স্বাক্ষর করলেই পরবর্তী contribution-এর ক্ষেত্রেও তা প্রযোজ্য হয়। চুক্তিটি পড়ে নিন। আপনি কোনো employer-এর পক্ষ থেকে contribute করলে তাঁদেরও স্বাক্ষর করতে হবে কি না, তা দেখে নিন। [অধ্যায় ৬](06-rules-before-you-start.md#contributor-license-agreement-cla) দেখুন।

<a id="the-dco-check-failed-how-do-i-fix-it"></a>
### DCO check ব্যর্থ হয়েছে। কীভাবে ঠিক করব?

প্রতিটি commit-এ আপনার commit author-এর সঙ্গে মেলে এমন একটি `Signed-off-by:` লাইন থাকতে হবে। আপনার branch-এর সব commit-এ এটি যোগ করে আবার push করুন:

```bash
git rebase --signoff upstream/main
git push --force-with-lease
```

এরপর থেকে `git commit -s` ব্যবহার করুন। [অধ্যায় ৬](06-rules-before-you-start.md#developer-certificate-of-origin-dco) দেখুন।

<a id="can-i-use-ai-tools"></a>
### আমি কি AI টুল ব্যবহার করতে পারি?

শুরু করার আগে প্রজেক্টের নীতি দেখে নিন। কিছু প্রজেক্ট AI-তৈরি contribution নিষিদ্ধ করে, কিছু প্রজেক্ট তা জানাতে বলে, আর অনেক প্রজেক্ট এ বিষয়ে কিছুই বলে না। নিয়ম যা-ই হোক, প্রতিটি লাইনের দায় আপনার: সেটি বুঝুন, test করুন এবং review-তে ব্যাখ্যা করতে পারার মতো প্রস্তুত থাকুন। [অধ্যায় ৬](06-rules-before-you-start.md#ai-এর-সাহায্যে-তৈরি-contribution) দেখুন।

<a id="a-bot-closed-my-pr-or-labeled-it-as-spam-what-now"></a>
### একটি bot আমার PR বন্ধ করে দিয়েছে বা spam হিসেবে label করেছে। এখন কী করব?

Bot-এর বার্তাটি পড়ুন। অনেক প্রজেক্ট প্রথমবারের contributor-দের এমন pull request বন্ধ করে দেয়, যেগুলো কোনো issue-র সঙ্গে যুক্ত নয় বা যেগুলোতে template বাদ দেওয়া হয়েছে। Bot যা চেয়েছে তা ঠিক করুন, অথবা ভদ্রভাবে উত্তর দিয়ে কোনো maintainer-কে একবার দেখতে বলুন। [অধ্যায় ৬](06-rules-before-you-start.md#anti-spam-এবং-প্রথমবারের-contributor-দের-জন্য-automation) দেখুন।

<a id="after-you-open-the-pull-request"></a>
## Pull request খোলার পরে

<a id="nobody-has-replied-how-long-should-i-wait"></a>
### কেউ উত্তর দেননি। কতদিন অপেক্ষা করব?

এক-দুই সপ্তাহ অপেক্ষা করা স্বাভাবিক। তারপর একটি ছোট ও ভদ্র মন্তব্যে জিজ্ঞেস করুন, আপনার কাছ থেকে কিছু লাগবে কি না। অপেক্ষার সময় branch-টি conflict-মুক্ত রাখুন। এক মাস পরে জিজ্ঞেস করুন, পরিবর্তনটি এখনও দরকার কি না। [অধ্যায় ৮](../08-reviews.md#when-nothing-happens) (English) দেখুন।

<a id="ci-is-red-and-i-dont-understand-why"></a>
### CI লাল হয়ে আছে, কেন বুঝতে পারছি না।

ব্যর্থ হওয়া job খুলুন এবং শেষ error নয়, প্রথম error-এ যান। একই command আপনার কম্পিউটারে চালিয়ে দেখুন। ব্যর্থতা যদি এমন কোডে হয়, যা আপনি ছোঁননি, তাহলে pull request-এ সেটি জানিয়ে দিন; এটি flaky test বা main branch-এর কোনো সমস্যা হতে পারে। [অধ্যায় ৮](../08-reviews.md#when-ci-fails) (English) দেখুন।

<a id="the-maintainer-asked-for-changes-do-i-open-a-new-pr"></a>
### Maintainer পরিবর্তন চেয়েছেন। আমি কি নতুন PR খুলব?

না। একই branch-এ আরও commit push করুন, pull request নিজে থেকেই আপডেট হয়ে যাবে। প্রতিটি মন্তব্যের উত্তর দিন, যাতে reviewer বোঝেন যে সেটি করা হয়ে গেছে। [অধ্যায় ৮](../08-reviews.md#when-you-get-change-requests) (English) দেখুন।

<a id="my-pr-has-merge-conflicts"></a>
### আমার PR-এ merge conflict হয়েছে।

প্রজেক্টের main branch থেকে আপনার branch আপডেট করুন, যে লাইনগুলোতে conflict হয়েছে সেগুলো ঠিক করুন এবং push করুন:

```bash
git fetch upstream
git rebase upstream/main
# ফাইলগুলো ঠিক করুন, তারপর: git add <file> && git rebase --continue
git push --force-with-lease
```

[অধ্যায় ৫](../05-first-pull-request.md) (English) দেখুন।

<a id="my-pr-was-closed-without-merging-did-i-do-something-wrong"></a>
### আমার PR merge না হয়েই বন্ধ হয়ে গেছে। আমি কি কিছু ভুল করেছি?

সবসময় নয়। হয়তো অন্য কেউ আগেই সমস্যাটি ঠিক করে ফেলেছেন, অথবা প্রজেক্ট অন্য পদ্ধতি চায়। কারণটি পড়ুন, ধন্যবাদ জানান এবং জিজ্ঞেস করুন, সংশোধিত একটি সংস্করণ কাজে লাগবে কি না। [অধ্যায় ৮](../08-reviews.md#when-your-pull-request-is-closed) (English) দেখুন।

<a id="after-the-merge"></a>
## Merge-এর পরে

<a id="does-a-merged-pr-in-a-small-project-count"></a>
### ছোট প্রজেক্টে merged PR-ও কি গণ্য হয়?

হ্যাঁ। প্রজেক্ট যত ছোটই হোক, merged pull request হলো প্রকাশ্যে করা সত্যিকারের কাজ। আপনার পছন্দের একটি প্রজেক্টে কয়েকটি merged পরিবর্তন, বিভিন্ন repository-তে ছড়িয়ে থাকা অনেকগুলো এক লাইনের fix-এর চেয়ে বেশি মূল্যবান। [অধ্যায় ৯](09-keep-going.md) দেখুন।

<a id="what-should-i-do-next"></a>
### এরপর আমি কী করব?

একই প্রজেক্টে থাকুন। সেটি কীভাবে build করতে হয় এবং সেখানকার maintainer-রা কীভাবে review করেন, তা আপনি এখন জানেন। একটু বড় issue বেছে নিন, নতুন issue triage করতে সাহায্য করুন, অথবা অন্য কারও pull request review করুন। [অধ্যায় ৯](09-keep-going.md) দেখুন।
