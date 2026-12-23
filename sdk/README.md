# 工具中心调试 SDK

本目录的共享控件从 [Studio SDK](https://github.com/ax2/zicode-studio-sdk) 的正式发布包按锁恢复，具体文件见[映射表](../studio-sdk.files.json)。本仓库只维护本地转接文件和调试样例。应用源码包不含本目录。

- `frontend/src/studio-tools` 由独立 SDK 提供四个入口。Vite 与 TypeScript 将 `@zicode/studio-sdk/tools` 及其子路径解析到此处，桌面构建按自己的版本锁恢复。
- 共享控件包括命令检索、收藏接口、结果展示、资源确认和保存界面。翻译索引组合公共标签和应用词条，资源输入与筛选类型转接到本仓库的实现。
- `public/native/plugins/directory-resource-runner.js` 明确拒绝原生文件操作。桌面端负责取得和撤销文件权限。这里不提供文件令牌、系统命令或持久化数据。

升级接口时先核对桌面 SDK 契约和适配器，在 SDK 仓库维护共享控件和声明，在本仓库验证转接文件。检查独立验证和桌面恢复后的类型检查、组件测试、翻译覆盖及构建结果。新增宿主能力须有桌面端的权限检查。
