# ZiCode Tools

[开发计划](docs/PLAN.md) · [跨机交接](docs/HANDOFF.md) · [开放事项](https://github.com/ax2/zicode-tools/issues) · [待评审改动](https://github.com/ax2/zicode-tools/pulls)

[ZiCode Studio](https://github.com/ax2/zicode-studio-desktop) 的工具中心与快捷工具。这个仓库维护工具目录、筛选、收藏、最近使用、命令面板中的工具入口、输入、结果、草稿和工作台界面。桌面端负责插件安装与授权、工作区持久化、文件选择、托盘和原生执行。

## 独立运行

只需这个仓库、Git、Node.js 22 和 Bun 1.4.3。首次安装需要访问依赖仓库。调试服务仅监听本机，端口被占用时会退出。

```sh
git clone https://github.com/ax2/zicode-tools.git
cd zicode-tools
bun install --frozen-lockfile
bun run dev
```

- 在 [内存模式](http://127.0.0.1:5196/) 中可用 JSON 格式化和 UTF-8 字节数检查界面。收藏、最近使用和输入仅在当前页面有效。
- 运行 `bun run dev:native` 打开 [插件模式](http://127.0.0.1:5186/)。该模式通过 Node WASI 调用公开的 Compare 0.1.1 测试包，提供五项查询和比较能力。它不启动桌面程序，不接入日常工作区。两个模式可同时运行。
- 在插件模式中收藏「JSON 路径查询」，切到收藏列表，打开它。输入 `{"list":[3,5,8]}`，查询填 `$.list[1]`。执行后结果文本应为 `[5]`。从命令面板返回该工具应保留输入和结果。可在浏览器开发者工具中给 `src/` 和 `dev/gateway.ts` 下断点。
- 输入不完整的 JSON 时，内存样例和 Compare 的 `INVALID_INPUT` 都会提示检查输入。直接修改后再执行即可。刷新页面会清空临时工作区。
- 文件授权、保存、真实托盘和跨重启恢复在桌面端用独立测试资料验收。独立环境没有任意插件安装或本机目录读写入口。

## 验证与发布

```sh
bun run verify
bun run test:native
bun run smoke:native
```

`verify` 检查类型、组件与业务测试、调试页面构建和源码包边界。需要指定桌面 Worker、宿主响应或其他候选插件的用例在缺少对应输入时跳过。另两条命令检查真实 WASI 结果、校验收据和仅限本机的调试接口，包括错误输入、来源和大小限制。CI 在 Windows 上运行同一组命令。

1. 在[本仓库](https://github.com/ax2/zicode-tools/issues)记录应用问题，统一使用 [Studio Project #4](https://github.com/users/ax2/projects/4) 的工具模块。独立分支提交 PR，更新 `package.json` 的稳定版本并等待检查通过。
2. 在干净的合并提交打与版本相符的 `vX.Y.Z` 标签并推送。发布工作流验证版本、提交和测试，将 `dist/studio-tools.json` 上传到 [GitHub Releases](https://github.com/ax2/zicode-tools/releases)。每个版本只发布一次。
3. 桌面端从正式 Release 检查版本、提交和 SHA-256，单独更新 `studio-tools.lock.json`。升级 PR 通过集成检查后自动合并。桌面正常构建只恢复锁定版本，回退时还原对应升级 PR。

源码包只含 `src/` 下的 TypeScript 文件及测试、`tool-center.css` 和 `zh-CN.js`。[调试 SDK](sdk/README.md)、`dev/`、`tests/fixtures/`、WASM 和依赖都不随源码包发布。应用通过 `@zicode/studio-sdk/tools` 与桌面集成。

## 补充桌面验收

日常开发只需上面的独立验证。复测桌面交付时，可通过进程环境提供已验收的固定候选，使用合成数据和独立测试资料。先将各候选的外部收据、目录索引和 Worker 摘要与交付记录核对，避免使用来源不明的程序、个人项目、真实账号或生产回执。

| 输入 | 提供给测试的环境变量 |
| --- | --- |
| 同一份 Studio Windows 可执行程序 | `ZICODE_TEST_COMPARE_WORKER`、`ZICODE_TEST_TRANSFORM_WORKER`、`ZICODE_TEST_WORKER_EXE` |
| Compare 0.1.1 和 Compute 0.2.0 各自的 `runtime/tools.wasm` 文件 | `ZICODE_TEST_COMPARE_MODULE`、`ZICODE_TEST_TRANSFORM_MODULE` |
| Compute 候选目录和工作台测试开关 | `ZICODE_TEST_COMPUTE_PACKAGE`、`ZICODE_TEST_COMPUTE_WORKBENCH=1` |
| JSON Schema 和 Table Merge 独立格式候选目录 | `ZICODE_TEST_JSON_SCHEMA_PACKAGE`、`ZICODE_TEST_TABLE_MERGE_PACKAGE` |
| 宿主的转换预览和 CSV 合并预览回执文件 | `ZICODE_TEST_DATA_TRANSFORM_RESPONSES`、`ZICODE_TEST_CSV_MERGE_RESPONSES` |

Table Merge 使用可接收两份输入文本的 `com.zicode.devtools.table-merge`。需要文件授权的 `table-merge-file` 由桌面另行验证。两份回执分别取自 Studio 的 `data_transform_preview_frozen_host_results` 和 `csv_merge_preview_frozen_host_responses` 测试，保留完整的 UTF-8 输出。确认两项测试本身通过，再执行以下命令，并核对跳过项为零。

```sh
node node_modules/vitest/vitest.mjs run --maxWorkers=2 --minWorkers=1 --testTimeout=45000
```

这些外部资料只供本轮验收使用。不要把可执行文件、额外候选、回执日志或本机路径提交到仓库。

## 维护 ZiDevTools

[统一开发与验证](docs/UNIFIED.md) · [Windows 应用](zi-devtools/README.md) · [工具目录](zi-devtools/docs/tools.md)

工具中心独立会话在同一个 Issue 和 PR 中维护界面、原生实现、插件及其证据。根目录提供 `bun run dev:desktop`、`bun run verify:catalog`、`bun run test:desktop` 和 `bun run verify:all`。

从本仓 `zi-devtools/` 按需构建独立候选包。保留原许可、NOTICE、来源、版本、测试样例和逐文件校验收据。先核对包身份与文件清单，再测试成功和失败输入、权限、资源上限及结果展示。桌面安装与授权单独验收，沿用稳定的插件和能力标识。不要直接读取兄弟仓库的工作目录或跟随其开发分支。

当前插件模式只运行仓库内固定的 [Compare 样例](tests/fixtures/devtools-compare-precise/compare-0.1.1-candidate-01)。这是未签名的开发样例，未获桌面安装授权。另一个 Diagnostics 样例仅提供测试清单及署名。应用代码采用 [MIT 许可](LICENSE)，样例按各自目录的许可分发。

## 单独运行和升级 SDK

在本仓库使用 Node 22、Bun 1.4.3、Git 和 curl。运行 `bun install --frozen-lockfile` 时从 [Studio SDK](https://github.com/ax2/zicode-studio-sdk) 的正式发布包按锁恢复，无需桌面源码或相邻工作目录。

- `bun run dev` 启动[内存模式](http://127.0.0.1:5196/)。在 `src/` 设置断点，开发宿主位于 `dev/`。
- `bun run dev:native` 启动[WASI 插件样例](http://127.0.0.1:5186/)。服务只监听本机。按 Ctrl+C 停止。操作系统的窗口和授权仍需在桌面验收。
- 切换分支后可运行 `bun run sdk:restore`。通过 `bun run sdk:verify` 检查文件，通过 `bun run verify` 验证应用。首次离线恢复可用环境变量 `STUDIO_SDK_ARCHIVE` 指定对应版本的 `studio-sdk.json`。摘要和版本检查仍会执行。

[使用清单](studio-sdk.files.json)中的路径都由[版本锁](studio-sdk.lock.json)管理。请在 SDK 仓库修改共享模块，本地编辑会阻止覆盖。[自动升级](.github/workflows/studio-sdk.yml)每六小时检查正式版，兼容升级只修改 SDK 锁，检查通过后合并。应用包声明接口版本 `1.0.0`，不包含 SDK 源码。更新 SDK 不会发布应用或桌面安装包。

## Studio 共享设置

独立调试与本地运行默认使用本机 Studio 的 `programming` 场景。调试前可用 `ZICODE_STUDIO_SCENE` 指定场景，将 `ZICODE_STUDIO_SETTINGS_ROOT` 指向独立测试资料的 `system` 目录。刷新页面读取主题和语言，优先使用 URL 参数 `?lang=en` 或 `?lang=zh-CN`，兼容 `?locale=`。无有效参数时使用 Studio 设置，未读取到时保留 SDK 当前语言。

从工具栏的「模型设置」进入 Studio 共享设置。按用途选择跟随 Studio 默认、目录中的模型别名或本应用独立配置。点击「保存此用途」会写入当前场景下工具中心的模型选择，刷新页面后仍然有效。若另一窗口已修改配置，关闭并重新打开设置后再选择。独立服务不会将可选密钥写入偏好或共享快照。

旧宿主未提供模型设置接口时，工具栏隐藏该按钮。模型选择不会启动推理，也不会授予插件执行、文件或网络权限。JSON、字节数与 Compare 样例仍在本机运行。

## 插件签名复验

运行 `bun run test:signing-lab` 检查隔离签名逻辑。完整的 Vault Transit 和 Windows 桌面复验见[本地签名测试说明](scripts/signing-lab/README.md)。正式签发保持停用。
