# UUID v4

Studio工具页搜索“UUID”，打开“生成 UUID v4”后点击执行。无需填写参数。结果为小写带连字符的UUIDv4，可使用Studio已有结果复制/选择功能。打开工具不会自动生成；每次主动执行使用新的安全随机数据。UUID是标识符，不声明绝对无碰撞或随机性认证。

原生与WASI共用zi-uuid-core：使用getrandom填充16字节，uuid::Builder设置版本/variant位。原生使用系统随机源，WASI使用random_get；当前Studio默认安全RNG每上下文随机初始化。无固定种子、时间戳/计数器或随机源失败回退。不接受种子、数量、字节等输入字段，失败返回INTERNAL_ERROR而不生成结果。

原5秒/10M fuel/64MiB预算不变，请求48KiB、结果1024字节。包内仅生产生成器；固定字节向量验收example不打包。没有文件/网络/进程/持久状态、模型调用或任务创建；可选Pi注册须另授权。unsigned本机候选，不发布。其他平台和正式签名另记，不能替代当前Windows验收。
