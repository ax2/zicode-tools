# 工具中心跨机交接

[开发计划](PLAN.md) · [调试与架构说明](../README.md) · [稳定版本](https://github.com/ax2/zicode-tools/releases/latest) · [构建记录](https://github.com/ax2/zicode-tools/actions/workflows/release.yml)

## 从哪里开始

同一次克隆已包含完整的 [ZiDevTools 原生工程](../zi-devtools/README.md)。按[统一开发说明](UNIFIED.md)恢复工具链，在工具中心会话接续两端工作。历史签名包、用户授权和本机草稿须分别核对。

从[正式发布列表](https://github.com/ax2/zicode-tools/releases/latest)核对当前版本、标签和 `studio-tools.json` 的摘要。[v0.2.0 交付记录](https://github.com/ax2/zicode-tools/issues/54)包含双入口、模型设置和回归检查。新开发先获取远端 main，再确认对应 Issue 和 PR 的最新提交。复现已发布版本时使用标签。

建议单独开一个工具中心独立会话。只改本仓，先读 [AGENTS.md](../AGENTS.md) 和 [计划](PLAN.md)。从 [Project #4](https://github.com/users/ax2/projects/4) 按 Repository 筛选 ax2/zicode-tools，核对模块、负责会话、优先级与依赖。无需复制另一台机器的会话、开发缓存或整套桌面仓库。

## Windows 独立启动

准备 Git、GitHub CLI、Node.js 22.13 或更高的 22.x 版本及 Bun 1.4.3。首次安装需要联网。以下命令适用于空目录。

~~~powershell
git clone --config core.longpaths=true https://github.com/ax2/zicode-tools.git
Set-Location -LiteralPath .\zicode-tools
git status --short --branch
gh issue list -R ax2/zicode-tools --state open --limit 100
gh pr list -R ax2/zicode-tools --state open --limit 100
bun install --frozen-lockfile
bun run dev
~~~

若已有检出，先查看本地差异、当前分支和上游，执行 `git fetch origin` 后再选择工作分支。不要覆盖未推送提交。开发入口为 `src/`、`dev/`、`scripts/` 与 `tests/`。默认访问 [127.0.0.1:5196](http://127.0.0.1:5196/)，以终端实际地址为准。验证模型选择前，按[共享设置说明](../README.md#studio-共享设置)在启动服务的进程中指定隔离目录。

## 最小验证

在内存模式用 JSON 格式化和 UTF-8 字节数检查目录、输入和结果切换。运行插件模式后用固定的 Compare 样例复核 WASI 调用。

插件模式在本机 5186 端口使用 Node WASI，独立仓无需 Rust 桌面构建。Compare 调试样例不会自动安装到桌面。参照[全工具清单](https://github.com/ax2/zicode-studio-desktop/blob/main/docs/plugins/devtools-all-tools.md)和[互操作协议](https://github.com/ax2/zicode-studio-desktop/blob/main/docs/plugins/devtools-interoperability.md)，只交换冻结源包和协议，保持项目独立。

结束调试后按改动范围运行以下检查，记录实际使用的提交、测试数据类型和仍未覆盖的场景。单独运行原生调试可用 `bun run dev:native`。

~~~powershell
bun run verify
bun run test:native
bun run smoke:native
~~~

## 在途分支

请在[当前分支列表](https://github.com/ax2/zicode-tools/branches)和[最新 PR](https://github.com/ax2/zicode-tools/pulls)检查交接后的工作，勿把归档或临时测试分支当成主线。

## 完成交接

将改动、验证和限制记录到本仓对应 Issue，提交到自己的分支。日常开发保持当前版本。正式发布时按 [README](../README.md) 和发布工作流生成带版本与摘要的源包。桌面使用已发布版本，仓库间只交换稳定源包与公开协议。
