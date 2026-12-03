#!/usr/bin/env python3
"""
patch_numpad_layout.py — 修改数字键盘 (Special/number.yaml) 上的四个键

    左列第 1 行  +      ->  $   (字面量美元符号, 不会随中文语言变成 ¥)
    左列第 3 行  *      ->  _
    右列第 1 行  %      ->  ?
    右列第 2 行  空格键 ->  @   (样式与 % 键相同的功能键)

用法 (脚本放在 .github/patches/ 下, 可在仓库内任意目录运行; 布局子模块需已拉取):
    python3 .github/patches/patch_numpad_layout.py --dry-run
    python3 .github/patches/patch_numpad_layout.py

特点:
  * 自动在仓库里寻找 Special/number.yaml (布局在子模块里也能找到)
  * 每处替换要求锚点恰好匹配一次, 对不上就整体报错退出, 不写入任何内容
  * 幂等: 已经改过的会识别并跳过
  * 只改按键本身 (spec); 长按候选 (moreKeys) 保持原样:
      "$" 键长按仍是 ( <      "_" 键长按仍是 /
  * 兼容: 如果之前跑过旧版本 (把 + 改成了 !), 再运行会把 ! 直接改成 $
"""

import argparse
import os
import sys
from pathlib import Path

SCRIPT_VERSION = "v3 (左上角 + -> $)"
SKIP_DIRS = {".git", "build", ".gradle", "node_modules", ".idea", ".github"}

# (说明, [可接受的原文...], 新文本)
CHANGES = [
    (
        "左列第 1 行  + -> $",
        [
            '{type: base, spec: "+", moreKeys: ["(", "<"]',   # 上游原文
            '{type: base, spec: "!", moreKeys: ["(", "<"]',   # 旧版本脚本改过的结果
        ],
        '{type: base, spec: "$", moreKeys: ["(", "<"]',
    ),
    (
        "右列第 1 行  % -> ?",
        ['{type: base, spec: "%", attributes: *side}'],
        '{type: base, spec: "?", attributes: *side}',
    ),
    (
        "右列第 2 行  空格 -> @",
        [
            '{type: base, spec: "!icon/space_key_for_number_layout|!code/key_space", '
            "attributes: { style: Functional, width: FunctionalKey, longPressEnabled: true }}"
        ],
        '{type: base, spec: "@", attributes: *side}',
    ),
    (
        "左列第 3 行  * -> _",
        ['{type: base, spec: "*", moreKeys: ["/"], attributes: *side}'],
        '{type: base, spec: "_", moreKeys: ["/"], attributes: *side}',
    ),
]


def find_repo_root(start=None) -> Path:
    """未指定 --root 时: 从当前目录向上找含 .git 的目录 (脚本放在 .github/patches/ 下也能从任意位置运行)。"""
    start = Path(start or Path.cwd()).resolve()
    for c in [start, *start.parents]:
        if (c / ".git").exists():
            return c
    return start


def find_number_layouts(root: Path):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        if Path(dirpath).name == "Special" and "number.yaml" in filenames:
            yield Path(dirpath) / "number.yaml"


def patch_text(text: str, dry_run: bool):
    """返回 (新文本, 是否有改动, 是否全部成功)。"""
    ok = True
    changed = False
    for desc, olds, new in CHANGES:
        found = [(o, text.count(o)) for o in olds if text.count(o) > 0]
        if len(found) == 1 and found[0][1] == 1:
            text = text.replace(found[0][0], new)
            changed = True
            print(f"  - {desc}: " + ("可修改" if dry_run else "已修改"))
        elif not found and text.count(new) == 1:
            print(f"  - {desc}: 之前已经改过, 跳过")
        elif not found:
            print(f"  !! {desc}: 找不到原来的键 (上游 number.yaml 可能已变化)")
            ok = False
        else:
            print(f"  !! {desc}: 锚点不唯一 ({', '.join(str(n) for _, n in found)})")
            ok = False
    return text, changed, ok


def main():
    ap = argparse.ArgumentParser(description="Customize keys on the numpad layout (Special/number.yaml)")
    ap.add_argument("--root", default=None, help="仓库根目录 (默认: 自动向上寻找含 .git 的目录)")
    ap.add_argument("--dry-run", action="store_true", help="只检查, 不写入")
    args = ap.parse_args()

    print(f"patch_numpad_layout.py {SCRIPT_VERSION}")
    root = Path(args.root).resolve() if args.root else find_repo_root()
    files = sorted(find_number_layouts(root))
    if not files:
        print(f"在 {root} 下找不到 Special/number.yaml。")
        print("如果布局在 git 子模块里, 请先: git submodule update --init -- <布局子模块路径>")
        return 1

    results = []
    for p in files:
        rel = p.relative_to(root).as_posix()
        print(f"[{rel}]")
        raw = p.read_bytes().decode("utf-8")
        crlf = "\r\n" in raw
        new_text, changed, ok = patch_text(raw.replace("\r\n", "\n"), args.dry_run)
        results.append((p, new_text, changed, ok, crlf))

    if not all(r[3] for r in results):
        print("\n有锚点对不上, 没有修改任何文件。")
        return 1
    if args.dry_run:
        print("\ndry-run 通过: 所有锚点都能匹配。")
        return 0

    n = 0
    for p, new_text, changed, _, crlf in results:
        if changed:
            if crlf:
                new_text = new_text.replace("\n", "\r\n")
            p.write_bytes(new_text.encode("utf-8"))
            n += 1
    print(f"\n完成: 修改了 {n} 个文件。")
    return 0


if __name__ == "__main__":
    sys.exit(main())


if __name__ == "__main__":
    sys.exit(main())
