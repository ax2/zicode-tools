# 工具中心开发计划

[实时 Issue](https://github.com/ax2/zicode-tools/issues) · [开放 PR](https://github.com/ax2/zicode-tools/pulls) · [仓库里程碑](https://github.com/ax2/zicode-tools/milestones) · [Project #4](https://github.com/users/ax2/projects/4) · [跨机交接](HANDOFF.md)

本仓负责工具目录、搜索、分类、收藏、最近使用、快捷入口、参数、结果与草稿。本仓同时维护 [ZiDevTools 原生应用、目录与插件包](UNIFIED.md)。桌面维护插件生命周期、权限、原生执行和持久化。

## 开发顺序

1. **目录与入口**　保持统一工具入口，按需读取详情。用大量目录项复核搜索、分类、收藏、最近使用与键盘操作。
2. **执行与结果**　核对输入校验、结果传递、取消、超时、错误和重开。涉及文件或持久化的动作必须经过宿主授权及用户确认。
3. **全量兼容跟踪**　逐工具核对版本、权限、输入输出和实际运行情况。未接入项保留原因、所需接口、可用替代及恢复条件。Compare 样例只作局部验证。

## 工作清单

[合仓 #41](https://github.com/ax2/zicode-tools/issues/41) 统一开发与排期。[P1 兼容性 #39](https://github.com/ax2/zicode-tools/issues/39) 继续跟踪原始签名包、旧授权和宿主验收。接手时先查看[按最近更新排序的开放事项](https://github.com/ax2/zicode-tools/issues?q=is%3Aissue+is%3Aopen+sort%3Aupdated-desc)。保留每项的验收要求、原始评论和 GitHub 依赖。

工具目录中的实现状态与 Studio 验收状态分开记录。开展具体改动前先查重，在本仓登记并加入 Project #4。

## 与桌面的边界

按本仓的编号里程碑和实际验收排期。旧里程碑即使与桌面同名也仅用于追溯本仓计划。独立应用和 SDK 自行发布，桌面只集成 GitHub 最新稳定源包。草稿、工作分支和未发布的主线提交留在各自仓库。

- [桌面 #26 · ZiDevTools 全工具接入](https://github.com/ax2/zicode-studio-desktop/issues/26)
- [桌面 #1226 · 两表合并的大文件输入与输出](https://github.com/ax2/zicode-studio-desktop/issues/1226)
- [桌面 #803 · 按需应用与历史资料保留](https://github.com/ax2/zicode-studio-desktop/issues/803)
