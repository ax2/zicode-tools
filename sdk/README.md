# 工具中心调试 SDK

这里保存开发和测试所需的最小接口及部分桌面共享控件。基础代码取自 [Studio Desktop 6de3ed9](https://github.com/ax2/zicode-studio-desktop/tree/6de3ed9)，沿用根目录的 MIT 许可。独立调试和持续集成可离线解析这些接口，无需安装桌面端。此目录不进入应用源码包。

- `frontend/src/studio-tools` 与桌面的同名目录提供相同的四个入口。Vite 与 TypeScript 将 `@zicode/studio-sdk/tools` 及其子路径解析到此处，桌面构建使用自己的对应实现。
- 共享控件包括命令检索、收藏接口、结果展示、资源确认和保存界面。翻译索引组合公共标签和应用词条，资源输入与筛选类型转接到本仓库的实现。
- `public/native/plugins/directory-resource-runner.js` 明确拒绝原生文件操作。桌面端负责取得和撤销文件权限。这里不提供文件令牌、系统命令或持久化数据。

升级接口时先核对桌面 SDK 契约和适配器，按需同步共享控件和类型声明，保留本地转接文件。检查独立验证和桌面恢复后的类型检查、组件测试、翻译覆盖及构建结果。新增宿主能力须有桌面端的权限检查。
