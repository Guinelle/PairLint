# 本地验证记录

2026-12-28，在 Windows x64 上用同一个 MoonBit 核心分别构建原生程序和浏览器版。以下为本地验证。远程构建和测试状态见 [GitHub Actions](https://github.com/Guinelle/PairLint/actions/workflows/check.yml)。

## 复现

持续集成在 Windows 与 Ubuntu 上分别检查原生 CLI 和 JavaScript 引擎。Ubuntu 任务还会启动无头 Chrome，在页面断网的条件下验证示例、导入、筛选和下载流程。各平台独立运行，便于识别路径或编码差异。

先在项目根目录运行以下命令。Python 独立对照与计时脚本都只需标准库，JS 相关测试还需 Node.js。

~~~powershell
moon fmt --check
moon check --target native --deny-warn
moon check --target js --deny-warn
moon test --target native
moon test --target js
moon build --target native --release
moon build --target js --release
python tools/build_web.py
$exe = "_build/native/release/build/cmd/pairlint/pairlint.exe"
python tools/oracle_test.py $exe
python tools/web_parity.py
python tools/bench.py $exe
moon package --list
~~~

- 核心在 native、JS 两个后端各通过同一组 10 个测试，包括直接传入结构化偏好对及两种输入的一致性。
- 原生程序通过 69 项测试。覆盖固定样本、随机批次、中文及带空格的路径、管道输入、输入保护、报告截断、严格模式、按警告类型拦截、编码错误、退出码等。
- JS 适配层与独立 Python 参考实现做 46 组固定输入、24 组固定种子随机输入的对照。参考实现逐行回看记录，避免复用核心的哈希索引逻辑。两端结果相同。不同测试之间复用了样本，不合并计数。
- 浏览器另测 1280 和 390 像素宽度。在装有 Python Playwright 及 Chrome 的环境，可运行下方命令，测试示例、文件选择、筛选与报告下载。窄视口属于桌面浏览器模拟。
- `moon package --list` 仅预览打包文件。发布到 Mooncakes 前应确认命名空间并核对许可。

~~~powershell
python tools/ui_test.py --browser "C:\Program Files\Google\Chrome\Application\chrome.exe" --screens ../screens
~~~

## 性能如何解读

[原始数据](benchmark-windows.json)来自 90,000 条训练样本与 10,000 条验证样本，共 10,198,361 字节。三轮都检查了完整警告列表与关联行号，包括 1,000 条集合内重复、1,000 条跨集合重复、2,000 条偏好反转和 1,000 条共享提示。

| 测量项 | 本机结果 |
| --- | --- |
| 三轮耗时 | 0.552、0.562、0.613 秒 |
| 中位吞吐量 | 177,923 行/秒 |
| 子进程峰值工作集的中位数 | 52.34 MiB |

计时含启动进程、读文件、检查、输出 5,000 条 JSON 明细，排除生成样本与 Python 校验。无预热，未清空系统文件缓存。短合成样本很少代表真实长回答、多轮对话或大型语料。换机器或样本长度后须重新测量。网页的 20 MiB 上限不适用于命令行。
