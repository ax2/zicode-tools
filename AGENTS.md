# ZiCode Tools

- 在本仓库独立处理工具中心与快捷工具。应用代码在 `src/`，调试适配器在 `dev/`。不依赖同机其他仓库或日常工作区。
- 使用本仓库 Issue 和统一的 Studio Project #4。保留已有里程碑与依赖。宿主权限、持久化、插件安装和系统集成问题在桌面仓库跟踪。
- 阅读 README 中的调试和发布步骤。提交前运行 `bun run verify`、`bun run test:native` 和 `bun run smoke:native`。记录需要外部候选包或桌面 Worker 的未跑用例。
- 保持工具标识、收藏、输入与草稿协议兼容。所有宿主能力通过 Studio 适配器。未经验证的候选、个人数据与本机绝对路径不得提交。
- 发布使用稳定版本和全新标签。不要修改已发布资产、桌面恢复目录或其他会话的工作。

## ZiDevTools

- 本仓统一维护 `zi-devtools/` 中的原生应用、Rust 核心、工具目录、插件、验证及打包脚本。遵循[统一开发说明](docs/UNIFIED.md)和[原生工程约定](zi-devtools/AGENTS.md)。涉及两端的同一需求使用一张本仓 Issue 和同一个 PR。
- 修改原生工程请运行 `bun run verify:catalog`、`bun run test:desktop` 和对应的 Windows 工作流。原始发布与签名模板保持停用，未经单独安排不得迁移更新渠道、密钥或发布标签。

## 独立排期与交接

- 本仓由工具中心独立会话负责。首读 [开发计划](docs/PLAN.md)、[跨机交接](docs/HANDOFF.md) 和 [README](README.md)。核对当前仓库、未提交工作和其他会话再开始。
- 从 [本仓 Issue](https://github.com/ax2/zicode-tools/issues) 与 [Project #4](https://github.com/users/ax2/projects/4) 读取最新安排。每项开发使用独立 Issue、编号里程碑和主模块「工具」，记录优先级、负责会话及实际验收状态。阻塞关系使用 GitHub 依赖，保持事项单层。
- 按本仓节奏开发和发布。同名桌面里程碑不决定交付日期。桌面在发版时选取最新稳定版本。跨仓能力缺口记录接口与证据，避免在消费方生成目录修改实现。
- 使用 Bun 和锁文件，复用当前缓存。开发期间不改版本号。验证使用合成资料或已授权隔离环境。保留真实环境验收边界和未提交工作。不要提交账号资料、凭据、个人文件、运行目录或本机路径。

## 独立与集成界面

- 遵循[应用界面与集成约定](https://github.com/ax2/zicode-studio-desktop/blob/main/docs/studio-ui-contract.md)。两端的业务组件、样式和交互都在本仓维护。入口只装配外壳和 SDK 适配器。缺少能力时说明原因并保留用户输入。
- 共用 `ToolCenterApp`、`ToolLauncher`、快捷入口及结果呈现。核对筛选、收藏、参数、草稿和执行结果。插件安装、授权、Worker 和托盘由宿主提供。
- 可在应用内扩展。限定样式、快捷键、存储与监听范围，切换或卸载时清理资源。用同一组隔离样例核对宽窄布局、主题、关键流程、失败恢复和切回状态。PR 写明两端版本、证据和未验项。
