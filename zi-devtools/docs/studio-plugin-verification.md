# 原生工具与 Studio 插件的验证

[合仓后接续 #43](https://github.com/ax2/zicode-tools/issues/43) · [仓库开发说明](../../docs/UNIFIED.md) · [工具目录](tools.md)

## 源码与状态

- 从本目录的上一级运行 Cargo、Python 和 Node 命令。版本与功能范围由 `docs/tools.json` 管理。变更后运行 `python scripts/sync_tools.py`，再以 `--check` 校验生成结果。
- `docs/studio-plugin-migration.json` 中的 `sourcePlugins` 标识仓内源码模板。以包 ID、包版本和操作 ID 联合查找实现，另存来源工具版本。已有候选收据及宿主验收范围分别保留。源码模板可构建不代表已安装或已授权。
- 表格解析、合并与转换复用 `zi-table-core`，数据质量和二维码由 `zi-data-core` 提供。文件比较适配器使用 `zi-json-compare-file-wasi` 的精确比较与有界输出。两种时区包共享 `zi-time-zone-core`，分别保留各自的输入协议。
- Windows 的 HTTP 工具可从 cURL 命令生成本地草稿。先检查预览，再创建标签页。导入不执行 shell、不读取外部文件、不自动发送。查询参数和正文可能含敏感信息，使用合成样例验证。

## 回归入口

运行 `cargo test --workspace --locked`、`python -m unittest discover -s scripts/tests -p test_source_plugins.py` 和 `node plugins/timezone/tests/view.test.cjs`。CI 还检查 Markdown、图片元数据描述和 WASI 目标。

以 JSON 文件对比为例，在隔离目录运行下列 PowerShell 命令。环境变量 `ZICODE_TEST_WORKER_EXE` 指向 Studio 桌面程序，样例使用本地合成数据。

```powershell
cargo build --locked -p zi-json-compare-file-wasi
cargo build --locked -p zi-json-compare-file-wasi --profile plugin --target wasm32-wasip1
python scripts/verify_json_file_compare.py --worker "$env:ZICODE_TEST_WORKER_EXE" --native target/debug/zi-json-compare-file-wasi.exe --module target/wasm32-wasip1/plugin/zi-json-compare-file-wasi.wasm --output target/json-file-parity.json
```

其余可复用入口包括 `verify_regex_resource.py` 的替换测试、`verify_uuid_vectors.py` 的固定向量和 `verify_finite_tools.py` 的进制、颜色与 CIDR 测试。后两项需要相应的原生程序、样例或冻结候选。

`package_*.py` 用于准备未签名候选。部分版本迭代需要上一版冻结包、指定的工具链产物或与当前模块摘要匹配的真实验证记录。缺少这些材料时保留缺口，不用其他版本代替。冻结包和收据保留在源码之外。签名、升级、历史授权与正式发布另行验收。
