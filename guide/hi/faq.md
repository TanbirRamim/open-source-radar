<a id="newcomer-faq"></a>
# नए योगदानकर्ताओं के लिए सामान्य सवाल (FAQ)

पहले pull request से पहले और बाद में लोग सबसे ज़्यादा जो सवाल पूछते हैं, उनके संक्षिप्त जवाब। हर जवाब के साथ उस अध्याय का link दिया गया है जहाँ पूरी जानकारी विस्तार से है।

<a id="before-you-start"></a>
## शुरू करने से पहले

<a id="do-i-need-to-ask-before-working-on-an-issue"></a>
### क्या किसी issue पर काम शुरू करने से पहले पूछना ज़रूरी है?

यह project पर निर्भर करता है। `CONTRIBUTING.md` देखें: कुछ projects पहले comment करने को कहते हैं, कुछ `/claim` या `/assign` command से issues assign करते हैं, और कुछ कहते हैं "सीधे PR खोल दें"। अगर guide में कुछ नहीं लिखा है और issue छोटा है, तो आम तौर पर सीधे pull request खोल देना ठीक रहता है। किसी बड़े काम के लिए पहले comment कर दें ताकि किसी का समय बर्बाद न हो। [अध्याय 7](07-communication.md#काम-शुरू-करने-से-पहले-issue-को-claim-करें) देखें।

<a id="how-do-i-claim-an-issue-without-sounding-like-everyone-else"></a>
### मैं बाकी सबकी तरह न लगते हुए कोई issue कैसे claim करूँ?

"Can I work on this?" लिखने के बजाय, दो-तीन वाक्यों में बताएँ कि आपको क्या मिला और आप क्या बदलने की योजना बना रहे हैं। इससे maintainer code लिखने से पहले ही हाँ कह सकता है, या आपको बेहतर तरीका सुझा सकता है। [अध्याय 7](07-communication.md#काम-शुरू-करने-से-पहले-issue-को-claim-करें) में एक उदाहरण दिया गया है।

<a id="someone-commented-ill-take-this-weeks-ago-and-never-opened-a-pr-can-i-take-it"></a>
### किसी ने हफ़्तों पहले "I'll take this" comment किया था लेकिन कभी PR नहीं खोला। क्या मैं इसे ले सकता/सकती हूँ?

पहले issue पर पूछें: "Are you still working on this? If not I'd like to pick it up." अगर कुछ दिनों तक कोई जवाब न मिले, तो किसी maintainer से इसे आपको reassign करने के लिए कहें। बिना पूछे कोई प्रतिस्पर्धी (competing) pull request न खोलें। [अध्याय 4](04-find-an-issue.md#क्या-कोई-और-पहले-से-इस-पर-काम-कर-रहा-है) देखें।

<a id="how-many-issues-should-i-claim-at-once"></a>
### मुझे एक साथ कितने issues claim करने चाहिए?

एक। पहला pull request खुलने के बाद ही अगला issue claim करें।

<a id="im-not-sure-i-can-finish-it-should-i-still-try"></a>
### मुझे पक्का नहीं है कि मैं इसे पूरा कर पाऊँगा/पाऊँगी। क्या मुझे फिर भी कोशिश करनी चाहिए?

हाँ, लेकिन ऐसा काम चुनें जिसके आकार का आप अंदाज़ा लगा सकें। अगर आप एक घंटे के भीतर समस्या को reproduce कर पाते हैं और उससे जुड़ा code ढूँढ लेते हैं, तो संभवतः यह एक अच्छा विकल्प है। अगर आप कहीं अटक जाएँ, तो issue पर बता देना और खुद को unassign कर लेना बिलकुल ठीक है। [अध्याय 4](04-find-an-issue.md#क्या-आप-इसे-पूरा-कर-सकते-हैं) देखें।

<a id="rules-and-paperwork"></a>
## नियम और कागज़ी कार्रवाई

<a id="a-bot-asked-me-to-sign-a-cla-is-that-normal"></a>
### एक bot ने मुझसे CLA sign करने को कहा। क्या यह सामान्य है?

हाँ। Contributor License Agreement (CLA) project को आपके बदलाव का उपयोग करने का अधिकार देता है। आप इसे online एक बार sign करते हैं और यह बाद के योगदानों को भी cover करता है। इसे पढ़ें, और अगर आप किसी employer की ओर से योगदान कर रहे हैं, तो जाँच लें कि क्या उन्हें भी sign करने की ज़रूरत है। [अध्याय 6](06-rules-before-you-start.md#contributor-license-agreements-cla) देखें।

<a id="the-dco-check-failed-how-do-i-fix-it"></a>
### DCO check fail हो गया। इसे कैसे ठीक करूँ?

हर commit में एक `Signed-off-by:` line होनी चाहिए जो आपके commit author से मेल खाती हो। इसे अपनी branch के सभी commits में जोड़ें और दोबारा push करें:

```bash
git rebase --signoff upstream/main
git push --force-with-lease
```

इसके बाद से `git commit -s` का उपयोग करें। [अध्याय 6](06-rules-before-you-start.md#developer-certificate-of-origin-dco) देखें।

<a id="can-i-use-ai-tools"></a>
### क्या मैं AI tools का उपयोग कर सकता/सकती हूँ?

शुरू करने से पहले project की policy जाँच लें। कुछ projects AI-generated योगदानों पर रोक लगाते हैं, कुछ इसका खुलासा करने को कहते हैं, और कई कुछ नहीं कहते। नियम चाहे जो भी हो, हर line के लिए आप ही ज़िम्मेदार हैं: उसे समझें, test करें, और review के दौरान उसे समझाने में सक्षम हों। [अध्याय 6](06-rules-before-you-start.md#ai-assisted-contributions) देखें।

<a id="a-bot-closed-my-pr-or-labeled-it-as-spam-what-now"></a>
### एक bot ने मेरा PR बंद कर दिया या उसे spam के रूप में label कर दिया। अब क्या करूँ?

Bot का संदेश पढ़ें। कई projects पहली बार योगदान करने वालों के ऐसे pull requests बंद कर देते हैं जो किसी issue से जुड़े न हों या template को छोड़ देते हों। जो वह माँग रहा है उसे ठीक करें, या विनम्रता से जवाब देकर किसी maintainer से देखने का अनुरोध करें। [अध्याय 6](06-rules-before-you-start.md#anti-spam-और-first-time-contributor-automation) देखें।

<a id="after-you-open-the-pull-request"></a>
## Pull request खोलने के बाद

<a id="nobody-has-replied-how-long-should-i-wait"></a>
### किसी ने जवाब नहीं दिया है। मुझे कितने समय तक इंतज़ार करना चाहिए?

एक या दो हफ़्ते सामान्य बात है। इसके बाद एक छोटा और विनम्र comment लिखकर पूछें कि क्या आपकी ओर से किसी चीज़ की ज़रूरत है। इंतज़ार करते समय अपनी branch को merge conflicts से मुक्त रखें। एक महीने बाद पूछें कि क्या यह बदलाव अब भी चाहिए। [अध्याय 8](08-reviews.md#जब-कुछ-भी-न-हो-रहा-हो) देखें।

<a id="ci-is-red-and-i-dont-understand-why"></a>
### CI red है और मुझे समझ नहीं आ रहा क्यों।

Fail हो रहे job को खोलें और आखिरी error के बजाय पहली error तक scroll करें। वही command अपने कंप्यूटर पर चलाएँ। अगर failure उस code में है जिसे आपने नहीं छुआ, तो pull request में यह बता दें; यह कोई flaky test या main branch की समस्या हो सकती है। [अध्याय 8](08-reviews.md#जब-ci-fail-हो-जाए) देखें।

<a id="the-maintainer-asked-for-changes-do-i-open-a-new-pr"></a>
### Maintainer ने बदलाव करने को कहा है। क्या मुझे नया PR खोलना होगा?

नहीं। उसी branch पर और commits push करें और pull request अपने-आप update हो जाएगा। हर comment का जवाब दें ताकि reviewer को पता चल जाए कि वह पूरा हो गया है। [अध्याय 8](08-reviews.md#जब-आपको-change-requests-मिलें) देखें।

<a id="my-pr-has-merge-conflicts"></a>
### मेरे PR में merge conflicts हैं।

Project की main branch से अपनी branch को update करें, conflicting lines को ठीक करें और push करें:

```bash
git fetch upstream
git rebase upstream/main
# fix the files, then: git add <file> && git rebase --continue
git push --force-with-lease
```

[अध्याय 5](05-first-pull-request.md) देखें।

<a id="my-pr-was-closed-without-merging-did-i-do-something-wrong"></a>
### मेरा PR बिना merge किए बंद कर दिया गया। क्या मैंने कुछ गलत किया?

हमेशा नहीं। हो सकता है किसी और ने इसे पहले ठीक कर दिया हो, या project कोई दूसरा तरीका चाहता हो। कारण पढ़ें, धन्यवाद कहें, और पूछें कि क्या संशोधित (revised) version मददगार होगा। [अध्याय 8](08-reviews.md#जब-आपकी-pull-request-बंद-कर-दी-जाए) देखें।

<a id="after-the-merge"></a>
## Merge होने के बाद

<a id="does-a-merged-pr-in-a-small-project-count"></a>
### क्या किसी छोटे project में merge हुआ PR मायने रखता है?

हाँ। Merge हुआ pull request सार्वजनिक रूप से किया गया वास्तविक काम है, चाहे project का आकार कुछ भी हो। किसी एक पसंदीदा project में कुछ merged बदलाव, अलग-अलग repositories में बिखरे कई एक-लाइन के fixes से ज़्यादा मूल्यवान होते हैं। [अध्याय 9](09-keep-going.md) देखें।

<a id="what-should-i-do-next"></a>
### मुझे आगे क्या करना चाहिए?

उसी project में बने रहें। आप पहले से जानते हैं कि इसे build कैसे करना है और इसके maintainers review कैसे करते हैं। कोई थोड़ा बड़ा issue चुनें, नए issues को triage करने में मदद करें, या किसी और के pull request को review करें। [अध्याय 9](09-keep-going.md) देखें।
