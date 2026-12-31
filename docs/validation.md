# 复现与验证

2026 年 12 月 31 日在 Windows x64 上验证仓库版，使用 moonc 1.0.0-rc3。Windows 和 Ubuntu 的远程记录见 [GitHub Actions](https://github.com/Guinelle/PairLint/actions/workflows/check.yml)。库与报告校验在 native、JS、Wasm、Wasm GC 上运行，命令行面向 native，离线网页使用 JS。Ubuntu 任务还会用断网的 Chrome 页面运行交互测试。

## 从源码复现

在项目根目录执行。除网页交互测试外，Python 脚本只使用标准库。JS 相关测试还需要 Node.js。

~~~powershell
moon version --all
moon fmt --check
moon check --target native --deny-warn
moon check --target js --deny-warn
moon test --target all
moon test --target all --release
moon run examples/review --target native
moon run examples/review --target js
moon build --target native --release
moon build --target js --release
python tools/build_web.py
$exe = "_build/native/release/build/cmd/pairlint/pairlint.exe"
python tools/oracle_test.py $exe
python tools/web_parity.py
python tools/check_samples.py
& $exe verify examples/chat-report.json
moon package --list
~~~

| 验证 | 本地结果 |
| --- | --- |
| MoonBit 测试 | 四个后端的普通构建和发布构建各通过 35 项，含 20 项数据检查、14 项报告校验和 1 项库示例测试 |
| 原生程序 | 108 项通过，包括保存报告校验、输入保护、路径、管道、编码、报告截断、退出码、选择性拦截和随机样本 |
| JS 引擎 | 80 组固定样本、24 批固定种子随机样本与逐条回看的 Python 参考实现一致 |
| 公开示例 | 两个后端与两份已保存的示例报告一致，检查 CLI 字段路径、仅汇总模式及无错误样本 |
| 网页 | Chrome 断网环境下以 1280 和 390 像素宽度分别验证示例、文件导入、筛选、路径、异常报告拒绝和导出 |
| 模块 | `moon package --list` 核对 Guinelle/pairlint 的本地打包清单，另在独立项目安装注册表的 0.2.0，原生和 JS 各通过 4 项，包括 README、结构化输入文档和 review 示例 |

[报告往返测试](../internal/report/roundtrip_test.mbt)穷举四类输入组成的 256 种四行序列，依次移动训练集与验证集的分界，核对每一种明细截断长度。各组测试复用部分样本，不能将测试数相加。窄视口是桌面浏览器模拟。若已安装 Python Playwright 和 Chrome，可另运行以下命令。

~~~powershell
python tools/ui_test.py --browser "C:\Program Files\Google\Chrome\Application\chrome.exe" --screens ../screens
~~~

## 10 万条样本的压力测试

~~~powershell
python tools/bench.py $exe
python tools/bench.py $exe --chat
~~~

两组各含 90,000 条训练记录与 10,000 条验证记录，每轮均校验全部警告的类型、集合和两端行号。预期 1,000 条集合内重复、1,000 条跨集重复、2,000 条偏好反转和 1,000 条共享提示，无错误。对话版训练集用显式提示，验证集用完整对话，所有提示最后一轮都是「结果是多少？」。只比较最后一轮会产生大量误报。

| 输入及原始结果 | 字节数 | 三轮耗时（秒） | 中位吞吐量（行/秒） | 子进程峰值工作集的中位数 |
| --- | ---: | --- | ---: | ---: |
| [纯文本](benchmark-text-windows.json) | 10,198,361 | 0.649、0.688、0.654 | 152,916 | 54.95 MiB |
| [多轮对话](benchmark-chat-windows.json) | 36,190,361 | 1.681、1.701、1.525 | 59,504 | 107.71 MiB |

计时包括进程启动、文件读取、检查和 5,000 条明细的 JSON 输出，排除样本生成与 Python 验证。无预热，未清空系统文件缓存。短合成语料的本机结果只供复现，受硬件、系统负载和文本长度影响。网页的 20 MiB 上限不适用于命令行。[0.1.0 的历史记录](benchmark-windows.json)保留供查阅。
