#!/usr/bin/env python3
"""
patch_phone_layout.py — 把电话式数字键盘 (Special/phone.yaml) 改成居中的 3 列布局, 并去掉字母提示
    (电话/验证码输入框常用这个键盘; PIN 键盘是另一个文件, 由 patch_number_basic.py 处理)

    原来:   1  2 ABC  3 DEF  -          改成:      1    2    3
            4 GHI 5 JKL 6 MNO 空格                 4    5    6
            7 PQRS 8 TUV 9 WXYZ ⌫                  7    8    9
            *#  0+  .  确认                        ⌫    0    确认     (整组居中, 左右留白)

做法:
  * 每行两侧各放一个占位键 (type: gap), 宽度取自 overrideWidths 的 Custom1 (默认 0.145 = 整行宽度的 14.5%);
    中间 3 个键平分剩余宽度, 每个键约占整行的 23.7% (与 PIN 键盘一致, 约等于 Gboard PIN 键盘的键宽)
  * 去掉所有字母提示 (ABC/DEF/.../WXYZ 和 0 下面的 +), 并把全局的 alignLabelOffCenter / hasHintLabel
    改成 false, 这样数字在键中间显示, 不再偏向左边给提示留位置
  * 删除键、确认键样式保持原样
  * 去掉 *# 键、右侧的 - 、空格、. : 三列放不下, 其中 + * # . - 放进 0 键的长按弹出里
    (原来长按 0 直接输出 +, 现在弹出这五个符号让你选; 暂停/等待符号 , ; 不再提供)
  * phone_shift.yaml (符号页) 不动, 但没有 *# 键之后进不去它了

用法 (脚本放在 .github/patches/ 下, 可在仓库内任意目录运行; 布局子模块需已拉取):
    python3 .github/patches/patch_phone_layout.py --dry-run
    python3 .github/patches/patch_phone_layout.py
    python3 .github/patches/patch_phone_layout.py --side-gap 0.12      # 键更宽 (空白更窄)

特点: 自动在仓库里寻找 Special/phone.yaml; 只替换 rows 部分、全局 labelFlags 和一段 overrideWidths,
      原文对不上就整体报错退出, 不写入; 幂等, 重复运行会跳过 (--side-gap 改了数值会直接改写旧值);
      也能把上一版 (保留字母提示) 的结果直接升级。
"""

import argparse
import os
import re
import sys
from pathlib import Path

SCRIPT_VERSION = "v2 (去掉字母提示)"
DEFAULT_SIDE_GAP = 0.145
SKIP_DIRS = {".git", "build", ".gradle", "node_modules", ".idea", ".github"}

# 上游 phone.yaml 中 rows: 之后的原文 (已与实际文件逐字核对)
OLD_ROWS = """  - letters:
      - "1"
      - {type: base, spec: "2", hint: "ABC"}
      - {type: base, spec: "3", hint: "DEF"}
      - {type: base, spec: "-", attributes: &functional { style: Functional, labelFlags: {} }}
    splittable: false
  - letters:
      - {type: base, spec: "4", hint: "GHI"}
      - {type: base, spec: "5", hint: "JKL"}
      - {type: base, spec: "6", hint: "MNO"}
      - {type: base, spec: "!icon/space_key_for_number_layout|!code/key_space", attributes: { style: Functional, labelFlags: {}, longPressEnabled: true }}
    splittable: false
  - letters:
      - {type: base, spec: "7", hint: "PQRS"}
      - {type: base, spec: "8", hint: "TUV"}
      - {type: base, spec: "9", hint: "WXYZ"}
      - {type: base, spec: "!icon/delete_key|!code/key_delete", attributes: *functional}
    splittable: false
  - bottom:
      - {type: base, spec: "!text/keylabel_to_phone_symbols|!code/key_shift"}
      - {type: base, spec: "0", hint: "+", moreKeys: "!noPanelAutoMoreKey!,+"}
      - {type: base, spec: "."}
      - {type: enter, attributes: { width: Grow }}
    attributes: *globalAttrs
    splittable: false"""

GAP = "      - {type: gap, attributes: {width: Custom1}}"


def build_rows(hints: bool) -> str:
    """hints=True 复现上一版 (带字母提示) 的输出, 用于升级识别; hints=False 为当前版本"""
    def key(d, h):
        return f'      - {{type: base, spec: "{d}", hint: "{h}"}}' if hints else f'      - {{type: base, spec: "{d}"}}'

    one = '      - "1"'
    zero_hint = ', hint: "+"' if hints else ""
    note = ("  # 居中的 3 列电话键盘: 每行 = 空白 + 3 个键 + 空白 (空白宽度见上面的 overrideWidths.Custom1)")
    lines = [note,
        "  - letters:", GAP, one, key("2", "ABC"), key("3", "DEF"), GAP, "    splittable: false",
        "  - letters:", GAP, key("4", "GHI"), key("5", "JKL"), key("6", "MNO"), GAP, "    splittable: false",
        "  - letters:", GAP, key("7", "PQRS"), key("8", "TUV"), key("9", "WXYZ"), GAP, "    splittable: false",
        "  - bottom:", GAP,
        '      - {type: base, spec: "!icon/delete_key|!code/key_delete", attributes: { style: Functional, labelFlags: {} }}',
        "      # 长按 0 弹出 + * # . - (原来的 *# 键、点、横线都收进这里)",
        f'      - {{type: base, spec: "0"{zero_hint}, moreKeys: ["+", "\\uFF0A|*", "#", ".", "-"]}}',
        "      - {type: enter, attributes: { width: Grow }}",
        GAP, "    attributes: *globalAttrs", "    splittable: false"]
    return "\n".join(lines)


ROWS_V1 = build_rows(True)    # 上一版 (保留字母提示)
NEW_ROWS = build_rows(False)  # 当前版本 (去掉字母提示)

# 全局 labelFlags: 有字母提示时数字偏左; 去掉提示后要改回居中
FLAGS_OLD = "  labelFlags:\n    alignLabelOffCenter: true\n    hasHintLabel: true\n"
FLAGS_NEW = "  labelFlags:\n    alignLabelOffCenter: false\n    hasHintLabel: false\n"

ROWS_MARK = "\nrows:\n"
WIDTH_RE = re.compile(r"\noverrideWidths:\n  Custom1: ([0-9.]+)  # patch_phone_layout[^\n]*\n")


def find_repo_root(start=None) -> Path:
    """未指定 --root 时: 从当前目录向上找含 .git 的目录 (脚本放在 .github/patches/ 下也能从任意位置运行)。"""
    start = Path(start or Path.cwd()).resolve()
    for c in [start, *start.parents]:
        if (c / ".git").exists():
            return c
    return start


def find_targets(root: Path):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        if Path(dirpath).name == "Special" and "phone.yaml" in filenames:
            yield Path(dirpath) / "phone.yaml"


def width_block(side: float) -> str:
    return f"overrideWidths:\n  Custom1: {side:g}  # patch_phone_layout: 两侧空白宽度 (占整行宽度的比例)\n"


def patch_text(text: str, side: float):
    """返回 (新文本, 状态)  状态: changed / already ; 对不上时抛 ValueError。"""
    idx = text.find(ROWS_MARK)
    if idx < 0:
        raise ValueError("找不到顶层 rows: (文件格式与预期不同)")
    head = text[:idx + 1]                      # 含 rows: 之前的换行
    tail = text[idx + len(ROWS_MARK):]
    ends_with_newline = tail.endswith("\n")
    body = tail.rstrip("\n")

    if body not in (OLD_ROWS, ROWS_V1, NEW_ROWS):
        raise ValueError("rows 部分与预期的上游原文不一致 (上游 phone.yaml 可能已变化, 或已被手工修改)")

    # ---- 头部: 全局 labelFlags (数字居中, 不再给字母提示留位置)
    if FLAGS_OLD in head:
        head = head.replace(FLAGS_OLD, FLAGS_NEW)
    elif FLAGS_NEW not in head:
        raise ValueError("全局 labelFlags 与预期不一致 (上游 phone.yaml 可能已变化)")

    # ---- 头部: overrideWidths
    m = WIDTH_RE.search(head)
    if m:
        new_head = head[:m.start() + 1] + width_block(side) + head[m.end():]
    elif "\noverrideWidths:" in head:
        raise ValueError("文件里已有别的 overrideWidths 定义, 无法安全合并")
    else:
        new_head = head + width_block(side)

    new_text = new_head + "rows:\n" + NEW_ROWS + ("\n" if ends_with_newline else "")
    return new_text, ("already" if new_text == text else "changed")


def main():
    ap = argparse.ArgumentParser(description="Center the phone-style numpad layout")
    ap.add_argument("--root", default=None, help="仓库根目录 (默认: 自动向上寻找含 .git 的目录)")
    ap.add_argument("--dry-run", action="store_true", help="只检查, 不写入")
    ap.add_argument("--side-gap", type=float, default=DEFAULT_SIDE_GAP,
                    help=f"每行两侧空白占整行宽度的比例 (默认 {DEFAULT_SIDE_GAP}); 数字键宽度 = (1 - 2×该值) / 3")
    args = ap.parse_args()
    if not 0.0 < args.side_gap < 0.3:
        print("--side-gap 必须在 0 到 0.3 之间")
        return 2

    print(f"patch_phone_layout.py {SCRIPT_VERSION}")
    print(f"两侧空白各占 {args.side_gap:.1%}, 每个键约占整行宽度的 {(1 - 2 * args.side_gap) / 3:.1%}")
    root = Path(args.root).resolve() if args.root else find_repo_root()
    files = sorted(find_targets(root))
    if not files:
        print(f"在 {root} 下找不到 Special/phone.yaml。")
        print("如果布局在 git 子模块里, 请先: git submodule update --init -- <布局子模块路径>")
        return 1

    results = []
    ok = True
    for p in files:
        rel = p.relative_to(root).as_posix()
        raw = p.read_bytes().decode("utf-8")
        crlf = "\r\n" in raw
        try:
            new_text, status = patch_text(raw.replace("\r\n", "\n"), args.side_gap)
        except ValueError as e:
            print(f"[{rel}]\n  !! {e}")
            ok = False
            continue
        if status == "already":
            print(f"[{rel}]\n  - 之前已经改过, 跳过")
        else:
            print(f"[{rel}]\n  - " + ("可修改" if args.dry_run else "已修改"))
        results.append((p, new_text, status, crlf))

    if not ok:
        print("\n有文件对不上, 没有修改任何文件。")
        return 1
    if args.dry_run:
        print("\ndry-run 通过。")
        return 0
    n = 0
    for p, new_text, status, crlf in results:
        if status == "changed":
            if crlf:
                new_text = new_text.replace("\n", "\r\n")
            p.write_bytes(new_text.encode("utf-8"))
            n += 1
    print(f"\n完成: 修改了 {n} 个文件。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
