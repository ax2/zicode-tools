# 发布记录与 Studio 旧档迁移

[#39 验收记录](https://github.com/ax2/zicode-tools/issues/39#issuecomment-8241674622) 使用两个独立入口。日常执行 `bun run test:signing-lab` 只跑离线单元测试。完整复验需要下列外部输入，结果保留在本机。不要提交运行目录、历史档案、候选包、令牌或发布资产。

## 1. 核对已知分发渠道

从工具中心仓库根目录执行。使用 Python 3.12、支持 `--no-lazy-fetch` 的 Git、可读取三仓 Releases 和 Actions 元数据的 GitHub CLI。提前准备原 ZiDevTools 和 Studio 的完整 Git 历史，将本地路径分别赋给 `$ProviderRepo` 和 `$StudioRepo`。工具中心默认取脚本所属仓库，可以传 `--tools` 覆盖。报告必须写到新文件。

```powershell
$Report = Join-Path ([IO.Path]::GetTempPath()) ("distribution-" + [guid]::NewGuid() + ".json")
python -I -X utf8 -B scripts/signing-lab/distribution.py --provider $ProviderRepo --studio $StudioRepo --out $Report
```

脚本分页查询三个 ax2 仓库的发布记录和可见 Actions 产物名称，用远端标签的实际提交读取本地 Git 对象。不会切换分支、修改标签、执行历史代码或下载发布资产。缺少标签或对象会在 `summary.missing` 列出并返回非零状态。补齐外部仓库历史后换新文件重试。网络或权限错误同样会中止，不以空清单代替。

需要核对实物时，在上述命令末尾添加 `--assets $Assets --seven-zip $SevenZip`。将下列四份原始资产按相对路径放入独立目录 `$Assets`。

| 路径 | 原始发布 |
| --- | --- |
| v0.1.0/studio-tools.json | [工具中心 v0.1.0](https://github.com/ax2/zicode-tools/releases/tag/v0.1.0) |
| v0.1.1/studio-tools.json | [工具中心 v0.1.1](https://github.com/ax2/zicode-tools/releases/tag/v0.1.1) |
| zicode-studio-v0.6.5-file-tools.zip | [Studio v0.6.5](https://github.com/ax2/zicode-studio-desktop/releases/tag/v0.6.5) |
| ZiCode.Studio.Desktop_0.7.2_x64-setup.exe | [Studio v0.7.2](https://github.com/ax2/zicode-studio-desktop/releases/tag/v0.7.2) |

`$SevenZip` 指向 [7-Zip 26.07 Windows x64](https://github.com/ip7z/7zip/releases/tag/26.07) 的 7z.exe，旁边需有同版 7z.dll。使用可信、干净目录。脚本校验 [四份资产](distribution.py)和[解包工具](history.py)的 SHA-256 后读取内容或目录，不运行安装程序。

### 判读结果

- 按仓库查看 `summary.checked` 与 `releases` 数量，逐项检查 `artifactLeads`、`assetLeads` 和 `noteLead`。这些是名称或说明线索。查看 `source.containers`、`source.manifests`、`source.reviewConfig`、`source.unparsed` 区分容器、精确 ID、打包配置命中和未解析清单。保留 `time-zone` 和 `timezone` 两个独立 ID。
- 仅显式提供实物时，`verifiedSamples` 才包含工具中心源码文件、文件工具 ZIP 的插件 ID 和旧版安装包目录检查。测试样例、源码清单、候选回执和本地化提示都不足以证明正式分发。
- 未检查所有二进制内容及私下分发、不可见或已删除的记录。发现历史签名包时另行核验原始容器、来源收据和独立发布者指纹，不能根据名称直接沿用授权。

## 2. 旧版发行程序写入与新版迁移

先按[隔离签名复验](README.md)准备 Windows x64、PowerShell 7、Vault、四个冻结候选目录及回执、Studio 0.8.27-dev.41 运行副本。沿用该文档的 `$inputs` 和 `$DesktopRuntime`，另备上表的 `$SevenZip` 和 Studio v0.7.2 安装包。建议使用仓库外短路径、充足磁盘空间及已解锁的隔离桌面。

```powershell
$history = @{
    DesktopSource = $DesktopRuntime
    Studio072Setup = Join-Path $Assets 'ZiCode.Studio.Desktop_0.7.2_x64-setup.exe'
    SevenZip = $SevenZip
}
./scripts/signing-lab/replay.ps1 @inputs @history
```

脚本只用新建的本地 Vault 临时身份。正式策略必须保持停用。旧版安装包解到本次运行目录，校验主程序后仅在副本内注入 WebView 探针。通过旧版宿主 API 建档，在 programming 启用四包，授予 JSON 注册和正则读取权限，在 finance 禁用并拒绝。旧版重开后登记表须保持原始格式。新版只接收宿主写入的隔离标识与插件目录副本。

- 常规历史路径包括旧版 2 阶段、同签 8 阶段和换签 7 阶段。原档 108 个文件的摘要保持一致，含 102 个插件内容文件。两个新档案各核对 204 个文件，包含升级前后版本。迁移时逐项检查两个场景共 8 条记录和发布者公钥。换签后旧记录可保留在旧身份下，新身份不得继承有效权限。只有重新审核的场景可以启用。撤权后重启仍须阻止重装。
- 如需复验可选对照，在调用前加 `$history.LegacyFixture = $LegacyFixture`。仅接受[前次 v0.7.2 宿主测试](https://github.com/ax2/zicode-tools/issues/39#issuecomment-8214951009)留存的 0.1.0 隔离材料。根目录需有原始 packages.json、其列出的四份阶段 0 容器、original/data/plugins 的完整 104 文件树。校验固定索引和目录摘要后复制到新目录，额外验证 7 阶段、200 个文件。缺少这份材料时省略该参数，报告须注明未复核对照组。不要提供日常用户档案。
- 查看首行输出目录内的 `current/desktop-report.json`、`current/original.json`、各路径的 `events.jsonl` 和分阶段登记表。出现错误时查对应阶段日志，不编辑登记表或替换摘要。完整复验模拟审批及升级版本，不包含手动文件选择、真实用户资料、生产签名或发布。
