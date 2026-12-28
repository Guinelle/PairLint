# PairLint v1 · 检查约定

仅接受 UTF-8 JSONL 显式偏好对，字段 prompt、chosen、rejected 必须是字符串。
先逐行扫描 train，再扫描 eval。文件各自从 1 编号，空行不计样本但保留物理行号。
额外字段不参与比较，JSON 解码后逐字比较，保留大小写、标点和缩进。只读，不修改数据。

每个非空行只报一个主要问题，按下列优先级判断。错误行不入索引，警告行属于有效样本并参与后续比较。

|严重性|规则|条件|
|---|---|---|
|error|INVALID_JSON|JSON 无效、重复键或超过嵌套限制|
|error|INVALID_RECORD|非对象，缺字段，或必填字段非字符串|
|error|EMPTY_FIELD|必填值为空或仅有空白|
|error|IDENTICAL_ANSWERS|首选与次选原文相同|
|warning|DUPLICATE_PAIR|本集合已存在相同三元组|
|warning|CROSS_SPLIT_PAIR|另一个集合中存在相同三元组|
|warning|REVERSED_PAIR|同提示的两个答案偏好方向相反，可来自任一集合|
|warning|SHARED_PROMPT|训练集见过这个验证提示，但两份回答不构成同一对|

涉及关联时，引用符合当前规则的第一条有效记录。分歧可能来自不同标注人；共享提示也可能符合评估设计。
警告仅供复核。诊断不回显文件路径、行文本或回答内容。报告截断只影响可见明细，不能改变计数与退出码。
