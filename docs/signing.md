# macOS 公证与 Windows 签名计划

当前构建输出未签名 ZIP，供本机或受控环境验收。下面是面向外部分发的实施计划。现有工作流没有签名步骤，也没有配置证书。双击脚本和 ZIP 的校验值不能替代系统认可的发布者身份。

## 共同准备

- 确认发布主体、产品标识、维护人、证书有效期及续期负责人。记录版本、提交、运行环境与依赖哈希。只给已审查的标签或提交开启独立签名作业。
- 使用受保护的 GitHub Actions Environment，限制批准人和来源分支。凭据由维护者在环境密钥或托管签名服务中配置，不放进代码、聊天、命令行参数、构建缓存或附件。常规测试、外部 PR 和手动测试包作业不接触签名身份。
- 先完成原生构建和离线验收，再签名与验签。所有签名和公证步骤完成后，重新生成最终文件的 SHA-256，确认用户拿到的是已验收的文件。签名失败时阻止该渠道发布。
- 签名或封装改变交付形式后，同步更新包内指南、附件名称、验证记录和下载说明。保留可下载的上一稳定版本，证书泄露或失效时暂停发布、撤销或轮换证书，再从可信提交重建。

## macOS

**准备**　加入 Apple Developer Program，申请 Developer ID Application 和 Developer ID Installer 身份。使用受限的 App Store Connect API 密钥或钥匙串项目提交公证。签名身份放入临时钥匙串，作业结束时清理。

**交付方案**　制作带签名的安装助手 `.app`，保留当前安装器的用户目录选择、令牌配置与离线检查功能。用签名的 `.pkg` 分发助手，用户以自己的身份运行助手。避免安装脚本以 root 身份向管理员主目录写入技能或密钥。

1. 清点两个架构的可执行文件、动态库和 Python 扩展。从内层到外层用 Developer ID Application 加安全时间戳签名，启用 Hardened Runtime，逐件验证，不用递归强签掩盖依赖问题。检查 Pillow、TLS 和原生模块加载后再签整个助手。
2. 用 Developer ID Installer 签署最终安装包。用 `xcrun notarytool submit` 提交并等待 Accepted，失败时审阅公证日志。用 `xcrun stapler staple` 附加凭据，再运行 `stapler validate`、`pkgutil --check-signature` 和 `spctl --assess --type install`。
3. 在带正常下载隔离标记的 Apple 芯片和 Intel Mac 上实测 Gatekeeper、断网安装、双端启动、升级与卸载。核对运行环境复制后的代码签名和权限。保留公证提交 ID 与验收记录。

参考 [Apple Developer ID](https://developer.apple.com/developer-id/) 和 [Apple 公证说明](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)。

## Windows x64

**准备**　选择受信 Authenticode 代码签名证书或托管签名服务。优先使用不可导出的硬件或云端密钥，通过短期身份授权签名。准备 Windows SDK 的 SignTool、可信 RFC 3161 时间戳服务和发布者证书链。

**交付方案**　用可签名的原生安装助手和按用户安装的 MSI 或 EXE 封装现有离线载荷。保留用户选择和备份逻辑，避免依赖 `.cmd` 展示发布者身份。配置令牌交给用户终端，安装日志不收集密钥。

1. 核对第三方 EXE、DLL、PYD 的来源和现有签名，保留上游有效签名。先签自有二进制，再签最终安装程序。使用 SHA-256 文件摘要、RFC 3161 时间戳和 SHA-256 时间戳摘要。
2. 使用 `signtool verify /pa /all /v` 和 `Get-AuthenticodeSignature` 检查签名状态、时间戳、证书链和预期发布者。签名不能保证 SmartScreen 一定不提示。
3. 在全新 Windows x64 普通账户实测浏览器下载、中文路径、断网安装、升级、回退和卸载。记录系统版本与安全提示，禁止要求用户关闭安全保护。

参考 [Microsoft SignTool](https://learn.microsoft.com/windows/win32/seccrypto/signtool)。
