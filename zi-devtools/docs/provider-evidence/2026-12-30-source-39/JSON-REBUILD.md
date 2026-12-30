# JSON Object 0.1.1 candidate-04

[工具中心 #39](https://github.com/ax2/zicode-tools/issues/39) 的新构建基线。候选未签名，未发布。包版本保持 0.1.1，两个对象操作的源工具版本按本次提交的目录同步为 json@1.3.1。已有的候选和 1.3.0 映射保持原状。新候选不能作为已安装 0.1.1 的同版本升级。

## 构建输入

旧版 candidate06 的 17 个输入中仍有 4 项无法按原收据找回，分别为 Cargo.toml、Cargo.lock、scripts/package_json_object_plugin.py 和 docs/tools.json。补查两个本地 Git 对象库中的 6,895 个不同文件对象及工作树和保留目录中的 1,681 份同名文件，未命中这些摘要。此结论仅覆盖本机已取得的材料。[旧版记录](json-object-0.1.0-candidate06.json) 继续保留。

从本地 Git 提交 `eee0821de375c71f37520fbd7e42556ae8d01272` 构建。该提交已包含打包逻辑与工具版本同步。候选的 catalog.json 记录完整提交号，改用其他提交会改变交付摘要。构建需保留 Git 元数据。

- Windows x64，Rust 1.99.1（58cf8f9c3），x86_64-pc-windows-msvc 和 wasm32-wasip1，Cargo.lock 锁定依赖，plugin 配置。已准备好依赖缓存，Cargo 全程离线。
- Python 3.12，Node 22.20.0，Wasmtime Python 36.0.0 及官方 Windows C API 36.0.2。引擎由 bootstrap_diagnostics_engine.py 按固定摘要核验。原始运行耗时、PID、引擎文件路径留在本机 target 中。候选保留输入输出摘要、预算结果、引擎摘要与诊断状态。
- 使用两个干净检出，分别构建原生适配器和 WASM。独立编译目录不复用编译产物。本次结论限于同一台 Windows 主机及上述工具链。

## 重跑

在两个干净检出中各自进入 zi-devtools。先确认已缓存锁定依赖。引擎引导脚本需要网络，仅下载校验依赖。候选与证明均在忽略目录中生成，原有输出不覆盖。

```powershell
git rev-parse HEAD
git status --porcelain
python -B scripts/bootstrap_diagnostics_engine.py --cache-dir target/engine --provenance target/engine.json
$env:PYTHONPATH = (Resolve-Path target/engine).Path
python -B scripts/build_json_candidate.py --engine-provenance target/engine.json --candidate 04
$Candidate = "release/plugin-candidates/json-object-0.1.1-candidate-04"
Get-FileHash -Algorithm SHA256 -LiteralPath "$Candidate-verification.json"
python -B "$Candidate/verification/verify_json_object_wasi.py" --output target/replay.json
```

对比两个输出目录的完整相对路径集合和每个文件的原始字节，分别核对包外收据、适配器、WASM。若要对候选执行[签发前检查](PUBLISHER.md)，请在含该检查的后续提交运行，输入指向冻结的 candidate-04 目录和相邻收据。保留原始测量记录，避免把去除运行耗时的报告解读为实际启动耗时。

## 结果与限制

[构建回执](json-object-0.1.1-candidate-04.json) 记录双构建结果。每轮各 10 个原生与 WASI 逐字节对照、10 个燃料与内存预算样例、10 个独立进程冷启动样例通过。两次构建的 39 个候选文件、原生程序、WASM 和外部收据逐字节一致。两轮均通过 Studio 严格目录校验。

Windows Studio Worker 通过 8 个可由结构化请求表达的样例。重复键和 49,153 字节纯空格请求依赖原始字节，仅在原生和 WASI 直接执行中验证。后者以统一 level 9 压缩会变为 65 字节，触发 Host 限制。[Studio #26](https://github.com/ax2/zicode-studio-desktop/issues/26) 的独立补丁对该条目使用 STORE，预检后 39 个文件原始字节一致。尚未完成宿主主线合入、正式签名安装或正式身份升级。
