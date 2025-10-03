# -*- coding: utf-8 -*-
import sys, os, re, argparse
import math 

from datetime import datetime

LABELS = [
    "出差申请单","审批编号","申请日期","申请人","申请部门","当前状态","申请内容",
    "出差事由","出差地点","开始时间","结束时间","出差时长","出行需求",
    "审批流程-已通过","审批节点","审批人","直接上级","备注信息",
    "打印日期","打印人"
]
LABEL_SET = set(LABELS)

def norm_label(s: str) -> str:
    s = s.strip()
    s = re.sub(r"[：:]\s*$", "", s)
    return s

def slice_block(text: str, want_label: str) -> str:
    """逐行扫描，提取标签内容直到下一标签行"""
    want = norm_label(want_label)
    lines = text.splitlines()
    out = []
    capturing = False
    for ln in lines:
        key = norm_label(ln)
        if capturing:
            if key in LABEL_SET:
                break
            out.append(ln)
        else:
            if key == want:
                # 支持“标签: 值”同一行
                if ":" in ln or "：" in ln:
                    tail = re.split(r"[：:]", ln, maxsplit=1)[1].strip()
                    if tail:
                        out.append(tail)
                capturing = True
    return "\n".join(out).strip()

def split_locations(raw: str):
    locs = []
    for ln in raw.splitlines():
        for s in re.split(r"[、，,；;]|(?:\s+到\s+)|(?:\s*至\s*)|(?:\s*->\s*)|(?:\s*→\s*)", ln):
            s = s.strip(" 。·•　 \t")
            if s:
                locs.append(s)
    dedup = []
    for p in locs:
        if not dedup or p != dedup[-1]:
            dedup.append(p)
    return dedup

def left_chinese(name: str) -> str:
    parts = re.split(r"[—\-–]+", name.strip())
    if len(parts) >= 2 and parts[0].strip():
        return parts[0].strip()
    return name.strip()

def english_right_side(name: str) -> str:
    s = name.strip()
    parts = re.split(r"[—\-–]+", s)
    for seg in reversed(parts):
        seg = seg.strip()
        if re.search(r"[A-Za-z]", seg):
            return seg
    if re.search(r"[A-Za-z]", s):
        return s
    return s  # 若一定要“没英文就置空”，把这里改成：return ""

def parse_dt(raw: str):
    """兼容 2025-09-2508:00 / 2025-09-25 08:00 / 2025-09-25"""
    r = raw.strip()
    r = re.sub(r"\s+", " ", r)
    # 如果中间没空格但有HH:MM，插入一个空格
    r = re.sub(r"^(\d{4}-\d{2}-\d{2})(\d{2}:\d{2})$", r"\1 \2", r)
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(r, fmt)
        except ValueError:
            continue
    return None

def to_tsv(cols):
    return "\t".join((c if isinstance(c, str) else str(c)).replace("\t"," ").strip() for c in cols)

def parse_trip(text: str, loc_mode: str = "en", prefix_id: bool = False) -> str:
    # 取字段
    appr_no = slice_block(text, "审批编号")
    reason  = slice_block(text, "出差事由")
    loc_raw = slice_block(text, "出差地点")
    start_s = slice_block(text, "开始时间")
    end_s   = slice_block(text, "结束时间")

    # 时间/日期
    start_dt = parse_dt(start_s.replace(" ", ""))
    end_dt   = parse_dt(end_s.replace(" ", ""))

    # 第一组需要“日期”（只取开始日期）
    date_str = start_dt.strftime("%Y-%m-%d") if start_dt else ""

    # 地点
    locs = split_locations(loc_raw)
    if loc_mode == "en":
        locs = [english_right_side(x) for x in locs]
    else:
        locs = [left_chinese(x) for x in locs]
    origin, dest = (locs[0], locs[-1]) if locs else ("", "")

    # 摘要
    summary = re.sub(r"\s+", " ", reason).strip()
    if appr_no:
        summary = f"{appr_no} - {summary}"

    # 第一组（你原来的表）
    group1_header = ["日期","始发地","抵达地","摘要"]
    group1_row    = [date_str, origin, dest, summary]

    # 第二组
    start_out = start_dt.strftime("%Y-%m-%d %H:%M") if start_dt else start_s.strip()
    end_out   = end_dt.strftime("%Y-%m-%d %H:%M") if end_dt else end_s.strip()
    days = ""
    if start_dt and end_dt:
        delta_days = (end_dt - start_dt).total_seconds() / 86400.0
        days = str(math.ceil(delta_days))   # 👈 用向上取整

    group2_header = ["开始日期和时间","结束日期和时间","摘要","所有差旅天数"]
    group2_row    = [start_out, end_out, summary, days]

    # 合并输出（两组之间空一行，方便粘贴）
    out = []
    out.append(to_tsv(group1_header))
    out.append(to_tsv(group1_row))
    out.append("")  # 空行分隔
    out.append(to_tsv(group2_header))
    out.append(to_tsv(group2_row))
    return "\n".join(out)

def read_user_text() -> str:
    # 文件参数：python parse_trip.py input.txt
    if len(sys.argv) > 1 and sys.argv[1] not in {"-", "--"} and not sys.argv[1].startswith("--"):
        path = sys.argv[1]
        if not os.path.exists(path):
            raise FileNotFoundError(f"找不到文件：{path}")
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    # 管道
    if not sys.stdin.isatty():
        return sys.stdin.read()
    # 交互：以 EOF/END/结束 收尾
    print("请粘贴出差申请单文本，结束时单独一行输入 EOF（或 END / 结束）：")
    buf = []
    while True:
        try:
            line = input()
        except EOFError:
            break
        if line.strip().upper() in {"EOF", "END"} or line.strip() == "结束":
            break
        buf.append(line)
    return "\n".join(buf)

def main():
    parser = argparse.ArgumentParser(description="解析出差申请单为可粘贴Excel的两组TSV")
    parser.add_argument("--loc", choices=["en","cn"], default="en",
                        help="地点语言：en=英文(默认)，cn=中文")
    parser.add_argument("--summary-prefix-id", action="store_true",
                        help="摘要前加上“审批编号 - ”")
    # 允许把文件路径放在第一个非选项参数
    args, _ = parser.parse_known_args()

    text = read_user_text()
    if not text.strip():
        raise ValueError("输入为空")
    print(parse_trip(text, loc_mode=args.loc, prefix_id=args.summary_prefix_id))

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("输入错误：", e)
