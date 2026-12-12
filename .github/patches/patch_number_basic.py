#!/usr/bin/env python3
"""
patch_number_basic.py — 把 PIN / 纯数字输入框的键盘 (Special/number_basic.yaml) 改成居中的 3 列布局

    原来:   1 2 3 -          改成:        1 2 3
            4 5 6 空格                    4 5 6
            7 8 9 ⌫                       7 8 9
            , 0 . ✓                      ⌫ 0 ✓      (整组按键居中, 左右各留一份空白)

做法:
  * 每行两侧各放一个 Grow 宽度的占位键 ($gap 的 type: gap), 五个 Grow 元素平分整行宽度,
    于是 3 个数字键组成的按键区占中间 60%, 左右各 20% 空白
  * 去掉 - 、空格、, 、. 四个键; 删除键和确认键 (原来的 ✓ / 前进键) 保留原有样式
  * 小数点、逗号、负号、加号没有丢: 长按 0 键会弹出 . , - + (数字框需要小数/负数时仍可输入)
  * 工具栏 (action bar) 完全不受影响, 这只是键盘布局文件

用法 (脚本放在 .github/patches/ 下, 可在仓库内任意目录运行; 布局子模块需已拉取):
    python3 .github/patches/patch_number_basic.py --dry-run
    python3 .github/patches/patch_number_basic.py

特点:
  * 自动在仓库里寻找 Special/number_basic.yaml (布局在子模块里也能找到)
  * 只替换 rows 部分, 文件头部 (含 &globalAttrs 锚点) 原样保留; 原文对不上就整体报错退出, 不写入
  * 幂等: 已经改过会识别并跳过

注意: 圆润的"药丸形"按键由主题的按键圆角决定, 不是布局文件能设置的, 本脚本不处理。
"""

import argparse
import os
import sys
from pathlib import Path

SCRIPT_VERSION = "v1"
SKIP_DIRS = {".git", "build", ".gradle", "node_modules", ".idea", ".github"}

# 上游 number_basic.yaml 中 rows: 之后的原文 (已与实际文件逐字核对)
OLD_ROWS = '''  - letters:
      - "1"
      - {type: base, spec: "2"}
      - {type: base, spec: "3"}
      - {type: base, spec: "-", attributes: &functional { style: Functional, labelFlags: {} }}
    splittable: false
  - letters:
      - {type: base, spec: "4"}
      - {type: base, spec: "5"}
      - {type: base, spec: "6"}
      - {type: base, spec: "!icon/space_key_for_number_layout|!code/key_space", attributes: { style: Functional, labelFlags: {}, longPressEnabled: true }}
    splittable: false
  - letters:
      - {type: base, spec: "7"}
      - {type: base, spec: "8"}
      - {type: base, spec: "9"}
      - {type: base, spec: "!icon/delete_key|!code/key_delete", attributes: *functional}
    splittable: false
  - bottom:
      - {type: contextual, fallbackKey: ","}
      - {type: base, spec: "0", moreKeys: "!noPanelAutoMoreKey!,+"}
      - {type: base, spec: "."}
      - {type: enter, attributes: { width: Grow }}
    attributes: *globalAttrs
    splittable: false'''

GAP = "      - {type: gap, attributes: {width: Grow}}"

NEW_ROWS = f'''  # 居中的 3 列数字键盘: 每行 = 空白 + 3 个键 + 空白, 五个 Grow 元素平分宽度
  - letters:
{GAP}
      - "1"
      - {{type: base, spec: "2"}}
      - {{type: base, spec: "3"}}
{GAP}
    splittable: false
  - letters:
{GAP}
      - {{type: base, spec: "4"}}
      - {{type: base, spec: "5"}}
      - {{type: base, spec: "6"}}
{GAP}
    splittable: false
  - letters:
{GAP}
      - {{type: base, spec: "7"}}
      - {{type: base, spec: "8"}}
      - {{type: base, spec: "9"}}
{GAP}
    splittable: false
  - bottom:
{GAP}
      - {{type: base, spec: "!icon/delete_key|!code/key_delete", attributes: {{ style: Functional, labelFlags: {{}} }}}}
      # 长按 0 弹出 . , - + (小数/负数输入仍可用; 逗号按 key spec 规则转义成 \\,)
      - {{type: base, spec: "0", moreKeys: [".", "\\\\,", "-", "+"]}}
      - {{type: enter, attributes: {{ width: Grow }}}}
{GAP}
    attributes: *globalAttrs
    splittable: false'''

ROWS_MARK = "\nrows:\n"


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
        if Path(dirpath).name == "Special" and "number_basic.yaml" in filenames:
            yield Path(dirpath) / "number_basic.yaml"


def patch_text(text: str):
    """返回 (新文本, 状态)  状态: changed / already ; 对不上时抛 ValueError。"""
    idx = text.find(ROWS_MARK)
    if idx < 0:
        raise ValueError("找不到顶层 rows: (文件格式与预期不同)")
    head = text[: idx + len(ROWS_MARK)]
    tail = text[idx + len(ROWS_MARK):]
    ends_with_newline = tail.endswith("\n")
    body = tail.rstrip("\n")

    if body == NEW_ROWS:
        return text, "already"
    if body != OLD_ROWS:
        raise ValueError("rows 部分与预期的上游原文不一致 (上游 number_basic.yaml 可能已变化, 或已被手工修改)")
    return head + NEW_ROWS + ("\n" if ends_with_newline else ""), "changed"


def main():
    ap = argparse.ArgumentParser(description="Center the basic numpad (PIN pad) layout")
    ap.add_argument("--root", default=None, help="仓库根目录 (默认: 自动向上寻找含 .git 的目录)")
    ap.add_argument("--dry-run", action="store_true", help="只检查, 不写入")
    args = ap.parse_args()

    print(f"patch_number_basic.py {SCRIPT_VERSION}")
    root = Path(args.root).resolve() if args.root else find_repo_root()
    files = sorted(find_targets(root))
    if not files:
        print(f"在 {root} 下找不到 Special/number_basic.yaml。")
        print("如果布局在 git 子模块里, 请先: git submodule update --init -- <布局子模块路径>")
        return 1

    results = []
    ok = True
    for p in files:
        rel = p.relative_to(root).as_posix()
        raw = p.read_bytes().decode("utf-8")
        crlf = "\r\n" in raw
        try:
            new_text, status = patch_text(raw.replace("\r\n", "\n"))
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
