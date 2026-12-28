# 直接检查内存中的偏好对

从数据库、标注工具或其他解析器取得三个字符串后，可调用 `Audit::push_pair`，省去拼接与解析 JSON 的步骤。以下示例在已导入 `pairlint/audit` 的包中运行。

~~~moonbit
test "定位一条反转的标注" {
  let audit = @audit.Audit()
  audit.push_pair(prompt="2 + 2", chosen="4", rejected="3", line=18)
  audit.push_pair(prompt="2 + 2", chosen="3", rejected="4", line=7, eval=true)
  let issue = audit.report().issues[0]
  assert_eq(issue.code, "REVERSED_PAIR")
  assert_eq(issue.line, 7)
  assert_eq(issue.related.unwrap().line, 18)
}
~~~

先传入全部训练记录，再传入验证记录。每个集合各自从 1 开始编号。若输入没有文件行号，使用稳定的行序号即可。示例中验证集第 7 条和训练集第 18 条的偏好相反，需要人工核实。

- `push_pair` 每次计入一条记录。空白字段会报 `EMPTY_FIELD`，即使三个字段都为空。
- 仅 `push` 处理原始 JSON 行，负责跳过空行、拒绝重复键、检查字段类型等。已有字符串按原值比较，换行和首尾空格保留。
- 两种入口可在同一实例中混用，共享规则、索引、报告上限和计数。报告仅列出问题类型和位置，不输出原文。详见[检查约定](contract.md)。
