# PairLint 0.1.0

[![PairLint checks](https://github.com/Guinelle/PairLint/actions/workflows/check.yml/badge.svg)](https://github.com/Guinelle/PairLint/actions/workflows/check.yml)

在训练前检查 DPO 偏好数据的格式、重复、偏好反转和训练集与验证集的交叉。离线工具会把有问题的行和可供对照的原始行一起列出来。只读输入文件，不上传数据，不自动删行。

## 先试一次

在完整的 Windows x64 发行包中双击 **PairLint.html**，选择「运行示例检查」。网页现场检查 11 条合成数据，得到 **4 条错误、4 条警告**。例如，训练集第 3 行把第 1 行中两个回答的优劣对调了。点选反转问题，定位到原文件核查。验证集第 1 行与训练集第 1 行完全重复，评估前应核实切分过程。

用自己的数据时，选择训练集，可选验证集，运行检查后可下载 JSON 报告。网页两份文件合计上限为 20 MiB。更大的文件用命令行。网页用本地浏览器处理文件，加载数据可能短暂占用界面线程。仓库内的 `viewer.html` 是报告查看器模板，完整网页由构建脚本生成。

### 命令行

在解压目录打开 PowerShell，先用通过样本，再试含有故意错误的样本。

~~~powershell
.\pairlint.exe check examples/clean.jsonl
.\pairlint.exe check examples/train.jsonl --eval examples/eval.jsonl --out audit.json
$LASTEXITCODE
~~~

第一条命令退出码为 0，第二条为 1。生成的 `audit.json` 对应 [示例报告](examples/report.json)。再次执行须换一个未使用的输出文件名。检查不会覆盖任何现有文件。

| 参数 | 作用 |
| --- | --- |
| `--eval FILE` | 在训练集之后检查验证集 |
| `--strict` | 发现警告也返回 1 |
| `--fail-on CODE` | 仅对指定的警告返回 1，可重复使用，不与 `--strict` 混用。错误始终返回 1 |
| `--limit N` | 最多保留前 N 条明细，默认 1000。0 仅保留汇总。统计与退出码不受影响 |
| `--json` | 标准输出使用 JSON，方便自动化 |
| `--out FILE` | 另外新建一份 JSON 报告 |

退出码 0 表示检查通过，普通模式允许警告。1 表示发现错误或命中指定的警告策略。2 表示用法、编码或读写失败，此时应先解决运行问题。

例如，评测可以有意复用同一问题，但不应泄漏完整的训练答案对。下列命令只对跨集合完全重复、偏好反转和所有错误中止流程，保留其他警告供复核。

~~~powershell
.\pairlint.exe check train.jsonl --eval eval.jsonl --fail-on CROSS_SPLIT_PAIR --fail-on REVERSED_PAIR --json
~~~

还可选择 `DUPLICATE_PAIR` 和 `SHARED_PROMPT`。策略按全量计数判断，即使 `--limit 0` 也生效，不改变报告内容。上游程序可以通过[标准输入](docs/pipes.md)提供 JSONL，已有结构化数据的 MoonBit 调用方可直接[传入偏好对](docs/typed-input.md)。

## 数据约定

每个 UTF-8 JSONL 非空行包含三个显式字符串字段，分别是提示、倾向的回答和不倾向的回答。额外字段不参与比较。示例只需占用一行。

~~~json
{"prompt":"二加二等于几？","chosen":"4","rejected":"3"}
~~~

这是 [TRL 偏好数据格式](https://huggingface.co/docs/trl/en/dataset_formats)的一个子集。对话消息数组、隐式提示、纯文本问答及单个 JSON 数组文件均不支持。检查器不判断回答事实是否正确，也不检测语义近似。JSON 解码后按原文精确比较，不合并空白，不做 Unicode 归一化。

每个非空行只报告一个优先级最高的问题。错误行不进入后续索引，有警告的行仍计入有效行。物理行号从 1 开始，跳过空行时不重新编号。报告中 `related` 指向可对照的集合和行号，无关联时为 `null`。`summary.truncated` 表示明细是否被截断。报告不含原始样本或输入路径，仍应审慎分享行号和统计信息。详见[八类规则及顺序](docs/contract.md)。

## 从源码构建

通过 [MoonBit 官方下载页](https://www.moonbitlang.com/download/)获取工具链。已验证 Windows x64、moon 0.1.20261218、moonc 1.0.0-rc3、Python 3.12 和 Node.js。MoonBit 代码依赖标准库，命令行使用其中的实验性异步文件 API。Python 用于生成网页与独立验证，Node.js 用于 JS 测试。已构建的离线网页和原生程序无需安装开发工具。

~~~powershell
moon build --target native --release
.\_build\native\release\build\cmd\pairlint\pairlint.exe check examples/clean.jsonl
moon build --target js --release
python tools/build_web.py
~~~

最后一步把编译好的 JS、模板、合成示例和许可信息写入 `_build/PairLint.html`。构建及验证均在源码根目录运行。示例、性能数据和独立测试见[验证说明](docs/validation.md)。

### 在 MoonBit 中使用核心库

仓库中的 [browser/browser.mbt](browser/browser.mbt) 演示了对 `pairlint/audit` 的调用。每次检查新建一个 `@audit.Audit()`，依次调用 `check.push(row, line=n)` 送入训练行，再用 `check.push(row, line=n, eval=true)` 送入验证行。`check.report()` 返回快照，`report.as_json()` 序列化，`report.failed(strict=true)` 可判断是否应中断训练流程。当前模块名供本地开发使用，尚未在 Mooncakes 发布。

核心使用完整字符串的三元组作为键，记录各集合首次出现的样本及训练提示位置。命令行逐行读文件，唯一提示及回答越多，索引占用越大。限制报告明细不能限制索引内存。先在小规模数据上验证格式和资源用量。

## 许可和来源

项目代码采用 [MIT 许可](LICENSE)。[licenses](licenses/) 收录所用 MoonBit 标准库和工具链的许可及鸣谢。演示数据为合成数据。实现和测试使用了 AI 辅助。
