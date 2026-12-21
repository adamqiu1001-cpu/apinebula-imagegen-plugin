# APINebula ImageGen

在 **Codex** 和 **Claude Code** 里用中文生成图片、编辑参考图，或在同一聊天中继续修改上一张图。支持 macOS 和 Windows，使用自己的 APINebula 账户和额度。

**第一次使用？** [按步骤安装和出第一张图](开始使用.md) · [安装与排错](plugin/skills/apinebula-imagegen/references/setup.md) · [验证记录](验证记录.md)

## 支持的模型

| 模型 | APINebula 分组 | 方式 |
| --- | --- | --- |
| `gpt-image`（如 `gpt-image-2.6`） | gpt-image-2-1k | 异步任务，提交后按编号查询和下载 |
| `image2-4k`（如 `gpt-image-2.6-flare`） | image2-4k | 同步生成或编辑，固定请求 3840×2160 横图，核验实际像素 |
| `gemini-*-flash-image`、`gemini-*-pro-image` 等 | nanobanana | 同步，一次返回图片；可设比例和 1K/2K/4K |

模型版本不写死：每次提交前按你的 Key 查可用模型，自动用同系列最新版。4K 别名优先选择 Flare 系列。

`gpt-image` 和 `image2-4k` 别名遇到临时网络故障时会重查一次模型列表。列表仍不可用时，会在上传参考图和创建任务前停止。普通 GPT 使用 `submit --wait 40` 可在同一进程内查询并下载，后续只需用 `status` 查询原任务。生成请求不会自动重发。

连续修改（"再亮一点""改成白天"）自动沿用本聊天上一张成功出图，不用重复附图。

## 安装

每个客户端只选一种方式。已有插件的用户更新插件即可。新装前请先准备好 Codex 或 Claude Code。

| 适合你的是 | 选择 | 本机要求 |
| --- | --- | --- |
| 想双击安装，或安装时不能联网 | [免装 Python 版](#免装-python-版) | macOS Apple 芯片 / Intel、Windows x64。成品自带解释器和依赖 |
| 想用客户端管理更新 | [插件市场](#插件市场) | Python 3.10+，首次准备依赖需联网 |
| 希望自行指定技能目录 | [源码安装](#源码安装) | Python 3.10+，首次准备依赖需联网 |

### 免装 Python 版

从 2.3.0 起支持构建独立安装包。请在 [GitHub Releases](https://github.com/adamqiu1001-cpu/apinebula-imagegen-plugin/releases) 的 **Assets** 中查找下列附件，具体可用版本以发布页为准。没有对应附件时可选插件、源码或[自行构建](docs/build.md)。

| 平台 | 成品文件 | 解压后双击 |
| --- | --- | --- |
| Mac（两种芯片共用） | `APINebula-macOS-2.3.0.zip` | `Install.command` |
| Windows x64 | `APINebula-Windows-x64-2.3.0.zip` | `Install.cmd` |

1. 核对随包提供的 `.sha256`，完整解压。GitHub 的 **Source code** 不含运行环境。
2. 双击 **Install**，选择 Codex、Claude Code 或两者。已有同名普通技能时会提示备份，确认后再升级。
3. 双击 **Configure-Key**，选分组并在终端粘贴 Key。已有配置会沿用，可跳过这一步。新开对话即可[开始用](#用法)。

双击 **Check-Environment** 可以离线检查解压包，无需提供密钥。免装版按普通技能安装，升级需下载新包。测试包尚未签名或公证，安全提示和升级说明见[安装与配置](plugin/skills/apinebula-imagegen/references/setup.md)。

### 插件市场

首次添加市场可用 `--sparse` 跳过测试和打包工具。两种客户端均从 `plugin/` 安装，不下载内置 Python。

#### Claude Code

```text
claude plugin marketplace add adamqiu1001-cpu/apinebula-imagegen-plugin --sparse .claude-plugin plugin
claude plugin install apinebula-imagegen@apinebula
```

终端、桌面版 Code 标签页和 VS Code 共用这份安装。

#### Codex / ChatGPT 桌面版

```text
codex plugin marketplace add adamqiu1001-cpu/apinebula-imagegen-plugin --sparse .agents/plugins --sparse plugin
```

然后在 ChatGPT 桌面版的插件目录（或 Codex CLI 的 `/plugins`）安装 **APINebula ImageGen**，新开对话。

### 源码安装

[下载 main 分支源码 ZIP](https://github.com/adamqiu1001-cpu/apinebula-imagegen-plugin/archive/refs/heads/main.zip) 并解压，在含 `install.py` 的目录运行 `python3 install.py --host both`（Windows：`py -3 install.py --host both`），把技能复制到 `~/.agents/skills/` 和 `~/.claude/skills/`。只要一边就用 `--host codex` 或 `--host claude`。不要和插件版同时装。

安装器只复制 8 个运行文件。已有同名普通技能时，请先将旧目录移到技能目录之外备份，再安装到空位置。直接覆盖可能留下旧文件。插件版更新见[安装与配置](plugin/skills/apinebula-imagegen/references/setup.md)。

## 配置 Key

免装版用 **Configure-Key**。插件和源码版让 Codex / Claude 给出带实际路径的命令，在**自己的终端**里运行。粘贴时不显示字符。下面以 macOS 为例，Windows 将 `python3` 换成 `py -3`。

```text
python3 "<技能目录>/scripts/run.py" configure-key --group nanobanana
python3 "<技能目录>/scripts/run.py" configure-key --group gpt-image
python3 "<技能目录>/scripts/run.py" configure-key --group image2-4k
```

只配置要用的分组即可。普通 GPT 保留原 Key 文件和 `gpt-image` 命令名，也接受 `gpt-image-2-1k`。配置多组时按普通 GPT、nanobanana、image2-4k 的顺序选择，可用 `APINEBULA_DEFAULT_MODEL` 指定默认值。不确定 Key 属于哪个分组：`python3 "<技能目录>/scripts/run.py" models --group nanobanana`。Key 存在 `~/.config/codex-imagegen/`，不在仓库里，不要分享这个目录。

插件和源码版首次准备环境约需一分钟。免装版直接使用随包提供的运行环境。

## 用法

- `用 nanobanana 画一张赛博朋克城市夜景，16:9，2K。`
- `用 gpt image 画一张雨后的森林，安静的水彩风格。`（自动用最新版本；要指定版本就直接说，如 gpt-image-2.6）
- `用 GPT 4K 画一张横屏风景壁纸。`（image2-4k 分组，直接调用时用 `--model image2-4k`）
- `把上一张改成白天。`（沿用上一张的模型和图片）
- `以我附上的图片为参考，换成夜景。`

本地参考图由 nanobanana 内联发送，image2-4k 直接发送原文件。普通 gpt-image 的异步接口只收链接，会临时上传到 tmpfiles.org（一小时后由服务方删除，有效期内持有直链者可访问），通过技能使用时会先确认授权。手动执行普通 GPT 的 `--image` 会直接上传，私有存储请先配置 S3 并加 `--upload-provider s3`。

Banana 图生图默认优化本地参考图（包括用上一张续改）：符合条件的静态、不透明 PNG 仅在转为高质量 JPEG 后更小时才以 JPEG 发送，尺寸和原文件不变。带透明通道、动画或自定义色彩配置的 PNG 不转码，在线参考图和生成结果也不转码。JPEG 有轻微失真；需要原样发送时，直接说「保留原始 PNG」，或加 `--keep-reference-format`。

Banana 或 GPT 4K 请求中断时，先保留输出目录中的 `state.json`，用 `submission_started_at` 核对平台用量。`diagnostic` 只记录失败阶段、错误类别、耗时和已收到的 HTTP 状态；没有可查询的任务编号，也不会自动重发。

详见 [安装与配置](plugin/skills/apinebula-imagegen/references/setup.md)、[Skill 指令](plugin/skills/apinebula-imagegen/SKILL.md)、[验证记录](验证记录.md)。

## 仓库结构

```text
plugin/.claude-plugin/plugin.json  Claude Code 插件清单
.claude-plugin/marketplace.json   Claude Code marketplace（name: apinebula）
plugin/.codex-plugin/plugin.json   Codex 插件清单（含界面信息）
.agents/plugins/marketplace.json  Codex marketplace（name: apinebula）
plugin/skills/apinebula-imagegen/  两边共用的技能和运行依赖清单
tests/                            开发回归测试，仅完整克隆时提供
install.py                        源码安装器和运行文件清单
packaging/                        免装版构建、平台依赖哈希和安装器
docs/                             构建验收、签名与公证计划
```

## 开发与测试

维护使用 Python 3.13 和完整克隆。Mac 运行 `python3 packaging/build_packages.py macos`，Windows x64 运行 `py -3.13 packaging/build_packages.py windows`，成品和校验文件写入 `dist/`。也可手动触发 GitHub Actions 的 Portable installers 工作流。见[构建与验收](docs/build.md)和[签名与公证计划](docs/signing.md)。

```text
python3 plugin/skills/apinebula-imagegen/scripts/run.py --self-test  # 检查依赖导入和命令启动
python3 tests/run_tests.py  # 完整克隆后运行离线回归测试，无需 Key
claude plugin validate .
claude plugin validate ./plugin
```

Windows 把 `python3` 换成 `py -3`。

- 发版时同时改 `plugin/.claude-plugin/plugin.json` 和 `plugin/.codex-plugin/plugin.json` 的 `version`，两边才会拉到更新。
- 依赖改动时同步更新 `requirements.txt`、`requirements.lock` 和 `packaging/locks/` 中的三份哈希清单；启动器检测到 lock 变化会自动重建环境。

## 多台电脑协作

- 每台电脑克隆同一个仓库，并执行一次 `git config --local pull.ff only`。
- 开始工作前先提交本地修改，再执行 `git pull --ff-only`。如果因为两边分叉而停下，先看清两边的改动，再决定合并还是变基。
- 功能修改放在分支上，通过 Pull Request 合入；`main` 始终保持可用。
- 换到另一台电脑前，先推送完成的工作。

项目代码以 [MIT 许可证](LICENSE) 发布。成品包保留 Python 和第三方依赖各自的许可。第三方 API 与对象存储的用量由各自服务商计费。
