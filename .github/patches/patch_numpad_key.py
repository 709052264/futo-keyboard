
#!/usr/bin/env python3
"""
patch_numpad_key.py — 让字母键盘左下角的 ?123 键直接进入数字键盘 (numpad)

原理 (见 futo-keyboard-layouts 的 LayoutSpec.md):
  底行里的 $symbols = 切到符号页, $number = 切到数字键盘。
  本脚本把布局 YAML 底行里的 $symbols 换成 $number, 并默认设为功能键宽度 (和 Shift 一样宽;
  不想加宽用 --no-wide)。
  如果某个布局没有显式写 bottom 行 (用的是默认底行), 就补上一行与默认底行等价的
  bottom 行 (把 $symbols 换成 $number), 并按规范在最后一行字母里手动加上 $shift / $delete。

用法 (脚本放在 .github/patches/ 下, 可在仓库内任意目录运行; 布局子模块需已拉取):
    python3 .github/patches/patch_numpad_key.py --dry-run        # 只看会改哪些文件
    python3 .github/patches/patch_numpad_key.py                  # 应用 (默认只改 Chinese/zh_qwerty.yaml 和 Default/qwerty.yaml)
    python3 .github/patches/patch_numpad_key.py --all            # 处理所有字母布局
    python3 .github/patches/patch_numpad_key.py --only 'dvorak|colemak'   # 自定义范围 (正则, 匹配相对路径)

也可以在 futo-keyboard-layouts 仓库里运行 (用 --root 指定该仓库目录)。

特点:
  * 纯文本小改动, 保留原有注释和格式, 不依赖 PyYAML
  * 幂等: 已经改过的文件会跳过, 可放心在 CI 里每次运行
  * 遇到不认识的写法只会跳过并提示, 不会乱改
  * imeHint 不是 qwerty 的布局 (笔画 stroke、日文 12key 等) 一律不动
"""

import argparse
import os
import re
import sys
from pathlib import Path

# 数字键盘切换键: 默认写成与 Shift/?123 同款的"功能键宽度" (FunctionalKey)
NUMBER_WIDE = "{type: number, attributes: {width: FunctionalKey, style: Functional}}"
BOTTOM_REST = (
    '{type: contextual, fallbackKey: ","}, $action, $space, '
    "$optionalzwnj, $period, $enter]"
)


def default_bottom(wide: bool) -> str:
    return "[" + (NUMBER_WIDE if wide else "$number") + ", " + BOTTOM_REST


SKIP_DIRS = {".git", "build", ".gradle", "node_modules", ".idea", ".github"}

# 默认只处理中文拼音 (Chinese/zh_qwerty.yaml) 和英文 QWERTY (Default/qwerty.yaml)
DEFAULT_ONLY = r"(^|/)(Chinese/zh_qwerty|Default/qwerty)\.ya?ml$"

RE_SYMBOLS_TOKEN = re.compile(r"\$symbols(?![A-Za-z0-9_])")
RE_SYMBOLS_TYPE = re.compile(r"(\btype\s*:\s*[\"']?)symbols([\"']?)(?![A-Za-z0-9_])")
# 块状列表项:  - $symbols  /  - "$number"  # 注释
RE_ITEM_LINE = re.compile(r"^(\s*-\s+)([\"']?)\$(?:symbols|number)\2\s*(#.*)?$")
# flow 列表元素:  [$symbols, ...]  /  , "$symbols" ]
RE_FLOW_ITEM = re.compile(r"([\[,]\s*)([\"']?)\$(?:symbols|number)(?![A-Za-z0-9_])\2(\s*[,\]])")
RE_NUMBER = re.compile(r"\$number(?![A-Za-z0-9_])|\btype\s*:\s*[\"']?number\b")
RE_SHIFT_DELETE = re.compile(r"\$shift|\$delete|\btype\s*:\s*[\"']?(?:shift|delete)\b")
RE_SWITCH_KEYS = re.compile(
    r"\$(?:symbols|alphabet|number)(?![A-Za-z0-9_])|key_switch_alpha_symbol"
    r"|\btype\s*:\s*[\"']?(?:symbols|alphabet|number)\b"
)
RE_ROW_KEY = re.compile(r"^(letters|numbers|bottom)(\s*:)(.*)$")


class Skip(Exception):
    """这个文件不适合处理 (原因写在 args[0])"""


def indent_of(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def is_blank_or_comment(line: str) -> bool:
    s = line.strip()
    return s == "" or s.startswith("#")


def content_end(lines, a, b):
    """[a, b) 里最后一个有内容的行之后的位置"""
    i = b
    while i > a and is_blank_or_comment(lines[i - 1]):
        i -= 1
    return i


# ------------------------------------------------------------------ 行内值的改写
def wrap_inline_value(rest: str) -> str:
    """rest 是 'letters:' 冒号之后的内容。返回加上 $shift / $delete 的新内容。"""
    lead = " "
    body = rest.strip()
    if body.startswith("["):
        close = body.rfind("]")
        tail = body[close + 1:].strip()
        if close <= 1 or (tail and not tail.startswith("#")):
            raise Skip("字母行是多行/复杂的 flow list")
        inner = body[1:close].strip()
        if not inner:
            raise Skip("字母行为空")
        trailing = (" " + tail) if tail else ""
        return f"{lead}[$shift, {inner}, $delete]{trailing}"

    if body[:1] in ('"', "'"):
        q = body[0]
        i = 1
        while i < len(body):
            c = body[i]
            if q == '"' and c == "\\":
                i += 2
                continue
            if c == q:
                if q == "'" and body[i + 1:i + 2] == "'":
                    i += 2
                    continue
                break
            i += 1
        else:
            raise Skip("字母行引号不闭合")
        inner = body[1:i]
        tail = body[i + 1:].strip()
        if tail and not tail.startswith("#"):
            raise Skip("字母行引号后有多余内容")
        trailing = (" " + tail) if tail else ""
        return f"{lead}{q}$shift {inner} $delete{q}{trailing}"

    if body[:1] in ("|", ">", "&", "*", "!", "{"):
        raise Skip("字母行写法不支持")
    m = re.search(r"\s#", body)
    plain = body[: m.start()] if m else body
    trailing = (" " + body[m.start():].strip()) if m else ""
    plain = plain.strip()
    if not plain:
        raise Skip("字母行为空")
    return f"{lead}$shift {plain} $delete{trailing}"


# ------------------------------------------------------------------ 主逻辑
def patch_text(text: str, wide: bool = True):
    """返回 (新文本, 状态, 说明)。状态: changed / already。不适合处理时抛 Skip。"""
    lines = text.split("\n")

    rows_idx = next((i for i, l in enumerate(lines) if re.match(r"^rows\s*:\s*(#.*)?$", l)), None)
    if rows_idx is None:
        raise Skip("没有 rows (不是键盘布局)")

    for l in lines:
        m = re.match(r"^imeHint\s*:\s*[\"']?([^\"'#\s]*)", l)
        if m and m.group(1) not in ("", "qwerty"):
            raise Skip(f"imeHint={m.group(1)}, 不处理")

    start = rows_idx + 1
    end = len(lines)
    for j in range(start, len(lines)):
        l = lines[j]
        if not is_blank_or_comment(l) and indent_of(l) == 0 and not l.startswith("-"):
            end = j
            break

    first = next((i for i in range(start, end) if not is_blank_or_comment(lines[i])), None)
    if first is None or not re.match(r"^\s*-(\s|$)", lines[first]):
        raise Skip("rows 不是块状列表")
    ri = indent_of(lines[first])

    row_starts = [
        i for i in range(first, end)
        if not is_blank_or_comment(lines[i]) and indent_of(lines[i]) == ri
        and re.match(r"^-(\s|$)", lines[i][ri:])
    ]
    ranges = [(a, row_starts[k + 1] if k + 1 < len(row_starts) else end)
              for k, a in enumerate(row_starts)]

    # 每一行的 key 位置
    rows = []  # dict: a, b, keys{name: (line_idx, colon_end, rest)}
    for a, b in ranges:
        m = re.match(r"^(\s*)-(\s+)", lines[a])
        if not m:
            raise Skip("行写法不支持")
        key_col = len(m.group(1)) + 1 + len(m.group(2))
        keys = {}
        for i in range(a, b):
            l = lines[i]
            if i != a and indent_of(l) != key_col:
                continue
            km = RE_ROW_KEY.match(l[key_col:])
            if km:
                keys[km.group(1)] = (i, key_col + len(km.group(1)) + len(km.group(2)), km.group(3))
        rows.append({"a": a, "b": b, "keys": keys})

    bottoms = [r for r in rows if "bottom" in r["keys"]]
    letters = [r for r in rows if "letters" in r["keys"]]

    # ------------------------------------------------ 情况 A: 已有显式 bottom 行
    if bottoms:
        if len(bottoms) > 1:
            raise Skip("有多个 bottom 行")
        r = bottoms[0]
        changed = False
        widened = False
        for i in range(r["a"], r["b"]):
            line = lines[i]
            if line.lstrip().startswith("#"):
                continue
            new = line
            m = RE_ITEM_LINE.match(new)
            if m and wide:
                new = m.group(1) + NUMBER_WIDE + (("  " + m.group(3)) if m.group(3) else "")
                widened = True
            elif RE_FLOW_ITEM.search(new) and wide:
                new = RE_FLOW_ITEM.sub(lambda mm: mm.group(1) + NUMBER_WIDE + mm.group(3), new)
                widened = True
            else:
                new = RE_SYMBOLS_TOKEN.sub("$number", new)
            new = RE_SYMBOLS_TYPE.sub(r"\1number\2", new)
            if new != line:
                lines[i] = new
                changed = True
        if changed:
            note = "bottom 行: $symbols -> $number" + ("(加宽为功能键宽度)" if widened else "")
            if wide and not widened:
                note += " (字符串写法无法加宽, 宽度保持默认)"
            return "\n".join(lines), "changed", note
        block = "\n".join(l for l in lines[r["a"]:r["b"]] if not l.lstrip().startswith("#"))
        if RE_NUMBER.search(block):
            return text, "already", "bottom 行已有 $number"
        raise Skip("bottom 行里没有 $symbols")

    # ------------------------------------------------ 情况 B: 用的是默认底行, 需要补一行
    if not letters:
        raise Skip("没有 letters 行")

    rows_text = "\n".join(l for l in lines[start:end] if not l.lstrip().startswith("#"))
    if RE_SWITCH_KEYS.search(rows_text):
        raise Skip("切换键 ($symbols/$alphabet/$number) 不在 bottom 行里, 不处理")
    explicit = bool(RE_SHIFT_DELETE.search(rows_text))

    last_row = rows[-1]
    insertions = []  # (index, line) 按下标从大到小插入

    bottom_line = " " * ri + "- bottom: " + default_bottom(wide)
    insertions.append((content_end(lines, last_row["a"], last_row["b"]), bottom_line))

    if not explicit:
        lr = letters[-1]
        li, colon_end, rest = lr["keys"]["letters"]
        body = rest.strip()
        if body == "" or body.startswith("#"):
            # 块状列表
            nxt = next((i for i in range(li + 1, lr["b"]) if not is_blank_or_comment(lines[i])), None)
            if nxt is None or not lines[nxt].lstrip().startswith("-"):
                raise Skip("字母行是块状列表但格式不认识")
            item_indent = indent_of(lines[nxt])
            last_content = nxt
            for i in range(nxt, lr["b"]):
                l = lines[i]
                if is_blank_or_comment(l):
                    continue
                ind = indent_of(l)
                if ind > item_indent or (ind == item_indent and l.lstrip().startswith("-")):
                    last_content = i
                else:
                    break
            insertions.append((last_content + 1, " " * item_indent + "- $delete"))
            insertions.append((nxt, " " * item_indent + "- $shift"))
        else:
            lines[li] = lines[li][:colon_end] + wrap_inline_value(rest)

    for idx, new_line in sorted(insertions, key=lambda t: -t[0]):
        lines.insert(idx, new_line)

    note = "补上显式 bottom 行 ($number)" + ("" if explicit else ", 并在最后一行字母加 $shift/$delete")
    return "\n".join(lines), "changed", note


# ------------------------------------------------------------------ 文件处理
def find_repo_root(start=None) -> Path:
    """未指定 --root 时: 从当前目录向上找含 .git 的目录 (脚本放在 .github/patches/ 下也能从任意位置运行)。"""
    start = Path(start or Path.cwd()).resolve()
    for c in [start, *start.parents]:
        if (c / ".git").exists():
            return c
    return start


def find_layout_files(root: Path):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for fn in sorted(filenames):
            if fn.lower().endswith((".yaml", ".yml")):
                yield Path(dirpath) / fn


def main():
    ap = argparse.ArgumentParser(description="让 ?123 键直接进入数字键盘")
    ap.add_argument("--root", default=None, help="仓库根目录 (默认: 自动向上寻找含 .git 的目录)")
    ap.add_argument("--dry-run", action="store_true", help="只显示将要修改的文件, 不写入")
    ap.add_argument("--only", help="只处理路径匹配该正则的文件 (默认: 中文 zh_qwerty + 英文 Default/qwerty)")
    ap.add_argument("--all", action="store_true", help="处理所有字母布局 (忽略默认的中英文限制)")
    ap.add_argument("--exclude", help="跳过路径匹配该正则的文件")
    ap.add_argument("--no-wide", action="store_true", help="不把数字键盘切换键加宽 (保持 $number 的默认宽度)")
    ap.add_argument("-v", "--verbose", action="store_true", help="同时显示跳过/已处理的文件")
    args = ap.parse_args()

    root = Path(args.root).resolve() if args.root else find_repo_root()
    if args.only:
        only = re.compile(args.only)
    elif args.all:
        only = None
    else:
        only = re.compile(DEFAULT_ONLY)
    exclude = re.compile(args.exclude) if args.exclude else None

    candidates = []
    for p in find_layout_files(root):
        try:
            raw = p.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            continue
        if re.search(r"^rows\s*:", raw, re.M) and re.search(r"^name\s*:", raw, re.M):
            candidates.append((p, raw))

    if not candidates:
        print("没有找到任何键盘布局 YAML (含 name: 和 rows: 的文件)。")
        print("如果布局在 git 子模块里, 请先: git submodule update --init -- <布局子模块路径>")
        print("(用 `git config -f .gitmodules --get-regexp 'path|url'` 查看子模块路径)")
        return 1

    n_changed = n_already = n_skipped = 0
    matched = 0
    for p, raw in candidates:
        rel = p.relative_to(root).as_posix()
        if only and not only.search(rel):
            continue
        if exclude and exclude.search(rel):
            continue
        matched += 1

        crlf = "\r\n" in raw
        text = raw.replace("\r\n", "\n")
        try:
            new_text, status, note = patch_text(text, wide=not args.no_wide)
        except Skip as e:
            n_skipped += 1
            if args.verbose:
                print(f"[跳过]   {rel}  ({e})")
            continue

        if status == "already":
            n_already += 1
            if args.verbose:
                print(f"[已处理] {rel}")
            continue

        n_changed += 1
        print(f"[{'将修改' if args.dry_run else '已修改'}] {rel}  ({note})")
        if not args.dry_run:
            if crlf:
                new_text = new_text.replace("\n", "\r\n")
            p.write_bytes(new_text.encode("utf-8"))

    if matched == 0:
        print("没有匹配到任何布局文件 (默认只处理 Chinese/zh_qwerty.yaml 和 Default/qwerty.yaml;")
        print("可用 --only '正则' 指定, 或 --all 处理全部)。")
        return 1

    print(f"\n共 {matched} 个布局: {'将修改' if args.dry_run else '修改了'} {n_changed} 个, "
          f"已处理过 {n_already} 个, 跳过 {n_skipped} 个 (加 -v 查看明细)。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
