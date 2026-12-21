# 免装 Python 版构建与验收

这份说明供维护者使用。直接安装请看[开始使用](../开始使用.md)。以下构建生成未签名测试包，不创建 Release，不读取 APINebula Key。签名发布另见[签名与公证计划](signing.md)。

## 本机构建

使用完整克隆、Python 3.13 和 pip，预留数 GB 空间。首次需要访问 GitHub Releases、raw.githubusercontent.com 与 PyPI。Windows x64 请选择较短的工作目录。每个平台都在本系统构建。版本号取自两份插件清单，不一致时停止。

**macOS**（一个 ZIP 包含 Apple 芯片和 Intel，安装时按进程架构选择）

```sh
python3 tests/run_tests.py
python3 -B packaging/build_packages.py macos
(cd dist && shasum -a 256 -c APINebula-macOS-2.3.0.sha256)
ditto -x -k dist/APINebula-macOS-2.3.0.zip ".build/mac-check"
python3 tests/check_portable.py ".build/mac-check/APINebula-macOS-2.3.0"
```

**Windows 10/11 x64**（PowerShell，暂不提供 Windows ARM64 原生包）

```powershell
py -3.13 tests/run_tests.py
py -3.13 -B packaging/build_packages.py windows
$base = "dist/APINebula-Windows-x64-2.3.0"
if ((Get-FileHash "$base.zip").Hash -ne ((Get-Content "$base.sha256") -split ' ')[0]) { throw "SHA-256 mismatch" }
Expand-Archive "$base.zip" ".build/win-check"
py -3.13 tests/check_portable.py ".build/win-check/APINebula-Windows-x64-2.3.0"
```

每次使用空解压目录，任一步失败就停止分发。仅在确认本机已有 Rosetta 时，可在 Apple 芯片上运行 `arch -x86_64 .build/mac-check/APINebula-macOS-2.3.0/Check-Environment.command` 做补充检查。Intel 真机仍需单独验收。

## GitHub Actions

[Portable installers](../.github/workflows/portable.yml) 合入默认分支后，可在 Actions 页面手动选择对应提交所在的分支或标签运行。macOS 和 Windows 两个作业分别执行回归测试、原生构建、完整解压和临时用户安装检查。成功后从对应作业下载 `unsigned-macos` 和 `unsigned-windows`，解开外层 Actions 归档后取出 ZIP 与校验文件。工作流只有仓库读取权限，无签名凭据，不会自动发布。

## 构建输入和输出

- `packaging/runtime-manifest.json` 固定 python-build-standalone 的 CPython 3.13.18 下载源和哈希。更新时核对上游发行记录、许可证列表、架构和 Python ABI，再重新构建。下载证书错误请修复可信 CA 配置，保留 TLS 校验。
- `packaging/locks/` 中三个平台的 wheel 哈希锁必须和技能 `requirements.lock` 的版本一致。改依赖时同步更新 `requirements.txt`、`requirements.lock` 和三份平台锁，从受信发行源核对各平台 wheel 的 SHA-256。旧缓存不匹配时将对应的 `.build/downloads/wheels-平台` 移出后重建。
- 构建按 `install.py` 的文件清单打包技能，不读取本机已安装副本。启动器调用 `scripts/run.py --bundled`，跳过创建虚拟环境和 pip。普通插件和源码安装的启动行为保持原样。
- `.build/` 是本地缓存和临时副本，`dist/` 保存 ZIP 和 SHA-256。包内含离线说明、许可证、`BUILD-MANIFEST.json` 和 `verification.json`。构建自检只覆盖当前执行架构，验收结果另记在[验证记录](../验证记录.md)。

## 发布前验收

1. 检查两端版本号、构建提交、附件名和哈希。检查 ZIP 内不含个人配置、任务、图片或开发测试。保留第三方许可。
2. 在无系统 Python 依赖的干净用户环境解压。运行上述临时用户脚本，确认双端安装、共用解释器、自检和升级备份。另在目标系统双击各入口，确认中文路径、取消、单端选择、备份与回退。
3. 分别在 Codex 和 Claude Code 新开对话，确认只加载一份技能，执行安装目录启动器的 `--self-test`。离线检查不涉及真实密钥或额度。在线出图和对象存储联调需单独授权。
4. 如需正式签名，按[发布计划](signing.md)制作并复验最终文件。记录验证过的平台和限制，取得发布授权后再把成品及校验文件附到对应 Release。
