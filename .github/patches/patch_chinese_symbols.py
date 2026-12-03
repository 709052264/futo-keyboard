#!/usr/bin/env python3
"""
patch_chinese_symbols.py — 中文输入模式下保留英文(ASCII)符号, 不再被 Rime 转成中文/全角标点
    例如  $ 不再变成 ¥,  , 不再变成 ，,  ? 不再变成 ？,  ( 不再变成 （ ...

原因:
  FUTO 的中文输入用的是 Rime (librime)。中文模式下每个按键都先交给 Rime,
  而 Rime 方案 (rime_ice) 里的 punctuator 会把半角符号映射成中文标点, 与键盘布局无关。

做法 (只改 engine/general/ChineseIME.kt 一个文件):
  * 键盘上按下 ASCII 符号 (非字母、非数字) 时, 不再交给 Rime, 直接提交原字符
  * 正在拼写 (灰色拼音框里有内容) 时按符号: 先让 Rime 提交当前第一候选, 再提交这个符号, 顺序不会错
  * 例外: 拼写过程中的单引号 ' 仍作为拼音分隔符 (xi'an) 交给 Rime
  * 字母、数字、空格、回车、退格等照旧交给 Rime (数字仍可用来选词)

用法 (脚本放在 .github/patches/ 下, 可在仓库内任意目录运行):
    python3 .github/patches/patch_chinese_symbols.py --dry-run
    python3 .github/patches/patch_chinese_symbols.py
    python3 .github/patches/patch_chinese_symbols.py --keep "/"   # 仍交给 Rime 处理的符号 (默认没有)

注意: 默认所有 ASCII 符号都不再走 Rime, 所以 rime_ice 里用 "/" 开头输入符号的功能 (如 /fh) 不可用。
      想保留这个功能可以加 --keep "/" (但此时单独按 / 在中文模式下仍会被转成 、)。

特点: 锚点必须恰好匹配一次, 对不上就整体报错退出, 不写入任何内容; 幂等, 重复运行会跳过。
"""

import argparse
import sys
from pathlib import Path

TARGET = "java/src/org/futo/inputmethod/engine/general/ChineseIME.kt"


def find_repo_root(start=None) -> Path:
    """未指定 --root 时: 从当前目录向上找含 .git 的目录 (脚本放在 .github/patches/ 下也能从任意位置运行)。"""
    start = Path(start or Path.cwd()).resolve()
    for c in [start, *start.parents]:
        if (c / ".git").exists():
            return c
    return start


def kt_string(s: str) -> str:
    """生成 Kotlin 字符串字面量"""
    out = []
    for ch in s:
        if ch in ('\\', '"', '$'):
            out.append("\\" + ch)
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


HELPERS_ANCHOR = "    private fun handlePassByMessage(x11Code: Int, mask: Int) {\n"


def helpers_block(keep: str) -> str:
    return f'''    // ---- 中文模式下保留 ASCII 符号 (不让 Rime 转成中文/全角标点, 如 $ -> ¥) ----
    private val keepInRime = {kt_string(keep)}
    private var pendingSymbol: String? = null

    private fun shouldBypassRime(code: Int): Boolean {{
        if (code !in 0x21..0x7E) return false
        val c = code.toChar()
        if (c.isLetterOrDigit()) return false
        if (keepInRime.indexOf(c) >= 0) return false
        // 拼写过程中的单引号是拼音分隔符 (xi'an), 交给 Rime
        if (c == '\\'' && !rime.preeditFlow.value.isEmpty()) return false
        return true
    }}

    private fun commitSymbolBypassingRime(code: Int) {{
        val symbol = String(Character.toChars(code))
        val pending = pendingSymbol
        if (pending != null) {{
            pendingSymbol = pending + symbol
            return
        }}
        if (rime.preeditFlow.value.isEmpty()) {{
            connect?.commitText(symbol, 1)
            return
        }}
        // 正在拼写: 先让 Rime 提交当前候选, 等它的 Commit 消息到达后再追加符号, 保证顺序
        pendingSymbol = symbol
        coroScope.launch {{
            rime.commitComposition()
            kotlinx.coroutines.delay(200)
            pendingSymbol?.let {{
                pendingSymbol = null
                connect?.commitText(it, 1)
            }}
        }}
    }}

'''


COMMIT_OLD = (
    "        is RimeMessage.Commit -> {\n"
    "            connect?.commitText(msg.value, 1)\n"
    "        }\n"
)
COMMIT_NEW = (
    "        is RimeMessage.Commit -> {\n"
    "            connect?.commitText(msg.value, 1)\n"
    "            pendingSymbol?.let {\n"
    "                pendingSymbol = null\n"
    "                connect?.commitText(it, 1)\n"
    "            }\n"
    "        }\n"
)

EVENT_OLD = (
    "                if(!editingState.active) {\n"
    "                    // Only update outside editing state. We cannot update inside editing state,\n"
)
EVENT_NEW = (
    "                if(!editingState.active) {\n"
    "                    if (event.mKeyCode == Event.NOT_A_KEY_CODE && shouldBypassRime(x11Code)) {\n"
    "                        commitSymbolBypassingRime(x11Code)\n"
    "                        return\n"
    "                    }\n"
    "                    // Only update outside editing state. We cannot update inside editing state,\n"
)


def main():
    ap = argparse.ArgumentParser(description="Keep ASCII symbols in Chinese (Rime) input mode")
    ap.add_argument("--root", default=None, help="仓库根目录 (默认: 自动向上寻找含 .git 的目录)")
    ap.add_argument("--dry-run", action="store_true", help="只检查, 不写入")
    ap.add_argument("--keep", default="", help="仍然交给 Rime 处理的符号, 例如 \"/\" (默认: 没有)")
    args = ap.parse_args()

    root = Path(args.root).resolve() if args.root else find_repo_root()
    path = root / TARGET
    if not path.is_file():
        print(f"在 {root} 下找不到 {TARGET} (请用 --root 指定 app 仓库根目录)")
        return 2

    raw = path.read_bytes().decode("utf-8")
    crlf = "\r\n" in raw
    text = raw.replace("\r\n", "\n")

    patches = [
        ("新增 shouldBypassRime / commitSymbolBypassingRime", HELPERS_ANCHOR,
         helpers_block(args.keep) + HELPERS_ANCHOR,
         lambda t: "private fun commitSymbolBypassingRime" in t),
        ("Rime 提交消息后补上待提交的符号", COMMIT_OLD, COMMIT_NEW,
         lambda t: COMMIT_NEW in t),
        ("按键事件: ASCII 符号直接提交, 不交给 Rime", EVENT_OLD, EVENT_NEW,
         lambda t: EVENT_NEW in t),
    ]

    print(f"[{TARGET}]")
    ok = True
    changed = False
    for desc, old, new, done in patches:
        if done(text):
            print(f"  - {desc}: 之前已经应用过, 跳过")
            continue
        n = text.count(old)
        if n == 1:
            text = text.replace(old, new)
            changed = True
            print(f"  - {desc}: " + ("可应用" if args.dry_run else "已应用"))
        else:
            print(f"  !! {desc}: 锚点匹配了 {n} 次 (上游代码可能已变化)")
            ok = False

    if not ok:
        print("\n有锚点对不上, 没有修改任何文件。")
        return 1
    if args.dry_run:
        print("\ndry-run 通过: 所有锚点都能匹配。")
        return 0
    if changed:
        if crlf:
            text = text.replace("\n", "\r\n")
        path.write_bytes(text.encode("utf-8"))
        print("\n完成。")
    else:
        print("\n没有需要修改的内容。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
