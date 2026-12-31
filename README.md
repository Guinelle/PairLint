# PairLint

[English](README.en.md) · [版本变化](CHANGELOG.md) · [验证记录](docs/validation.md) · [Mooncakes 核心库 0.2.0](https://mooncakes.io/docs/Guinelle/pairlint)

[![PairLint checks](https://github.com/Guinelle/PairLint/actions/workflows/check.yml/badge.svg)](https://github.com/Guinelle/PairLint/actions/workflows/check.yml)

PairLint 用 MoonBit 检查 DPO 训练数据。把 JSONL 交给命令行、离线网页或库，可以找出格式错误、重复样本、偏好反转和训练集与验证集的重叠，并回查两端行号。工具只读输入文件，检查过程不需要联网。

## 从源码跑第一个示例

安装 [MoonBit](https://www.moonbitlang.com/download/)（`moonc` 1.0.0-rc3 或更高）。[下载源码](https://github.com/Guinelle/PairLint/archive/refs/heads/main.zip)并解压，在包含 `moon.mod` 的目录运行下面的命令。无需训练数据或 Python。

~~~sh
moon run examples/review --target native
~~~

~~~text
REVERSED_PAIR  eval:7  <->  train:18
errors=0 warnings=1
Review before training
~~~

[示例代码](examples/review/main.mbt)把训练集中的巴黎对话与两条验证对话比对。验证集第 6 行问布鲁塞尔，末轮问题相同也不报警。第 7 行改用完整对话格式，反转了训练集第 18 行的偏好。示例展示如何提醒复核，程序正常退出。安装 Node.js 后也可将 `native` 换成 `js`。

检查真实文件时，第一条命令扫描 3 条正常记录，第二条命令验证已有报告的结构，两者都应返回 0。

~~~sh
moon run cmd/pairlint --target native -- check examples/clean.jsonl --strict
moon run cmd/pairlint --target native -- verify examples/chat-report.json
~~~

## 使用离线网页和 Windows 命令行

打开 [GitHub Actions 主分支](https://github.com/Guinelle/PairLint/actions/workflows/check.yml?query=branch%3Amain)，选择最近一次成功的 push，在页面底部的 Artifacts 下载 `PairLint-windows-x64`。下载需要登录 GitHub，构建包保留 30 天。也可以按下文从源码构建。

解压后，双击 **PairLint.html**，点击「多轮对话示例」。8 条合成样本会产生 **2 条错误和 3 条警告**。

- 训练集第 1、2 行都问「这座城市在哪个国家？」。前文分别提到巴黎和布鲁塞尔，答案顺序相反也不会报警。
- 第 3 行用另一种格式重复了巴黎的对话，但把两个答案的优劣标反。选中 `REVERSED_PAIR` 可以回查第 1 行。
- 第 4 行缺少一条消息的正文。`INVALID_MESSAGE` 指向 `prompt[1].content`，即第二条消息的正文字段。

另一个「纯文本示例」有 11 条数据，产生 4 条错误和 4 条警告。[逐行解读](examples/README.md)列出了两组示例的预期结果。

用自己的数据时，选择训练集，可选验证集，运行检查后可下载 JSON 报告。网页两份文件合计上限为 20 MiB。更大的文件用命令行。网页用本地浏览器处理文件，加载数据可能短暂占用界面线程。仓库内的 `viewer.html` 仅供预览内置报告。检查或导入文件请使用构建后的 `PairLint.html`。

### 命令行

在解压目录打开 PowerShell，先用通过样本，再试含有故意错误的样本。

~~~powershell
.\pairlint.exe check examples/clean.jsonl
.\pairlint.exe check examples/chat-train.jsonl --eval examples/chat-eval.jsonl --out audit.json
$LASTEXITCODE
~~~

第一条命令退出码为 0，第二条为 1。生成的 `audit.json` 对应 [示例报告](examples/chat-report.json)。再次执行须换一个未使用的输出文件名。检查不会覆盖任何现有文件。

| 参数 | 作用 |
| --- | --- |
| `--eval FILE` | 在训练集之后检查验证集 |
| `--strict` | 发现警告也返回 1 |
| `--fail-on CODE` | 仅对指定的警告返回 1，可重复使用，不与 `--strict` 混用。错误始终返回 1 |
| `--limit N` | 最多保留前 N 条明细，默认 1000。0 仅保留汇总。明细被截断时，文本模式也列出每条命中规则的总数 |
| `--json` | 标准输出使用 JSON，方便自动化 |
| `--out FILE` | 另外新建一份 JSON 报告 |

退出码 0 表示检查通过，普通模式允许警告。1 表示发现错误或命中指定的警告策略。2 表示用法、编码或读写失败，此时应先解决运行问题。

例如，评测可以有意复用同一问题，但不应泄漏完整的训练答案对。下列命令只对跨集合完全重复、偏好反转和所有错误中止流程，保留其他警告供复核。

~~~powershell
.\pairlint.exe check train.jsonl --eval eval.jsonl --fail-on CROSS_SPLIT_PAIR --fail-on REVERSED_PAIR --json
~~~

还可选择 `DUPLICATE_PAIR` 和 `SHARED_PROMPT`。策略按全量计数判断，即使 `--limit 0` 也生效，不改变报告内容。上游程序可以通过[标准输入](docs/pipes.md)提供 JSONL，已有结构化数据的 MoonBit 调用方可直接[传入偏好对](docs/typed-input.md)。

### 复核别人发来的报告

在没有原始数据的机器上运行 `pairlint verify report.json`，或在离线网页选择「导入已有报告」。两者都用 [MoonBit 报告校验器](internal/report/verify.mbt)读取不超过 64 MiB 的 UTF-8 报告。`verify` 返回 0 表示报告结构和计数通过检查，1 表示内容不一致，2 表示用法、文件大小、读写或编码有问题。即使 `check` 发现数据错误，它生成的正常报告仍应通过 `verify`。报告本身无法证明原始数据的真实性。

## 数据约定

使用 UTF-8 JSONL，每个非空行一条记录。支持 [TRL 偏好数据格式](https://huggingface.co/docs/trl/en/dataset_formats)中的以下三种文本结构。

~~~jsonl
{"prompt":"二加二？","chosen":"4","rejected":"3"}
{"prompt":[{"role":"user","content":"二加二？"}],"chosen":[{"role":"assistant","content":"4"}],"rejected":[{"role":"assistant","content":"3"}]}
{"chosen":[{"role":"user","content":"二加二？"},{"role":"assistant","content":"4"}],"rejected":[{"role":"user","content":"二加二？"},{"role":"assistant","content":"3"}]}
~~~

第一行是纯字符串。第二行用 `prompt` 存对话，第三行把共同历史写在两边，省略 `prompt`。第二、三行代表相同对话，会检出重复。第一行独立比较。对话可有一条开头的 `system`，之后 `user` 与 `assistant` 轮流发言，两个候选各自只含一条最终回复。详见[多轮样本](examples/chat-train.jsonl)。

只比较解码后的正文与角色顺序，保留空白和大小写，忽略来源等额外元数据。不做 Unicode 归一化、语义去重或事实核查。对含工具调用的消息报告 `INVALID_MESSAGE`。不支持多模态内容、分叉后多轮回复或单个 JSON 数组文件。

每个非空行只报告一个优先级最高的问题。错误行不进入后续索引，有警告的行仍计入有效行。物理行号从 1 开始，跳过空行时不重新编号。报告中 `related` 指向可对照的集合和行号，无关联时为 `null`。`summary.truncated` 表示明细是否被截断。报告不含原始样本或输入路径，仍应审慎分享行号和统计信息。消息下标从 0 开始，详见[十一类规则及顺序](docs/contract.md)。

## 从源码构建

[数据检查](audit.mbt)、[对话解析](chat.mbt)、[报告校验](internal/report/)、[原生命令行](cmd/pairlint/)和[浏览器接口](browser/)均用 MoonBit 实现。已验证 Windows x64、moon 0.1.20261218、moonc 1.0.0-rc3、Python 3.12 和 Node.js。MoonBit 代码依赖标准库，命令行使用其中的实验性异步文件 API。Python 用于生成网页与独立验证，Node.js 用于 JS 测试。已构建的离线网页和原生程序无需安装开发工具。

~~~powershell
moon build --target native --release
.\_build\native\release\build\cmd\pairlint\pairlint.exe check examples/clean.jsonl
moon build --target js --release
python tools/build_web.py
~~~

最后一步把编译好的 JS、模板、合成示例和许可信息写入 `_build/PairLint.html`。构建及验证均在源码根目录运行。示例、性能数据和独立测试见[验证说明](docs/validation.md)。

### 在 MoonBit 中使用核心库

在已有的 MoonBit 项目根目录运行 `moon add Guinelle/pairlint@0.2.0`。Mooncakes 的 0.2.0 提供下列公共 API。新增的 `verify` 子命令和网页导入改进随 GitHub 源码及构建包提供。下面的示例仅在测试中调用这个库，因此在调用方的 `moon.pkg` 中加入测试依赖。要在业务代码中使用，请将 `"Guinelle/pairlint"` 加入常规 `import` 块。

~~~moonbit
import {
  "Guinelle/pairlint",
} for "test"
~~~

下面的例子检查两条偏好相反的记录。可以将它保存为测试文件 `pairlint_test.mbt`，运行 `moon test`。

~~~moonbit
test "look up the original training line" {
  let check = @pairlint.Audit()
  check.push_pair(prompt="2 + 2", chosen="4", rejected="3", line=18)
  check.push_pair(prompt="2 + 2", chosen="3", rejected="4", line=7, eval=true)
  let finding = check.report().issues[0]
  assert_eq(finding.code, "REVERSED_PAIR")
  assert_eq(finding.related.unwrap().line, 18)
}
~~~

每次检查都新建一个 `@pairlint.Audit()`。输入原始 JSONL 时，依次调用 `check.push(row, line=n)` 送入训练行，再用 `check.push(row, line=n, eval=true)` 送入验证行。`check.report()` 返回快照，`report.as_json()` 序列化，`report.failed(strict=true)` 可判断是否应中断训练流程。另见 [浏览器适配层](browser/browser.mbt) 和 [库用法](docs/typed-input.md)。

已解析为 MoonBit `Json` 的对象可以用 `check.push_json(value, line=n)` 直接送入。核心使用完整提示和两个回答作为索引键。对话提示保存按顺序排列的角色与正文。命令行逐行读文件，唯一提示及回答越多，索引占用越大。限制报告明细不能限制索引内存。先在小规模数据上验证格式和资源用量。

## 许可和来源

项目代码采用 [MIT 许可](LICENSE)。[licenses](licenses/) 收录所用 MoonBit 标准库和工具链的许可及鸣谢。演示数据为合成数据。实现和测试使用了 AI 辅助。
