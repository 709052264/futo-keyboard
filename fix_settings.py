#!/usr/bin/env python3
"""删除重复的 Import Rime Dictionary 设置项。
加 --slim 时，CI 只拉取编译需要的依赖（需先运行过 fix_rime_deps.py）。
放在仓库根目录运行：python3 fix_settings.py [--slim]
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
KOTLIN = ROOT / "java/src/org/futo/inputmethod/engine/general/ChineseIME.kt"
WORKFLOW = ROOT / ".github/workflows/Build_arm64.yml"
BLOCK = re.compile(
    r"^ {12}UserSetting\(R\.string\.chinese_setting_import_dictionary\) \{\r?\n"
    r".*?^ {12}\},[ \t]*\r?\n(?:[ \t]*\r?\n)?",
    re.M | re.S,
)
OLD = "          git submodule update --init --recursive --depth 1\n"
NEW = """          J=app/src/main/jni
          git submodule update --init --depth 1 $J/librime $J/librime-lua \\
            $J/librime-lua-deps $J/librime-octagram $J/librime-predict $J/snappy
          git -C $J/librime submodule update --init --depth 1 \\
            deps/leveldb deps/marisa-trie deps/opencc deps/yaml-cpp
"""


def main():
    if not KOTLIN.is_file():
        sys.exit("错误：请把脚本放在仓库根目录")

    code = KOTLIN.read_bytes().decode("utf-8")
    blocks = list(BLOCK.finditer(code))
    if len(blocks) > 1:
        for m in reversed(blocks[1:]):
            code = code[:m.start()] + code[m.end():]
        KOTLIN.write_bytes(code.encode("utf-8"))
    print(f"删除了 {max(len(blocks) - 1, 0)} 个重复项")

    if "--slim" in sys.argv:
        text = WORKFLOW.read_text("utf-8")
        if OLD in text:
            WORKFLOW.write_text(text.replace(OLD, NEW), "utf-8")
            print("workflow: 已改为只拉取需要的依赖")
        elif "J=app/src/main/jni" in text:
            print("workflow: 已经修改过")
        else:
            sys.exit("错误：workflow 里没有找到依赖拉取命令")


if __name__ == "__main__":
    main()
