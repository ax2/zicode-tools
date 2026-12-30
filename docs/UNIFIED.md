# 工具中心与 ZiDevTools 统一开发

从 [#41](https://github.com/ax2/zicode-tools/issues/41) 起，由工具中心独立会话维护两部分。新工作在 [ax2/zicode-tools](https://github.com/ax2/zicode-tools/issues) 查重登记，加入 [Studio Project #4](https://github.com/users/ax2/projects/4)，模块选「工具」，补齐优先级、里程碑和依赖。一次需求的 UI、核心、插件和验证在同一个 PR 交付。确需宿主或 SDK 变更时关联桌面 Issue。

| 目录 | 范围 |
| --- | --- |
| `src/`、`dev/` | 独立调试与 Studio 共用 ToolCenterApp、ToolLauncher、快捷入口及结果展示。通过版本化 SDK 和适配器使用宿主能力。 |
| `zi-devtools/src/`、`zi-devtools/crates/` | 现有 Windows Rust 应用和可复用算法。保留独立运行、服务管理、安装和更新能力。 |
| `zi-devtools/docs/tools.json`、`zi-devtools/plugins/` | 原生目录、迁移状态和插件。按工具标识、版本、权限与测试收据核对候选。 |

Studio 管理安装、授权、Worker、托盘、原生服务与持久化。原生工具的实现状态、候选包验证和 Studio 实机验收分别记录。[#39](https://github.com/ax2/zicode-tools/issues/39) 与 [Studio #26](https://github.com/ax2/zicode-studio-desktop/issues/26) 保留原验收条件。来源收据不能替代正式签名包或历史用户授权。

## 本机验证

在 Windows 使用 Node 22、Bun、Python 3.12、MSVC 和 Rust 1.88.0（含 rustfmt、clippy 和 wasm32-wasip1）。在根目录执行 `bun install --frozen-lockfile`，SDK 按锁文件恢复。无需另行克隆原仓。

- `bun run dev` 启动工具中心。使用 `bun run dev:native` 核对本地适配。用同一份隔离样例验证独立与集成布局、主题、搜索、收藏、参数、草稿、执行与错误恢复。
- `bun run dev:desktop` 启动 Windows 应用。也可进入 `zi-devtools/` 单独使用 Cargo 和 Python。
- `bun run verify:catalog` 核对工具目录、插件迁移图、契约和来源测试。更改工具后在原生目录执行 `python scripts/sync_tools.py` 并审查差异。
- `bun run verify:all` 串行运行前端验证、原生适配测试与冒烟、目录检查和 Rust 工作区测试。符号链接测试需要相应 Windows 权限。另查 CI 中的格式、Clippy、WASI 对照、安装升级、资源管理器及 MCP 专项检查。
- 活跃的原生验证工作流位于根目录 `.github/workflows/zi-devtools-*.yml`，按路径触发或手动执行。打包 Studio 应用仍沿用原清单，排除原生工程、候选目录与本机状态。

## 历史和发布

[原仓](https://github.com/ax2/zi-devtools) 主线以双亲合并导入。可用 `git log 2c79091^2 -- src/main.rs` 查原路径历史。[导入时的引用表](zi-devtools-history.json) 记录原始分支和标签。远端 `history/zi-devtools` 仅保留分支历史，按表中提交号查看内容，开发从 `main` 开始。

原下载地址、更新信任、已发布资产和标签保持原样。原生发布和签名工作流仅作为模板保存在 `zi-devtools/.github/workflows/`。未来切换渠道前，需独立确认签名、旧版升级、回滚、下载地址和版本命名。不要将原生版本推至根级 `v*` 标签。Studio 继续通过稳定源包和锁文件装配。
