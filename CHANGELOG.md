# 版本变化

## GitHub 开发版 · 2026-12-31

- 命令行新增 `pairlint verify REPORT.json`。网页导入复用同一份 MoonBit 校验逻辑，检查重复键、字段路径、关联行、计数和截断位置。`viewer.html` 仅用于预览，文件导入使用构建好的 `PairLint.html`。
- `check` 只显示部分明细时，文本报告也列出各规则的全量计数。
- 新增[可运行的库示例](examples/review/main.mbt)及四个后端的普通与发布构建测试。GitHub Actions 提供 Windows x64 程序、离线网页和源码。
- Mooncakes 0.2.0 的核心 API 和数据检查规则保持不变。

## 0.2.0 · 2026-12-29

- 核心包使用 Mooncakes 模块名 `Guinelle/pairlint`，默认导入名为 `@pairlint`。
- 同时支持显式对话提示和隐式共同历史。以完整的角色、正文和顺序区分对话。
- 新增 `INVALID_MESSAGE`、`INVALID_TURN` 和 `CONTEXT_MISMATCH`。命令行、网页和 JSON 报告都可定位消息字段。旧报告可在新版打开。
- 月兔库新增 `Audit::push_json`。`Issue` 新增可选的 `at` 字段。使用自定义解析器的调用者应允许新增规则，见[兼容性说明](docs/contract.md)。
- 拒绝带工具调用的消息。仅含 Unicode 空白的字段现在会被判空，可能影响旧数据的检查结果。
- 新增可交互的[多轮示例](examples/README.md)、双后端报告对照、离线界面测试、同一末轮问题下的[十万行验证](docs/validation.md)。

## 0.1.0 · 2026-12-28

[初始版本](https://github.com/Guinelle/PairLint/tree/430293e)支持三个字符串字段、八类诊断、关联行号、选择性中止、标准输入和离线网页。
