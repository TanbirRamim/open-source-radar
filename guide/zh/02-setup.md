# 2. 配置你的开发工具

你需要 Git、一个 GitHub 账号、一种身份验证方式、一个编辑器，以及你所选项目所用语言的工具链。这些只需要配置一次，大约要花一小时。

## Git

安装 Git：

- **macOS：** `xcode-select --install`（通过 Command Line Tools 安装 Git），或者用 [Homebrew](https://brew.sh) 执行 `brew install git`。
- **Windows：** [Git for Windows](https://git-scm.com/download/win)。它自带 Git Bash，本指南中的命令都在这个终端里运行。
- **Linux：** 使用你的包管理器安装，例如 `sudo apt install git` 或 `sudo dnf install git`。

告诉 Git 你是谁。请使用与你的 GitHub 账号相同的邮箱（或者 GitHub 的私密 noreply 地址，见下文），这样你的提交才会关联到你的个人主页：

```bash
git config --global user.name "Your Name"
git config --global user.email "you@example.com"
git config --global init.defaultBranch main
git config --global pull.rebase true
```

### 隐藏你的邮箱（可选）

GitHub 会为每个账号分配一个形如 `12345678+username@users.noreply.github.com` 的 noreply 地址。你可以在 **Settings → Emails** 中找到自己的地址，开启 **Keep my email addresses private**，然后把该地址用作 `user.email`。这样提交仍然会计入你的个人主页。

> **常见错误：** 使用未添加到你 GitHub 账号的邮箱提交。这样提交记录不会显示你的头像，也不会计入你的个人主页。用 `git config user.email` 检查当前邮箱，并与 **Settings → Emails** 中的地址核对。

## 一个 GitHub 账号与身份验证

1. 在 [github.com](https://github.com) 注册一个账号。选一个专业的用户名，它会出现在你的每一次贡献中。
2. 在 **Settings → Password and authentication** 中开启双重身份验证。很多组织都要求开启。
3. 设置一种让 Git 通过身份验证的方式。最简单的是使用 GitHub CLI：

```bash
# macOS: brew install gh   Windows: winget install GitHub.cli   Linux: 参见 cli.github.com
gh auth login          # 选择 GitHub.com、HTTPS，并用浏览器登录
gh auth setup-git      # 让 git push 通过 HTTPS 时复用这次登录
```

或者，[添加一个 SSH 密钥](https://docs.github.com/zh/authentication/connecting-to-github-with-ssh/generating-a-new-ssh-key-and-adding-it-to-the-ssh-agent)，然后使用 `git@github.com:` 形式的 URL 克隆仓库。

## 编辑器

用你觉得顺手的编辑器就好。[VS Code](https://code.visualstudio.com) 是常见的选择：它的 Git 集成很好，官方语言扩展还能提供格式化和错误检查。JetBrains IDE、Neovim、Zed 和 Emacs 也都完全可以。

有两个设置能帮你少收到 review 意见：

- **保存时自动格式化**：使用项目自身的格式化工具（Prettier、Black、rustfmt、gofmt 等）。
- **遵循 `.editorconfig`**。许多项目都会附带这个文件，用来规定缩进和换行符。

## 你实际会用到的 Git 命令

| 命令 | 作用 |
| --- | --- |
| `git clone URL` | 下载一个仓库 |
| `git status` | 查看有哪些改动 |
| `git switch -c fix-typo` | 新建一个分支并切换过去 |
| `git add path/to/file` | 暂存改动，供下一次提交使用 |
| `git commit -m "message"` | 记录已暂存的改动 |
| `git push -u origin fix-typo` | 上传你的分支 |
| `git fetch upstream` | 下载原项目的最新改动 |
| `git rebase upstream/main` | 把你的提交重新应用到这些改动之上 |
| `git log --oneline -10` | 查看最近的提交 |
| `git diff` | 查看尚未暂存的改动（已暂存的用 `git diff --staged`） |

如果你从来没使用过 Git，先花 30 分钟过一遍 [Learn Git Branching](https://learngitbranching.js.org/?locale=zh_CN)。它是交互式的，涵盖的正是你需要的内容。

## 各语言的工具链

安装你所选项目需要的工具链，并使用项目要求的版本（留意 `.nvmrc`、`.python-version`、`rust-toolchain.toml`、`go.mod`、`.tool-versions` 这类文件）。[各语言快速入门](../../languages/README.md)（英文）列出了每种语言常用的命令。

版本管理器能让这件事省心不少：

- **多种语言：** [mise](https://mise.jdx.dev) 或 [asdf](https://asdf-vm.com)
- **Node.js：** [fnm](https://github.com/Schniz/fnm) 或 nvm。pnpm、Yarn 和 Corepack 的配置见 [JavaScript 快速入门](../../languages/javascript.md#setup)（英文）。
- **Python：** [uv](https://docs.astral.sh/uv/)（`uv python install 3.12`）
- **Rust：** [rustup](https://rustup.rs)
- **Go：** 官方安装程序，或使用你的包管理器；当 `go.mod` 要求更高版本时，Go 会自行下载较新的工具链

## 检查清单

- [ ] `git --version` 能正常运行，并且 `git config user.email` 与我的 GitHub 账号上的某个邮箱一致。
- [ ] 已开启双重身份验证。
- [ ] `gh auth status`（或 `ssh -T git@github.com`）显示身份验证正常。
- [ ] 我的编辑器会在保存时自动格式化。

下一步：[选择一个项目](../03-choose-a-project.md)（英文）
