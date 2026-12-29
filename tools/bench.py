"""Run three end-to-end checks of 100,000 synthetic DPO rows. Python 3.10+.

The files are generated once before timing. Each elapsed time includes launching
the CLI, reading both files, checking and collecting its full JSON on stdout.
Python validation and memory reporting are outside that interval. No warm-up
run or filesystem cache flush is performed. Only the child process is measured.
"""

import argparse
import json
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if sys.platform == "win32":
    import ctypes as ct
    from ctypes import wintypes as wt

    class ProcessMemoryCounters(ct.Structure):
        _fields_ = [
            ("cb", wt.DWORD),
            ("PageFaultCount", wt.DWORD),
            ("PeakWorkingSetSize", ct.c_size_t),
            ("WorkingSetSize", ct.c_size_t),
            ("QuotaPeakPagedPoolUsage", ct.c_size_t),
            ("QuotaPagedPoolUsage", ct.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ct.c_size_t),
            ("QuotaNonPagedPoolUsage", ct.c_size_t),
            ("PagefileUsage", ct.c_size_t),
            ("PeakPagefileUsage", ct.c_size_t),
        ]

    kernel = ct.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    kernel.OpenProcess.restype = wt.HANDLE
    kernel.K32GetProcessMemoryInfo.argtypes = [
        wt.HANDLE, ct.POINTER(ProcessMemoryCounters), wt.DWORD,
    ]
    kernel.K32GetProcessMemoryInfo.restype = wt.BOOL
    kernel.CloseHandle.argtypes = [wt.HANDLE]
    kernel.CloseHandle.restype = wt.BOOL


def peak_bytes(pid):
    if sys.platform != "win32":
        return None
    # The Popen context still owns the process handle, so the process object
    # (including the kernel's lifetime peak) survives completion of the child.
    query_limited_information = 0x1000
    handle = kernel.OpenProcess(query_limited_information, False, pid)
    if not handle:
        raise ct.WinError(ct.get_last_error())
    try:
        info = ProcessMemoryCounters()
        info.cb = ct.sizeof(info)
        if not kernel.K32GetProcessMemoryInfo(handle, ct.byref(info), info.cb):
            raise ct.WinError(ct.get_last_error())
        if not info.PeakWorkingSetSize:
            raise RuntimeError("Windows did not report a peak working set")
        return info.PeakWorkingSetSize
    finally:
        kernel.CloseHandle(handle)


def sample(i, *, reverse=False, alternative=False, chat=False, implicit=False):
    if i % 2:
        prompt = f"What is {i} + 1?"
        answer = "The result is {}."
    else:
        prompt = f"计算 {i} 加 1 的结果。"
        answer = "结果是 {}。"
    a = answer.format(i + 1)
    b = answer.format(i + (3 if alternative else 2))
    if reverse:
        a, b = b, a
    obj = {"prompt": prompt, "chosen": a, "rejected": b}
    if chat:
        # Every chat ends in exactly the same question. Only the preceding
        # turns disambiguate the context, so a last-message index will fail.
        history = [
            {"role": "system", "content": "Answer with a short calculation."},
            {"role": "user", "content": prompt},
            {"role": "assistant", "content": "OK."},
            {"role": "user", "content": "结果是多少？"},
        ]
        obj = {} if implicit else {"prompt": history}
        for key, answer in (("chosen", a), ("rejected", b)):
            obj[key] = (history if implicit else []) + [{"role": "assistant", "content": answer}]
    return (json.dumps(obj, separators=(",", ":"), ensure_ascii=False) + "\n").encode()


def generate(train, evaluation, chat=False):
    with train.open("wb") as f:
        for i in range(88_000):
            f.write(sample(i, chat=chat))
        for i in range(1_000):
            f.write(sample(i, chat=chat))
        for i in range(1_000, 2_000):
            f.write(sample(i, reverse=True, chat=chat))
    with evaluation.open("wb") as f:
        for i in range(2_000, 3_000):
            f.write(sample(i, chat=chat, implicit=True))
        for i in range(3_000, 4_000):
            f.write(sample(i, reverse=True, chat=chat, implicit=True))
        for i in range(4_000, 5_000):
            f.write(sample(i, alternative=True, chat=chat, implicit=True))
        for i in range(88_000, 95_000):
            f.write(sample(i, chat=chat, implicit=True))


SUMMARY = {
    "train_rows": 90_000, "eval_rows": 10_000, "valid_rows": 100_000,
    "errors": 0, "warnings": 5_000, "truncated": False,
}
COUNTS = {
    "DUPLICATE_PAIR": 1_000, "CROSS_SPLIT_PAIR": 1_000,
    "REVERSED_PAIR": 2_000, "SHARED_PROMPT": 1_000,
}


def verify(data):
    """Independent expected results, derived from the five injected blocks."""
    report = json.loads(data.decode("utf-8"))
    if report["schema_version"] != 1 or report["summary"] != SUMMARY:
        raise ValueError(f"unexpected version or summary: {report.get('summary')!r}")
    if report["counts"] != COUNTS or len(report["issues"]) != 5_000:
        raise ValueError(f"unexpected rule counts or issue length: {report['counts']!r}")
    # Each block has 1,000 consecutive warnings. The first 5,000 training
    # records are referenced exactly once, in order, across the full report.
    blocks = [
        ("train", 88_001, "DUPLICATE_PAIR"), ("train", 89_001, "REVERSED_PAIR"),
        ("eval", 1, "CROSS_SPLIT_PAIR"), ("eval", 1_001, "REVERSED_PAIR"),
        ("eval", 2_001, "SHARED_PROMPT"),
    ]
    for i, finding in enumerate(report["issues"]):
        split, first, code = blocks[i // 1_000]
        expected = {"split": split, "line": first + i % 1_000, "code": code,
                    "severity": "warning", "related": {"split": "train", "line": i + 1}}
        if any(finding.get(key) != value for key, value in expected.items()):
            raise ValueError(f"issue {i}: expected {expected!r}, got {finding!r}")


def measure(command, directory):
    start = time.perf_counter_ns()
    with subprocess.Popen(command, cwd=directory, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
        try:
            out, err = child.communicate(timeout=180)
        except subprocess.TimeoutExpired:
            child.kill()
            child.communicate()
            raise
        elapsed = (time.perf_counter_ns() - start) / 1_000_000_000
        if child.returncode:
            raise RuntimeError(f"PairLint exited {child.returncode}: {err[:500]!r}")
        peak = peak_bytes(child.pid)
    verify(out)
    return {"seconds": elapsed, "peak_working_set_bytes": peak}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pairlint", type=Path, help="path to the compiled native CLI")
    parser.add_argument("--chat", action="store_true",
                        help="explicit chat training inputs, full transcript evaluation inputs")
    options = parser.parse_args()
    exe = options.pairlint.resolve()
    if not exe.is_file():
        parser.error(f"binary not found: {exe}")
    with tempfile.TemporaryDirectory(prefix="pairlint-bench-") as tmp:
        train, evaluation = Path(tmp) / "train.jsonl", Path(tmp) / "eval.jsonl"
        generate(train, evaluation, options.chat)
        size = train.stat().st_size + evaluation.stat().st_size
        args = ["check", train.name, "--eval", evaluation.name, "--json", "--limit", "5000"]
        runs = [measure([exe, *args], tmp) for _ in range(3)]
    median = statistics.median(r["seconds"] for r in runs)
    peaks = [r["peak_working_set_bytes"] for r in runs if r["peak_working_set_bytes"] is not None]
    result = {
        "benchmark": "pairlint-shared-last-turn-100k-v1" if options.chat else "pairlint-synthetic-dpo-100k-v1",
        "args": args,
        "input_bytes": size,
        "verified_summary": SUMMARY,
        "verified_counts": COUNTS,
        "runs": runs,
        "median_seconds": median,
        "median_rows_per_second": round(100_000 / median),
        "memory_method": "K32GetProcessMemoryInfo.PeakWorkingSetSize (child only)" if peaks else None,
        "median_peak_working_set_bytes": statistics.median(peaks) if peaks else None,
        "max_peak_working_set_bytes": max(peaks) if peaks else None,
    }
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
