# 5. আপনার প্রথম pull request, ধাপে ধাপে

Fork করা থেকে pull request খোলা পর্যন্ত পুরো কাজের ধারা এখানে দেওয়া হলো। `OWNER/REPO`-এর জায়গায় প্রজেক্টের নাম এবং `your-username`-এর জায়গায় আপনার GitHub username বসান।

## 1. Fork ও clone করুন

**Fork** হলো GitHub-এ repository-র আপনার নিজস্ব কপি। আপনি নিজের fork-এ push করেন, তারপর মূল প্রজেক্টকে (যাকে **upstream** বলা হয়) অনুরোধ করেন আপনার পরিবর্তনগুলো নিয়ে নিতে।

```bash
gh repo fork OWNER/REPO --clone
cd REPO
git remote -v
# origin    https://github.com/your-username/REPO.git  (আপনার fork)
# upstream  https://github.com/OWNER/REPO.git          (মূল repository)
```

GitHub CLI ছাড়া করতে চাইলে repository-র পেজে **Fork** বোতামে ক্লিক করুন, তারপর:

```bash
git clone https://github.com/your-username/REPO.git
cd REPO
git remote add upstream https://github.com/OWNER/REPO.git
```

> Repository অনেক বড়? `git clone --filter=blob:none URL` ফাইলের বিষয়বস্তু শুধু দরকারের সময় ডাউনলোড করে, তাই অনেক দ্রুত হয়।

## 2. একটি branch তৈরি করুন

আপনার fork-এর default branch-এ কখনও কাজ করবেন না। প্রতিটি পরিবর্তন শুরু করুন upstream-এর সর্বশেষ code থেকে:

```bash
git fetch upstream
git switch -c fix-empty-username upstream/main   # প্রজেক্টের default branch-এর নাম ব্যবহার করুন
```

Branch-এর নাম পরিবর্তন অনুযায়ী দিন, যেমন `fix-empty-username` বা `docs-install-windows`।

## 3. কিছু বদলানোর আগে build করুন এবং test চালান

প্রজেক্টের `CONTRIBUTING.md` বা `DEVELOPMENT.md` অনুসরণ করুন। সাধারণ command-গুলো [ভাষাভিত্তিক দ্রুত নির্দেশিকা](../../languages/README.md)-য় পাবেন। আগে একটুও না-বদলানো code-এ test চালান:

- Test পাস করলে আপনার হাতে একটি কার্যকর ভিত্তি আছে।
- কিছু test আগে থেকেই ব্যর্থ হলে সেগুলো লিখে রাখুন। ওই ব্যর্থতা আপনার নয়, আর প্রাসঙ্গিক হলে আপনার PR-এ সেটি উল্লেখ করা উচিত।

## 4. সমস্যাটি reproduce করুন

ঠিক করার আগে issue-র ধাপগুলো অনুসরণ করে নিজের কম্পিউটারে প্রমাণ করুন যে bug-টি আছে। কী ঘটছে এবং এর বদলে কী ঘটা উচিত, তা লিখে রাখুন। Reproduce করতে না পারলে অনুমানে সমাধান লেখার বদলে issue-তে সে কথা জানান (আপনার version ও পরিবেশসহ)।

## 5. একটি ব্যর্থ test লিখুন

যে code বদলাচ্ছেন তার test file খুঁজে বের করুন এবং bug-টি দেখায় এমন একটি test যোগ করুন। সেটি চালান এবং ব্যর্থ হতে দেখুন। এতে আপনি এবং reviewer দুজনেই নিশ্চিত হন যে আপনার test সত্যিই bug-টিকে ধরছে।

প্রতিটি পরিবর্তনে test লাগে না (যেমন documentation-এর সংশোধনে), কিন্তু bug fix-এ প্রায় সবসময়ই লাগে। অনেক প্রজেক্ট test ছাড়া fix merge করে না।

## 6. যতটা সম্ভব ছোট পরিবর্তনে ঠিক করুন

- শুধু issue-র যা দরকার, তা-ই বদলান। ফাঁকতালে refactor, নাম বদল বা সম্পর্কহীন code-এর formatting বদলাবেন না: এতে আপনার pull request review করা কঠিন হয়ে যায়।
- আশপাশের code-এর style অনুসরণ করুন, আপনি অন্যভাবে লিখলেও।
- ধাপ ৫-এর test আবার চালান। এবার সেটি পাস করার কথা।

## 7. পুরো check-গুলো নিজের কম্পিউটারে চালান

প্রজেক্টের CI যা চালায়, তা অন্তত আপনি যে অংশ ছুঁয়েছেন তার জন্য চালান:

- test suite (বা তার প্রাসঙ্গিক অংশ)
- formatter (যেমন `prettier`, `black`/`ruff format`, `cargo fmt`, `gofmt`)
- linter (যেমন `eslint`, `ruff`, `clippy`, `go vet`)
- প্রজেক্টে ব্যবহার হলে type checking (`tsc`, `mypy`)

কিছু প্রজেক্টে changelog entry বা "changeset" file-ও লাগে। Contributing guide-এ তা বলা থাকবে।

## 8. Commit করুন

```bash
git add path/to/changed/files
git commit
```

একটি পরিষ্কার message লিখুন। প্রজেক্টের রীতি অনুসরণ করুন (`git log --oneline -20` দেখুন)। একটি প্রচলিত কাঠামো:

```text
parser: handle empty username in login prompt

An empty username made the prompt loop forever because validation
rejected it without telling the user. Show the validation error and
ask again instead.

Fixes #1234
```

- প্রথম লাইন: ছোট সারসংক্ষেপ, প্রায়ই শুরুতে এলাকার নাম বা [Conventional Commits](https://www.conventionalcommits.org)-এর `fix:` বা `docs:`-এর মতো type থাকে।
- Body: কী ভুল ছিল এবং এই পরিবর্তন কেন সেটি ঠিক করে।
- `Fixes #1234` লিখলে PR merge হওয়ার সঙ্গে সঙ্গে issue-টি নিজে থেকে বন্ধ হয়ে যায়।
- প্রজেক্টে DCO sign-off লাগলে `git commit -s` ব্যবহার করুন ([অধ্যায় ৬](06-rules-before-you-start.md) দেখুন)।

## 9. Push করুন এবং pull request খুলুন

```bash
git push -u origin fix-empty-username
gh pr create --repo OWNER/REPO --fill   # অথবা git যে link ছাপে, সেটি browser-এ খুলুন
```

প্রজেক্টে pull request template থাকলে সেটি পূরণ করুন। ভালো বিবরণ কেমন হয়, তা [অধ্যায় ৭](07-communication.md)-এ আছে। সংক্ষেপে: কী ভুল ছিল, আপনি কী বদলেছেন, কীভাবে test করেছেন এবং কোন issue-টি ঠিক হলো।

## 10. আপনার branch আপডেট রাখুন

আপনার PR merge হওয়ার আগে upstream branch এগিয়ে গিয়ে conflict হলে আপনার branch আপডেট করুন:

```bash
git fetch upstream
git rebase upstream/main
# conflict ঠিক করুন, তারপর: git add <files> && git rebase --continue
git push --force-with-lease
```

যে branch-এর history আপনি নতুন করে লিখেছেন, সেটি আপডেট করার নিরাপদ উপায় `--force-with-lease`; আপনার local-এ নেই এমন commit সে মুছে ফেলতে চায় না। কিছু প্রজেক্ট rebase-এর বদলে `upstream/main`-কে আপনার branch-এ merge করা পছন্দ করে; তাদের guide অনুসরণ করুন।

## Git ছাড়া ছোট doc fix

একটি বানান ভুল বা ভাঙা link ঠিক করতে clone না করেই browser-এ কাজটি সেরে ফেলা যায়:

1. মূল repository-তে GitHub-এ ফাইলটি খুলে পেন্সিল আইকনে ক্লিক করুন। সেখানে push করার অনুমতি না থাকলে GitHub আপনার জন্য repository-টি fork করে দেয়।
2. পরিবর্তন করুন এবং Preview ট্যাবে দেখে নিন।
3. "Commit changes..." ক্লিক করুন, "Create a new branch" বেছে নিন এবং `fix-readme-typo`-র মতো একটি ছোট নাম দিন।
4. "Propose changes" ক্লিক করুন, তারপর "Create pull request" ক্লিক করে template পূরণ করুন।

এটি শুধু লেখার ছোট পরিবর্তনের জন্য। যেসব পরিবর্তনে build বা test লাগে, সেগুলো উপরের ধাপগুলো ধরেই করুন, যাতে push করার আগে check চালাতে পারেন।

## Checklist

- [ ] Branch তৈরি করেছি upstream-এর সর্বশেষ default branch থেকে।
- [ ] আমার পরিবর্তনের আগে test পাস করছিল (অথবা আগে থেকে থাকা ব্যর্থতাগুলো লিখে রেখেছি)।
- [ ] আমি bug-টি reproduce করেছি এবং fix-এর আগে ব্যর্থ হয় এমন একটি test লিখেছি।
- [ ] Diff-এ শুধু এই issue-র জন্য দরকারি পরিবর্তনগুলোই আছে।
- [ ] Test, formatter এবং linter নিজের কম্পিউটারে পাস করছে।
- [ ] Commit message প্রজেক্টের রীতি মেনে চলে এবং issue-টির উল্লেখ করে।
- [ ] PR template পূরণ করা হয়েছে।

পরবর্তী: [শুরু করার আগে যে নিয়মগুলো যাচাই করবেন](06-rules-before-you-start.md)
