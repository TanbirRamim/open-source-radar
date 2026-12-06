# 2. अपने टूल सेट अप करें

आपको Git, एक GitHub अकाउंट, authenticate करने का कोई तरीका, एक editor और चुनी हुई programming language का toolchain चाहिए। इन्हें एक बार सेट अप करने में लगभग एक घंटा लगता है।

## Git

Git इंस्टॉल करें:

- **macOS:** `xcode-select --install` चलाएँ (इससे Command Line Tools के साथ Git इंस्टॉल होता है), या [Homebrew](https://brew.sh) के ज़रिए `brew install git` चलाएँ।
- **Windows:** [Git for Windows](https://git-scm.com/download/win) इंस्टॉल करें। इसमें Git Bash शामिल है, एक ऐसा terminal जिसमें इस गाइड के commands चलाए जा सकते हैं।
- **Linux:** अपने package manager का इस्तेमाल करें; उदाहरण के लिए `sudo apt install git` या `sudo dnf install git` चलाएँ।

Git को बताएँ कि आप कौन हैं। अपने GitHub अकाउंट से जुड़ा वही email इस्तेमाल करें (या नीचे दिया GitHub का निजी noreply पता), ताकि आपके commits आपकी profile से जुड़ें:

```bash
git config --global user.name "Your Name"
git config --global user.email "you@example.com"
git config --global init.defaultBranch main
git config --global pull.rebase true
```

### अपना email निजी रखें (वैकल्पिक)

GitHub हर अकाउंट को `12345678+username@users.noreply.github.com` जैसा noreply पता देता है। **Settings → Emails** में अपना पता देखें, **Keep my email addresses private** चालू करें और उसे `user.email` के रूप में इस्तेमाल करें। ऐसे commits भी आपकी profile में गिने जाते हैं।

> **आम गलती:** ऐसे email से commit करना जो आपके GitHub अकाउंट में जोड़ा नहीं गया है। आपके commits बिना avatar के दिखेंगे और आपकी profile में नहीं गिने जाएँगे। `git config user.email` चलाकर पता देखें और उसे **Settings → Emails** में मौजूद पते से मिलाएँ।

## GitHub अकाउंट और authentication

1. [github.com](https://github.com) पर अकाउंट बनाएँ। एक पेशेवर username चुनें; यह आपके हर योगदान पर दिखाई देगा।
2. **Settings → Password and authentication** में two-factor authentication चालू करें। कई organizations इसे ज़रूरी मानते हैं।
3. Git के लिए authentication का तरीका सेट अप करें। सबसे आसान विकल्प GitHub CLI है:

```bash
# macOS: brew install gh   Windows: winget install GitHub.cli   Linux: see cli.github.com
gh auth login          # choose GitHub.com, HTTPS, and log in with a browser
gh auth setup-git      # lets git push over HTTPS using that login
```

इसके बजाय, [add an SSH key](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/generating-a-new-ssh-key-and-adding-it-to-the-ssh-agent) करके `git@github.com:` URLs के ज़रिए clone कर सकते हैं।

## Editor

जिस editor में आप सहज हों, वही इस्तेमाल करें। [VS Code](https://code.visualstudio.com) एक आम विकल्प है: इसमें Git का अच्छा integration है और आधिकारिक language extensions formatting और errors जाँचने में मदद करते हैं। JetBrains IDEs, Neovim, Zed और Emacs भी ठीक हैं।

Review में मिलने वाली टिप्पणियों से बचने के लिए ये दो settings मददगार हैं:

- **Save करते समय format करें**, और प्रोजेक्ट का formatter इस्तेमाल करें (Prettier, Black, rustfmt, gofmt वगैरह)।
- **`.editorconfig` का पालन करें।** कई प्रोजेक्ट indentation और line endings सेट करने के लिए `.editorconfig` देते हैं।

## Git commands जिनका आप वास्तव में इस्तेमाल करेंगे

| Command | काम |
| --- | --- |
| `git clone URL` | repository डाउनलोड करता है |
| `git status` | दिखाता है कि क्या बदला है |
| `git switch -c fix-typo` | नई branch बनाकर उस पर जाता है |
| `git add path/to/file` | अगले commit के लिए बदलाव जोड़ता है |
| `git commit -m "message"` | staged बदलावों को दर्ज करता है |
| `git push -u origin fix-typo` | आपकी branch अपलोड करता है |
| `git fetch upstream` | मूल प्रोजेक्ट से नए बदलाव डाउनलोड करता है |
| `git rebase upstream/main` | आपके commits को उन बदलावों के ऊपर फिर से लागू करता है |
| `git log --oneline -10` | हाल के commits दिखाता है |
| `git diff` | unstaged बदलाव दिखाता है (`git diff --staged` से staged बदलाव देखें) |

अगर आपने पहले कभी Git इस्तेमाल नहीं किया है, तो पहले [Learn Git Branching](https://learngitbranching.js.org) पर 30 मिनट बिताएँ। यह interactive है और ठीक उन्हीं चीज़ों को सिखाता है जिनकी आपको ज़रूरत होगी।

## Programming language के toolchain

आपने जो प्रोजेक्ट चुना है, उसके लिए toolchain इंस्टॉल करें और वही version इस्तेमाल करें जिसकी प्रोजेक्ट को ज़रूरत है। `.nvmrc`, `.python-version`, `rust-toolchain.toml`, `go.mod` और `.tool-versions` जैसी files देखें। हर language के आम commands के लिए [language quickstarts](../../languages/README.md) देखें।

Version managers से यह काम आसान हो जाता है:

- **कई languages:** [mise](https://mise.jdx.dev) या [asdf](https://asdf-vm.com)
- **Node.js:** [fnm](https://github.com/Schniz/fnm) या nvm, और pnpm तथा Yarn के लिए `corepack enable`
- **Python:** [uv](https://docs.astral.sh/uv/) (`uv python install 3.12`)
- **Rust:** [rustup](https://rustup.rs)
- **Go:** आधिकारिक installer या अपना package manager इस्तेमाल करें; `go.mod` में नया toolchain माँगे जाने पर Go उसे खुद डाउनलोड कर लेता है।

## चेकलिस्ट

- [ ] `git --version` काम करता है और `git config user.email` में दिखने वाला email मेरे GitHub अकाउंट के किसी email से मेल खाता है।
- [ ] Two-factor authentication चालू है।
- [ ] `gh auth status` (या `ssh -T git@github.com`) दिखाता है कि मैं authenticate कर सकता/सकती हूँ।
- [ ] मेरे editor में save करते समय formatting चालू है।

अगला अध्याय: [एक प्रोजेक्ट चुनें](03-choose-a-project.md)
