# APINebula ImageGen

用 APINebula 生成和修改图片的插件，同一份技能可装进 **Codex**（ChatGPT 桌面版里的 Codex、Codex CLI）和 **Claude Code**（终端、Claude 桌面版的 Code 标签页），macOS 和 Windows 都能用。

| 模型 | APINebula 分组 | 方式 |
| --- | --- | --- |
| `gpt-image`（如 `gpt-image-2.6`） | gpt-image-2-1k | 异步任务，提交后按编号查询和下载 |
| `image2-4k`（如 `gpt-image-2.6-flare`） | image2-4k | 同步生成或编辑，固定请求 3840×2160 横图，核验实际像素 |
| `gemini-*-flash-image`（默认）、`gemini-*-pro-image` 等 | nanobanana | 同步，一次返回图片；可设比例和 1K/2K/4K |

模型版本不写死：每次提交前按你的 Key 查可用模型，自动用同系列最新版。4K 别名优先选择 Flare 系列。

`gpt-image` 和 `image2-4k` 别名遇到临时网络故障时会重查一次模型列表。列表仍不可用时，会在上传参考图和创建任务前停止。普通 GPT 使用 `submit --wait 40` 可在同一进程内查询并下载，后续只需用 `status` 查询原任务。生成请求不会自动重发。

连续修改（"再亮一点""改成白天"）自动沿用本聊天上一张成功出图，不用重复附图。

本仓库由只支持 Codex 和 gpt-image 的 [apinebula-imagegen](https://github.com/adamqiu1001-cpu/apinebula-imagegen) 改造而来。

## 安装

需要 Python 3.10+、网络，以及每人自己的 APINebula Key（每个分组一把）。

从 2.2.1 起，两种插件只安装 `plugin/` 下的内容。下面的首次安装命令使用 `--sparse`，让 Git 跳过开发测试目录。完整克隆仓库仍会检出 `tests/`。旧版客户端不支持此选项时，可用下方 ZIP 安装。

### Claude Code

```text
claude plugin marketplace add adamqiu1001-cpu/apinebula-imagegen-plugin --sparse .claude-plugin plugin
claude plugin install apinebula-imagegen@apinebula
```

终端、桌面版 Code 标签页和 VS Code 共用这份安装。

### Codex / ChatGPT 桌面版

```text
codex plugin marketplace add adamqiu1001-cpu/apinebula-imagegen-plugin --sparse .agents/plugins --sparse plugin
```

然后在 ChatGPT 桌面版的插件目录（或 Codex CLI 的 `/plugins`）安装 **APINebula ImageGen**，新开对话。

### 不用插件

[下载 ZIP](https://github.com/adamqiu1001-cpu/apinebula-imagegen-plugin/archive/refs/heads/main.zip) 并解压，在含 `install.py` 的目录运行 `python3 install.py --host both`（Windows：`py -3 install.py --host both`），把技能复制到 `~/.agents/skills/` 和 `~/.claude/skills/`。只要一边就用 `--host codex` 或 `--host claude`。不要和插件版同时装。

安装器只复制 8 个运行文件。已有同名普通技能时，请先将旧目录移到技能目录之外备份，再安装到空位置。直接覆盖可能留下旧文件。插件版更新见[安装与配置](plugin/skills/apinebula-imagegen/references/setup.md)。

## 配置 Key

装好后第一次用时，让 Codex / Claude 给出带实际路径的命令，在**自己的终端**里运行，粘贴 Key（输入时不显示）：

```text
python3 "<技能目录>/scripts/run.py" configure-key --group nanobanana
python3 "<技能目录>/scripts/run.py" configure-key --group gpt-image
python3 "<技能目录>/scripts/run.py" configure-key --group image2-4k
```

只配置要用的分组即可。普通 GPT 保留原 Key 文件和 `gpt-image` 命令名，也接受 `gpt-image-2-1k`。配置多组时按普通 GPT、nanobanana、image2-4k 的顺序选择，可用 `APINEBULA_DEFAULT_MODEL` 指定默认值。不确定 Key 属于哪个分组：`python3 "<技能目录>/scripts/run.py" models --group nanobanana`。Key 存在 `~/.config/codex-imagegen/`，不在仓库里，不要分享这个目录。

第一次运行会在用户目录建一个独立 Python 环境（约一分钟），插件更新不会删掉它。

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
install.py                        不用插件时的普通技能安装器
```

## 开发与测试

源码是 Python 脚本，不需要编译，也没有安装包产物。维护用 `.python-version` 里的 Python 3.13，日常使用支持 3.10+。

```text
python3 plugin/skills/apinebula-imagegen/scripts/run.py --self-test  # 检查依赖导入和命令启动
python3 tests/run_tests.py  # 完整克隆后运行离线回归测试，无需 Key
claude plugin validate .
claude plugin validate ./plugin
```

Windows 把 `python3` 换成 `py -3`。

- 发版时同时改 `plugin/.claude-plugin/plugin.json` 和 `plugin/.codex-plugin/plugin.json` 的 `version`，两边才会拉到更新。
- 依赖改动时 `requirements.txt` 和 `requirements.lock` 一起改；启动器检测到 lock 变化会自动重建环境。

## 多台电脑协作

- 每台电脑克隆同一个仓库，并执行一次 `git config --local pull.ff only`。
- 开始工作前先提交本地修改，再执行 `git pull --ff-only`。如果因为两边分叉而停下，先看清两边的改动，再决定合并还是变基。
- 功能修改放在分支上，通过 Pull Request 合入；`main` 始终保持可用。
- 换到另一台电脑前，先推送完成的工作。

以 [MIT 许可证](LICENSE) 发布。此仓库不包含个人密钥、生成图片或产品源代码。第三方 API 与对象存储的用量由各自服务商计费。
