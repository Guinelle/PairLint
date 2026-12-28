# 用标准输入检查 JSONL

把训练集路径或 `--eval` 的参数写成单个 `-`，就可以直接读取上游程序输出的 UTF-8 JSONL。每次只允许一个集合从标准输入读取。上游的进度、日志应写入标准错误，避免混入数据。

在解压目录中用 PowerShell 7 运行下列例子。

~~~powershell
Get-Content -Encoding utf8 -LiteralPath examples/clean.jsonl | .\pairlint.exe check - --json
Get-Content -Encoding utf8 -LiteralPath examples/eval.jsonl | .\pairlint.exe check examples/train.jsonl --eval - --out result.json
~~~

第一条命令应返回 0，报告显示 3 条有效样本。第二条命令会检查含故意错误的训练集，返回 1 并新建报告。再次执行前请换一个输出文件名。

标准输入按物理行编号。程序会先检查完整训练集，再检查验证集，最后输出报告。输入不符合 UTF-8 编码或两个集合都使用 `-` 时返回 2。若要读取文件名恰好是短横线的本地文件，请使用 `./-`。
