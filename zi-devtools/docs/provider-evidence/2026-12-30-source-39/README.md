# 工具中心 #39 的时区与 JSON 来源核对

关联 [工具中心 #39](https://github.com/ax2/zicode-tools/issues/39) 和 [Studio #26](https://github.com/ax2/zicode-studio-desktop/issues/26)。本目录只保存核验记录。没有签发正式插件、改写冻结目录、调整版本或发布。

## time-zone 两版均来自 0.1.2

| 包版本 | 原候选 | 来源提交 | Worker 核验 |
| --- | --- | --- | --- |
| 0.1.0 | [candidate-01](https://github.com/ax2/zicode-studio-desktop/tree/4ce74fa/tests/fixtures/devtools-windows-file-tools/time-zone-0.1.0-candidate-01) | [a699b65](https://github.com/ax2/zicode-tools/blob/a699b65e10d602e3dc02b2041df0f14b29eea2ca/docs/tools.json) | [45/45](time-zone-0.1.0-candidate-01-source-01.json) |
| 0.2.0 | [candidate-03](https://github.com/ax2/zicode-studio-desktop/tree/4ce74fa/tests/fixtures/devtools-windows-file-tools/time-zone-0.2.0-candidate-03) | [de84fe7](https://github.com/ax2/zicode-tools/blob/de84fe7af82c687ac30596257a9975954625cf55/docs/tools.json) | [45/45](time-zone-0.2.0-candidate-03-source-01.json) |

两个来源提交的 docs/tools.json 摘要一致。两版都使用 a699b65 的 WASM，摘要为 `bc172f6ae3835dec7180882ab13f0ffa719541b5e47626a051526f35deab28e0`。对每版复制后仅改 catalog.json，在换算能力和存在的工作台入口写入 `sourceVersion: 0.1.2`。两份新收据均记录原收据摘要，外部来源检查和 Studio 严格目录校验均通过。只有换算能力产生 Worker 结果，工作台入口不单独映射为能力。

当前目录将 time-zone 标为 0.1.3。用其原生实现和旧 WASM 对照，每版 43/45，通过历史版本对照后确认差异集中在 historical-second-offset 和 extended-native-calendar-low。不要把 0.1.3 写进旧候选，也不要将 time-zone 与 timezone 合并。未来打包由当前工具目录提供版本。

### 重跑

从上表对应目录取得冻结候选及相邻的 `-verification.json` 原收据。以原始字节交付，不要转换换行。进入 zi-devtools，以下参数分别为输入目录、输入收据与新的输出目录。输出目录的父目录需存在。脚本只接受已核准的两份收据，拒绝覆盖。生成物留在仓库外。

```powershell
python -B scripts/time_zone_catalog.py $Candidate $Receipt $NewCandidate
python -B scripts/provider_provenance.py $NewCandidate "$NewCandidate-verification.json" $Evidence
python -B -m unittest discover -s scripts -p test_provider_provenance.py
```

在 Studio 使用 `node scripts/verify-devtools-package.mjs` 检查新目录和新收据。历史对照使用 a699b65 的 Cargo.lock 构建 zi-time-zone-wasi 原生程序，并用同一提交的 scripts/verify_time_zone_plugin.py 比较该程序和实际 Windows Studio Worker。两版都要传入各自修订后的 runtime/tools.wasm。Worker 对照不能代替签名安装、界面或正式发布者升级验收。

## JSON 0.1.0 candidate06 的构建来源

[供方原收据](https://github.com/ax2/zicode-studio-desktop/blob/4ce74fa/tests/fixtures/devtools-json-object-candidate06.verification.json) 记录基线 65f9aa6 且 dirty 为 true。核对原仓历史、并仓历史、保留工作树与冻结包，详见 [17 项摘要](json-object-0.1.0-candidate06.json)。

- 基线提交仅有 1 项完全匹配。跨来源找到 12 项原始字节，另有 1 项目录模板将 source.revision 恢复为构建占位符后与收据摘要相符。两种计数范围重叠。
- 缺少当时的根 Cargo.toml、Cargo.lock、scripts/package_json_object_plugin.py 和 docs/tools.json。candidate07 的 37 个交付文件相同，但后两份来源摘要不同。不能将 07 的来源或现有工作区当作 06 的完整构建输入。
- 原包 37 项文件逐字节核对，218,589 字节 WASM 与功能、fuel 和冷启动三份历史证明中的摘要一致。重新执行 10 个 WASI 样例均与期望字节匹配。本次没有重建当时的原生程序或重跑 fuel 和冷启动证明。
- **结论**　可以确认旧包内容和声明的 json@1.3.0 操作身份。尚不能从已提交源码复现 candidate06，禁止据此追认正式历史签名。若四份原始输入找回，逐项匹配后再重建。否则从干净提交生成下一候选并保留独立收据，明确其为新的构建。
