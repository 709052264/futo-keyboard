#!/usr/bin/env python3
"""
patch_numeric_layouts.py — 让 number_basic.yaml / phone.yaml / phone_shift.yaml 和 number.yaml 一模一样

    PIN / 纯数字输入框 (number_basic)、电话输入框 (phone)、电话符号页 (phone_shift)
    全部改用 number.yaml 的内容, 于是所有数字类输入框都是同一个键盘
    (包括 patch_numpad_layout.py 对 number.yaml 做的 $ ? @ _ 修改)

做法:
  * 以 Special/number.yaml 当前的内容为准, 覆盖另外三个文件
  * 例外: 每个文件第一行的 name: 保留它自己的名字 (Numbers (Basic) / Phone / Phone Symbols),
    避免布局名重复造成冲突; 想连 name 也完全一样, 加 --exact
  * 其余内容逐字相同

用法 (脚本放在 .github/patches/ 下, 可在仓库内任意目录运行; 布局子模块需已拉取):
    python3 .github/patches/patch_numeric_layouts.py --dry-run
    python3 .github/patches/patch_numeric_layouts.py
    python3 .github/patches/patch_numeric_layouts.py --exact

重要: 必须放在 patch_numpad_layout.py 之后运行 (先改好 number.yaml, 再复制出去)。
      patch_number_basic.py 和 patch_phone_layout.py 不再需要, 请不要和本脚本一起运行。

特点: 幂等 (已经一致会跳过); 找不到 number.yaml 就报错退出, 不写入。
"""

import argparse
import os
import re
import sys
from pathlib import Path

SKIP_DIRS = {".git", "build", ".gradle", "node_modules", ".idea", ".github"}
TARGETS = ["number_basic.yaml", "phone.yaml", "phone_shift.yaml"]
NAME_RE = re.compile(r"^name:[^\n]*$", re.M)


def find_repo_root(start=None) -> Path:
    """未指定 --root 时: 从当前目录向上找含 .git 的目录 (脚本放在 .github/patches/ 下也能从任意位置运行)。"""
    start = Path(start or Path.cwd()).resolve()
    for c in [start, *start.parents]:
        if (c / ".git").exists():
            return c
    return start


def find_special_dirs(root: Path):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        if Path(dirpath).name == "Special" and "number.yaml" in filenames:
            yield Path(dirpath)


def read_text(path: Path):
    raw = path.read_bytes().decode("utf-8")
    return raw.replace("\r\n", "\n"), "\r\n" in raw


def build_target_text(source: str, target: str, exact: bool) -> str:
    """用 source 的内容生成 target 的新内容 (默认保留 target 自己的 name 行)。"""
    if exact:
        return source
    m_src = NAME_RE.search(source)
    m_tgt = NAME_RE.search(target)
    if not m_src or not m_tgt:
        raise ValueError("找不到顶层 name: 行")
    return source[:m_src.start()] + m_tgt.group(0) + source[m_src.end():]


def main():
    ap = argparse.ArgumentParser(description="Make the numeric layouts identical to number.yaml")
    ap.add_argument("--root", default=None, help="仓库根目录 (默认: 自动向上寻找含 .git 的目录)")
    ap.add_argument("--dry-run", action="store_true", help="只检查, 不写入")
    ap.add_argument("--exact", action="store_true", help="连 name: 行也完全一样 (默认保留各文件自己的 name)")
    args = ap.parse_args()

    root = Path(args.root).resolve() if args.root else find_repo_root()
    dirs = sorted(find_special_dirs(root))
    if not dirs:
        print(f"在 {root} 下找不到 Special/number.yaml。")
        print("如果布局在 git 子模块里, 请先: git submodule update --init -- <布局子模块路径>")
        return 1

    plans = []
    ok = True
    for d in dirs:
        rel_dir = d.relative_to(root).as_posix()
        source, _ = read_text(d / "number.yaml")

        if 'spec: "$"' not in source:
            print(f"[{rel_dir}] 注意: number.yaml 里还没有自定义的 $ 符号键, "
                  "请确认 patch_numpad_layout.py 在本脚本之前运行")

        for name in TARGETS:
            tp = d / name
            rel = f"{rel_dir}/{name}"
            if not tp.is_file():
                print(f"[{rel}] 不存在, 跳过")
                continue
            target, crlf = read_text(tp)
            try:
                new_text = build_target_text(source, target, args.exact)
            except ValueError as e:
                print(f"[{rel}] !! {e}")
                ok = False
                continue
            if new_text == target:
                print(f"[{rel}] 已经和 number.yaml 一致, 跳过")
            else:
                print(f"[{rel}] " + ("可更新" if args.dry_run else "已更新"))
            plans.append((tp, new_text, target, crlf))

    if not ok:
        print("\n有文件无法处理, 没有修改任何文件。")
        return 1
    if args.dry_run:
        print("\ndry-run 通过。")
        return 0

    n = 0
    for tp, new_text, old_text, crlf in plans:
        if new_text != old_text:
            tp.write_bytes((new_text.replace("\n", "\r\n") if crlf else new_text).encode("utf-8"))
            n += 1
    print(f"\n完成: 更新了 {n} 个文件。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
