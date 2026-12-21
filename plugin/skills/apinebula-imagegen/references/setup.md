# 安装与配置

## 免装 Python 版

适用于没有安装 Python 的电脑。使用者需要 Codex 或 Claude Code，实际生图需要网络和对应分组的 APINebula Key。两种客户端可同时安装，同一客户端请先停用同名插件，以免加载两份技能。

1. 从[发布页](https://github.com/adamqiu1001-cpu/apinebula-imagegen-plugin/releases)下载对应系统的成品 ZIP 和同名 `.sha256`，或使用维护者提供的已核验成品。Source code 只含源码。Mac 用 `shasum -a 256 文件名.zip`，Windows PowerShell 用 `Get-FileHash 文件名.zip -Algorithm SHA256`，比对完整哈希。哈希不能证明发布者身份，来源不明时停止。
2. 完整解压到本地短路径，Windows 避免层级太深。Mac 使用系统归档工具，保留符号链接和执行权限。测试包未经开发者签名或公证，遇安全提示请核实来源并遵循组织策略，不要关闭安全保护。
3. 可先双击 `Check-Environment.command` 或 `Check-Environment.cmd`，离线检查包内技能、Python、依赖、证书加载和 PNG/JPEG/WebP 读写。不检查账户、余额或客户端能否识别技能。
4. 双击 `Install.command`（Mac）或 `Install.cmd`（Windows），输入 1 装到 Codex、2 装到 Claude Code、3 两边都装。安装器会提示备份已有的普通技能，确认后才会替换。安装与自检均不提交绘图请求。
5. 双击 `Configure-Key.command` 或 `Configure-Key.cmd`，选择分组，按提示隐藏输入。已有有效配置可跳过。新开对话试用，安装后不依赖原下载目录。

### 安装后的路径与命令

Codex 用 `~/.agents/skills/apinebula-imagegen/`，Claude Code 用 `~/.claude/skills/apinebula-imagegen/`。下文所有 `python3 "$RUN"` 或 `py -3 "$RUN"` 在免装版中都替换为本机启动器。以下以 Codex 为例，Claude Code 把 `.agents` 换为 `.claude`。

```sh
"$HOME/.agents/skills/apinebula-imagegen/run.command" --self-test
"$HOME/.agents/skills/apinebula-imagegen/run.command" configure-key --group nanobanana
```

```powershell
& "$HOME\.agents\skills\apinebula-imagegen\run.cmd" --self-test
& "$HOME\.agents\skills\apinebula-imagegen\run.cmd" configure-key --group nanobanana
```

### 升级、回退与卸载

- 关闭正在使用技能的任务，下载新成品，重新运行 Install。输入 `YES` 后，旧目录会备份到 `~/.agents/skill-backups/` 或 `~/.claude/skill-backups/`。回退时先把新目录移出 skills，再将备份移回原位置并恢复原目录名 `apinebula-imagegen`。卸载时移出相应技能目录，重新启动客户端。
- 同一次双端安装共用一份内置环境。Mac 存放在 `~/.local/share/apinebula-imagegen/portable/`，Windows 在 `%LOCALAPPDATA%\apinebula-imagegen\portable\`。每次升级保留旧环境供回退。清理前查看两个客户端及其备份中的 `run.command` 或 `run.cmd`，仅移走没有被引用的子目录。安装、升级与回退均不修改用户密钥。
- 免装版启动失败时先检查是否完整解压或移动了运行环境，再用原安装包检查和重装。无需安装系统 Python。

## 插件与源码版的环境

Python 3.10+。macOS 用 `python3 --version` 检查；Windows 用 `py -3 --version` 或 `python --version`。没有合适版本时从 https://www.python.org/downloads/ 安装官方版本（Windows 安装时勾选 Python launcher）。macOS 自带的 Command Line Tools 版 `python3` 可能是 3.9：启动器会自动寻找已安装的 3.10+（如 python.org 版），找不到时报错提示。

插件和源码版不依赖 bash、curl、Homebrew 或 PowerShell 执行策略。

## 安装插件或源码

### 插件市场

两个插件市场都从仓库的 `plugin/` 目录安装。首次添加市场时，以下命令用 `--sparse` 限制检出目录，跳过开发测试。已添加过市场的用户可直接更新，旧的完整市场副本仍可能保留测试文件。

Claude Code（终端或桌面版 Code 标签页共用设置）：

```text
claude plugin marketplace add adamqiu1001-cpu/apinebula-imagegen-plugin --sparse .claude-plugin plugin
claude plugin install apinebula-imagegen@apinebula
```

更新：`claude plugin marketplace update apinebula` 后 `claude plugin update apinebula-imagegen@apinebula`。

Codex（ChatGPT 桌面版里的 Codex 和 Codex CLI 共用）：

```text
codex plugin marketplace add adamqiu1001-cpu/apinebula-imagegen-plugin --sparse .agents/plugins --sparse plugin
```

然后在 ChatGPT 桌面版的插件目录（或 CLI 里的 `/plugins`）找到 APINebula ImageGen 并安装。更新：`codex plugin marketplace upgrade apinebula`。安装或更新后新开对话。

### 源码安装普通技能

在仓库根目录运行安装器即可安装普通技能。安装器只复制 `plugin/skills/apinebula-imagegen/` 中的 8 个运行文件，并准备 Python 环境。

- macOS：`python3 install.py --host claude`（Claude Code，装到 `~/.claude/skills/`）或 `--host codex`（装到 `~/.agents/skills/`），`--host both` 两边都装。
- Windows PowerShell：`py -3 install.py --host both`。

已存在同名目录时停止，不覆盖个人修改。不要同时装插件版和普通技能版，否则会出现两个同名技能。

### Python 环境放在哪

技能目录里不放虚拟环境（插件更新会整体替换该目录）。启动器 `scripts/run.py` 第一次运行时建环境：

- macOS/Linux：`~/.local/share/apinebula-imagegen/venv-<版本>-<哈希>/`
- Windows：`%LOCALAPPDATA%\apinebula-imagegen\venv-<版本>-<哈希>\`

`requirements.lock` 变化时自动重建并删除旧环境。可用 `APINEBULA_IMAGEGEN_HOME` 改位置。`python3 run.py --setup` 只建环境；`python3 run.py --self-test` 检查依赖导入和提交命令能否启动，不读取 Key 或提交绘图请求。首次准备依赖需要联网。

## 配置 Key

每个分组一把 Key，由使用者在自己的终端隐藏输入，输入时不显示字符是正常的。下面的 `RUN` 是 `scripts/run.py` 的绝对路径；插件安装时让 Codex/Claude 告诉你实际路径。

macOS：

```sh
python3 "$RUN" configure-key --group nanobanana
python3 "$RUN" configure-key --group gpt-image
python3 "$RUN" configure-key --group image2-4k
```

Windows PowerShell：

```powershell
py -3 "$RUN" configure-key --group nanobanana
py -3 "$RUN" configure-key --group gpt-image
py -3 "$RUN" configure-key --group image2-4k
```

| 分组 | 可用模型（举例，以 `models` 实际返回为准） | 文件 | 环境变量 |
| --- | --- | --- | --- |
| gpt-image-2-1k（兼容命令名 gpt-image） | `gpt-image-2.6` | `~/.config/codex-imagegen/apinebula-api-key` | `APINEBULA_API_KEY` |
| image2-4k | `gpt-image-2.6-flare` | `~/.config/codex-imagegen/apinebula-image2-4k-key` | `APINEBULA_IMAGE2_4K_API_KEY` |
| nanobanana | `gemini-3.1-flash-image`、`gemini-3-pro-image-preview`、`gemini-2.5-flash-image` 等 | `~/.config/codex-imagegen/apinebula-nanobanana-key` | `APINEBULA_NANOBANANA_API_KEY` |

- 在 APINebula 控制台"令牌管理"创建对应分组的令牌，建议"模型可用列表"留空。不是 OpenAI、Google 或 Anthropic 的 Key。
- 只配了一把也能用：脚本默认选已配置的那个分组。配置多个分组时按 `gpt-image`、`nanobanana`、`image2-4k` 的顺序选择，可设环境变量 `APINEBULA_DEFAULT_MODEL=nanobanana` 改默认（也可以写完整模型名）。
- 模型名不用写死：`--model gpt-image`、`image2-4k`、`nanobanana`、`nanobanana-pro` 每次提交前按这把 Key 的模型列表解析成最新版本。4K 优先 Flare，其次同组的 -4k 系列。写了完整名字但已下线时，自动换成同系列最新版并在输出里注明；加 `--strict-model` 则改为报错。
- 检查 Key 属于哪个分组：`python3 "$RUN" models --group nanobanana`，输出该 Key 能用的模型列表和每个别名当前解析到的模型（`latest`），不建任务。
- macOS 文件权限 0600；Windows 先用 `icacls` 关闭继承、只授权当前用户再写入，失败则不写入。它是限制权限的本地文件，不是加密保险库；不要同步或分享该目录。
- 环境变量优先于文件。脚本不读取或修改 `OPENAI_API_KEY`，也不改 Codex/Claude 的模型配置。

## 本地参考图

**nanobanana：** 参考图以 base64 内联在请求里直接发给 APINebula，不经第三方，不需要配置。

**image2-4k** 使用 multipart 将原文件直接发给 APINebula。两种同步分组都不用配置图床。

**普通 gpt-image** 的异步接口只收 HTTPS 链接，本地图默认临时上传到 tmpfiles.org（`expire=3600`，约一小时后由服务方删除；有效期内持有直链者可访问）。脚本随机化文件名，下载核验原图字节后才提交，不把 Key 发给图床，不在状态文件里记临时链接。授权要求见 SKILL.md。

需要私有存储时用 S3 兼容桶：

1. 创建**私有桶**，不开公开访问。
2. 创建仅能对 `codex-image-reference/` 前缀 PutObject、GetObject、DeleteObject 的专用凭证，不用管理员密钥。
3. 记下 S3 API endpoint、region、bucket、访问密钥。AWS 例：`https://s3.<region>.amazonaws.com`；R2 用控制台给的 S3 endpoint，region 一般是 `auto`。
4. 运行 `python3 "$RUN" configure-storage`，按提示填写（密钥隐藏输入）。配置存于 `~/.config/codex-imagegen/apinebula-storage.json`。
5. 提交时加 `--upload-provider s3`。签名链接 24 小时有效；任务结束后 `cleanup`，或给该前缀设 1–2 天自动删除规则。链接到期不等于对象被删除。

使用原始 PNG/JPEG/WebP，单张上限 20 MiB。

## 连续修改

```text
python3 "$RUN" submit --prompt-file "next-edit.txt" --out-dir "outputs/edit-v2" --continue
```

Codex 按 `CODEX_THREAD_ID`、Claude Code 按 `CLAUDE_CODE_SESSION_ID` 隔离聊天，记录在当前工作目录 `.apinebula/sessions/`，需要保留这个目录和任务文件。两者都没有的终端，每次加同一聊天专属的 `--session-file "work/chat-a.json"`。指定旧版本用 `--from-state "outputs/edit-v1/state.json"`。

## 手动执行示例

按需选择一个示例。先写好 UTF-8 提示词文件，编辑示例还需准备参考图。Windows PowerShell 将 `python3` 换为 `py -3`。

```sh
python3 "$RUN" submit --prompt-file prompt.txt --out-dir output/demo-nb --model nanobanana --aspect-ratio 16:9 --image-size 2K
python3 "$RUN" submit --prompt-file prompt.txt --out-dir output/demo-gpt --model gpt-image --wait 40
# 仅在仍排队或处理中时继续查询
python3 "$RUN" status --state output/demo-gpt/state.json --wait 40 --interval 10
python3 "$RUN" submit --prompt-file prompt.txt --out-dir output/demo-4k --model image2-4k
python3 "$RUN" submit --prompt-file edit.txt --out-dir output/edit-4k --model image2-4k --image "source.png"
```

nanobanana 和 image2-4k 的 `submit` 直接返回图片。GPT 4K 固定请求 3840×2160 横图，读超时为 1800 秒，以实际像素为准。普通 gpt-image 加 `--wait 40` 后会自动查询并下载，超出等待窗口后仅用 `status` 继续查询。结果保存为真实格式的 `image.png`、`image.jpg` 或 `image.webp`。

## 故障恢复

- 插件或源码版启动器报 Python 版本不足：安装 Python 3.10+ 后重试。报依赖安装失败：检查网络/代理后重试，或删除上面的环境目录让它重建。
- 401/403：检查 Key、分组及令牌的「模型可用列表」。用 `models --group ...` 核对，用 `configure-key --group ...` 更新。环境变量已设置时先确认它没有覆盖新文件（`configure-key` 发现同名环境变量时会提示）。
- 报 "contains ... invisible, space or non-ASCII character(s)" 或 "rejected by the gateway"（HTTP 400 且没有内容）：检查 Key 里的不可见字符和代理设置。重新运行 `configure-key --group ...` 粘贴 Key，成功后输出里的 `length` 应等于 Key 的字符数。终端粘贴标记和 BOM 会被自动去掉；仍报错时换一个终端窗口粘贴，或检查代理是否改写了请求头。
- gpt-image 提交 400 `api_error`：多半是 Key 属于 nanobanana 分组。用 `models --group gpt-image` 看列表里有没有 `gpt-image-*`。
- 报 `Model ... is not available to this key`：中转站下线了这个模型且同系列没有替代。按报错里列出的可用模型改 `--model`，或改用别名。
- 额度不足或模型不可用：到控制台确认，不要换成其他模型冒充成功。
- 代理/证书错误：保留 TLS 验证，先检查系统/企业代理及证书。确认能直连后可加 `--direct`，它不改全局网络设置。
- gpt-image `submission_outcome_unknown` 且无任务编号：不要再提交，查平台任务/用量记录。已有任务编号：重复 `status`。
- nanobanana 或 image2-4k `submission_outcome_unknown`：同步请求超时或断网，无法查询；查用量记录后再决定是否用新目录重试。
- 长时间排队（gpt-image）：保留 state.json 稍后继续，脚本不会在后台轮询。
