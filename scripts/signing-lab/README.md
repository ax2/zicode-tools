# 插件签名隔离复验

用于 [#39](https://github.com/ax2/zicode-tools/issues/39) 的本机测试。四个插件共用一把临时 Ed25519 专钥。每次启动 Vault 都生成新身份，测试审批由脚本提供。正式发布者策略必须保持 `disabled`，公钥、服务引用、保管人和复核人必须为空。不要传入正式凭据或把产物用于分发。

历史分发核查、Studio 0.7.2 建档和换签迁移请见[历史复验说明](HISTORY.md)。历史模式须显式提供旧版安装包和解包工具。

## 日常回归

在仓库根目录运行 `bun run test:signing-lab`。Node 22 和 Python 3.12 的标准库即可执行策略、请求、重放、验签、ZIP 边界、分发清单和迁移规则测试。Windows CI 仅执行这部分，不下载 Vault 或启动桌面。

## 服务复验

冻结样本按 [snapshot.mjs](snapshot.mjs) 固定的四份回执读取。`--fixture-inventory` 仅供清点历史样本，输出 `fixtureOnly` 和 `sourceDirty`。旧 timezone 与 regex-replace 的 provenance.json 标有未提交来源，普通预检和 `--audit-only` 均应拒绝。隔离验签不改变它们的来源状态。

使用 Windows x64、PowerShell 7、Node 22.20、Python 3.12。准备官方 Vault 2.2.3 Windows amd64 的 vault.exe（摘要见 [run.mjs](run.mjs)），以及下表中四个冻结目录。每个目录同级都要有原始的 `<目录名>-verification.json`。通过验收资料保管方取得这些输入，保留回执原始字节。仓库不包含二进制、候选包或桌面档案。

| 目录 | 仅供升级测试的版本 |
| --- | --- |
| json-object-0.1.1-candidate-04 | 0.1.2 |
| time-zone-0.2.0-candidate-03-source-01 | 0.2.1 |
| timezone-0.2.0-candidate-01 | 0.2.1 |
| regex-replace-0.2.0-candidate-01 | 0.2.1 |

以下示例中，先将 `$VaultExe` 设为可执行文件路径，`$Cases` 设为冻结目录的父目录。输入分散时可分别指定。默认在系统临时目录创建全新的 `signing-qa-*`，也可用 `-Workspace` 指定仓库外已存在的短路径目录。

```powershell
$inputs = @{
    Vault = $VaultExe
    JsonObject = Join-Path $Cases 'json-object-0.1.1-candidate-04'
    TimeZoneHyphen = Join-Path $Cases 'time-zone-0.2.0-candidate-03-source-01'
    Timezone = Join-Path $Cases 'timezone-0.2.0-candidate-01'
    RegexReplace = Join-Path $Cases 'regex-replace-0.2.0-candidate-01'
}
./scripts/signing-lab/replay.ps1 @inputs
```

1. [snapshot.mjs](snapshot.mjs) 固定四份回执的 SHA-256。运行器调用仓库预检，确认文件清单匹配且正式签发仍拒绝请求。只在测试副本构造升级版本，源目录和项目版本保持不变。
2. Vault dev 和 [签名代理](broker.mjs) 仅监听本机回环。代理使用受限身份，按审批内容重建待签字节，拒绝调用方直接提交消息。新请求不能复用审批，完全相同的重试复用首份结果。
3. 每个身份应完成 8 次独立验签、1 次幂等重试、4 项 Vault 拒绝和 18 项代理拒绝，覆盖篡改、撤权和停服。检查首行输出路径内的 `current/service.json`、`audit.jsonl` 和 `packages.json`。归档位于 `current/test-only/`。若校验失败，保留日志并核对输入，勿用新回执替换摘要来跳过检查。

## 桌面复验

另备可信、干净的 Studio 0.8.27-dev.41 Windows 运行目录（含完整资源，主程序摘要见 [desktop.py](desktop.py)），将其路径赋给 `$DesktopRuntime`。使用已解锁的隔离桌面，确保磁盘可容纳运行目录副本。

```powershell
./scripts/signing-lab/replay.ps1 @inputs -DesktopSource $DesktopRuntime
```

脚本在同一次复验中生成 `current` 和 `prior` 两个临时身份，仅在副本内注入 WebView 探针。查看 `current/desktop-report.json`，确认同签 8 阶段覆盖升级、重启、回退、再升级和撤权，换签 6 阶段覆盖旧授权失效、重新审核、重启和撤权。两条路径各核对 204 个文件，共 5 轮 Worker 执行。

换签使用本轮生成的旧身份和合成档案。探针自动操作宿主接口，未覆盖人工文件选择、真实历史分发档案或正式双人审批。测试结束后 Vault 应已停止。若进程被强行中断，核对本轮启动的进程是否退出。复验目录只留在本机，核对完成后可整目录清理。

## 手动选包和权限复验

[工具中心 #39](https://github.com/ax2/zicode-tools/issues/39) 的界面复验使用独立测试身份。在另一台机器先按上面的「服务复验」生成本机样本。将 `$Lab` 设为此次输出下的 `current`，`$DesktopRuntime` 设为可信的测试运行目录。用未注入探针的 Studio 打开全新隔离档案。不要使用日常档案或复用已有的发布者信任。

```powershell
$ProfileRoot = Join-Path ([IO.Path]::GetTempPath()) ("studio-qa-" + [guid]::NewGuid().ToString("N"))
$Package = Join-Path $Lab 'test-only/lab-regex-replace-0.zicode-plugin'
(Get-Content (Join-Path $Lab 'service.json') -Raw | ConvertFrom-Json).testFingerprint
$Package
Start-Process -FilePath (Join-Path $DesktopRuntime 'zicode-studio-desktop.exe') -WorkingDirectory $DesktopRuntime -ArgumentList ('--isolated-profile "' + $ProfileRoot + '"')
```

待 Studio 创建隔离档案后，在仓库根目录运行以下命令。省略 `--watch` 可只采样一次，持续观察最长 1800 秒。输出只写到终端。

```powershell
python -I -B scripts/signing-lab/observe.py $Lab $ProfileRoot --watch 900
```

1. 在「工具 → 管理插件 → 安装签名插件包」通过原生选择框打开 `$Package`。核对 Regex Review、版本 0.2.0、`resource.read` 和本轮完整测试指纹。点击「安装已核对签名包」，先取消信任。检查发布者仍为 `absent`，安装文件数为 0。
2. 再次核对同一测试包并确认信任，在授权页选择「保持停用」。确认 `trusted`、`matches=true`，没有启用或已授予读取权限的记录。在 programming 单独允许读取并启用，核对 `sameSigner` 和读取权限，finance 不应继承。
3. 单独撤销读取权限，检查插件停用。再撤销该测试发布者，核对 `revoked`。用相同隔离路径重启，验证仍无法重装。逐步记录对话框及操作结果。

观察器比对该批测试包、安装文件与本地登记状态，不执行安装或授权。场景缺席表示无记录，`resource.read` 为 `null` 表示无显式值。不能仅凭缺少记录判定用户点了拒绝，也不能用磁盘状态证明实际执行已被阻止。手动弹窗与重启后的行为需现场核对。不要提交测试包、档案或原始日志。
