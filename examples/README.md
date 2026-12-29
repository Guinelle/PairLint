# 合成样本与预期结果

## 多轮对话

同时检查 [chat-train.jsonl](chat-train.jsonl) 和 [chat-eval.jsonl](chat-eval.jsonl)。应得到 [chat-report.json](chat-report.json)，退出码 1。共 8 条，6 条有效，2 条错误和 3 条警告。有效行包含有警告的行。

| 位置 | 预期检查结果 | 可回查的依据 |
| --- | --- | --- |
| 训练 1 和 2 | 通过 | 两行末轮问题相同，巴黎和布鲁塞尔的历史不同 |
| 训练 3 | REVERSED_PAIR | 与训练 1 对话历史相同，回答顺序相反 |
| 训练 4 | INVALID_MESSAGE | `prompt[1].content` 缺失 |
| 训练 5 | 通过 | 两段对话含相同的用户问题和不同的最终回复 |
| 验证 1 | CROSS_SPLIT_PAIR | 改用完整对话写法后仍匹配训练 1 的偏好对 |
| 验证 2 | SHARED_PROMPT | 与训练 2 共用完整历史，候选回答内容不同 |
| 验证 3 | CONTEXT_MISMATCH | `rejected[1]` 与首选侧的城市不同 |

## 纯文本

[train.jsonl](train.jsonl) 有 8 行，故意包含 4 条错误和 2 条警告。[eval.jsonl](eval.jsonl) 有 3 行，另有 2 条警告。合并检查时八类基础规则各命中一次，结果见 [report.json](report.json)，退出码 1。[clean.jsonl](clean.jsonl) 是一组无错误和警告的独立样本，退出码 0。

在源码根目录构建两个后端后，运行 `python tools/check_samples.py` 即可复查两组报告。所有样本仅用于测试。
