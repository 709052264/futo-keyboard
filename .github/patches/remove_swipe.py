#!/usr/bin/env python3
"""
remove_swipe.py — 移除 FUTO Keyboard 的滑行输入 (swipe / glide typing)

用法 (脚本放在 .github/patches/ 下, 可在仓库内任意目录运行):
    python3 .github/patches/remove_swipe.py              # 应用第一步补丁
    python3 .github/patches/remove_swipe.py --dry-run    # 只检查锚点, 不写文件
    python3 .github/patches/remove_swipe.py --root PATH  # 指定仓库根目录

特点:
  * 每处替换都要求锚点 "恰好匹配一次", 否则直接报错退出 (不会悄悄改坏文件)
  * 幂等: 已经打过补丁的文件会被识别并跳过, 可以放心在 CI 里每次运行
  * 保留空格键 / 退格键左右滑动 (移动光标、切换语言) 功能, 不动 PointerTracker

第一步 (stage 1) 做的事:
  1. GestureEnabler.shouldHandleGesture() 恒为 false
     -> PointerTracker 里所有手势识别 / 轨迹 / onStartBatchInput 路径都不会进入
  2. Settings.readGestureInputEnabled() 恒为 false
  3. GeneralIME.isGestureHandlingAvailable() 恒为 false,
     并移除 GeneralIME 里两处 updateSwipeLayoutAndDictsIfNeeded 调用
  4. DictionaryFacilitatorImpl: 滑行模型的布局/词典更新直接返回, 并给 swipeDecoderDictionary 加空判断
  5. 设置首页移除 "Swipe Typing" 入口, 并取消注册 SwipeMenu 页面
"""

import argparse
import sys
from pathlib import Path

SRC = "java/src/org/futo/inputmethod"

# (相对路径, 说明, [(old, new), ...])
STAGE1 = []


def add(path, desc, pairs):
    STAGE1.append((path, desc, pairs))


# ---------------------------------------------------------------- 1. GestureEnabler
add(
    f"{SRC}/keyboard/internal/GestureEnabler.java",
    "GestureEnabler.shouldHandleGesture() 恒为 false",
    [(
        "    public boolean shouldHandleGesture() {\n"
        "        return mShouldHandleGesture;\n"
        "    }\n",
        "    public boolean shouldHandleGesture() {\n"
        "        // Swipe typing removed: never handle gesture input.\n"
        "        return false;\n"
        "    }\n",
    )],
)

# ---------------------------------------------------------------- 2. Settings
add(
    f"{SRC}/latin/settings/Settings.java",
    "Settings.readGestureInputEnabled() 恒为 false",
    [(
        "        return readFromBuildConfigIfGestureInputEnabled(res)\n"
        "                && prefs.getBoolean(PREF_GESTURE_INPUT, true);\n",
        "        // Swipe typing removed.\n"
        "        return false;\n",
    )],
)

# ---------------------------------------------------------------- 3. GeneralIME
add(
    f"{SRC}/engine/general/GeneralIME.kt",
    "GeneralIME: 不再提供手势输入, 不再更新滑行模型布局",
    [
        (
            "    override fun isGestureHandlingAvailable(): Boolean =\n"
            "        dictionaryFacilitator.hasAtLeastOneInitializedMainDictionary()\n",
            "    override fun isGestureHandlingAvailable(): Boolean = false\n",
        ),
        (
            "                updateSuggestions(SuggestedWords.INPUT_STYLE_TYPING)\n"
            "\n"
            "                dictionaryFacilitator.updateSwipeLayoutAndDictsIfNeeded(\n"
            "                    Settings.getInstance().current,\n"
            "                    helper.keyboardSwitcher.keyboard\n"
            "                )\n"
            "            }\n",
            "                updateSuggestions(SuggestedWords.INPUT_STYLE_TYPING)\n"
            "            }\n",
        ),
        (
            "        inputLogic.mWordComposer.setCombiners(layout.mainLayout.combiners)\n"
            "\n"
            "        dictionaryFacilitator.updateSwipeLayoutAndDictsIfNeeded(\n"
            "            Settings.getInstance().current,\n"
            "            helper.keyboardSwitcher.keyboard\n"
            "        )\n"
            "    }\n",
            "        inputLogic.mWordComposer.setCombiners(layout.mainLayout.combiners)\n"
            "    }\n",
        ),
    ],
)

# ---------------------------------------------------------------- 4. DictionaryFacilitatorImpl
add(
    f"{SRC}/latin/DictionaryFacilitatorImpl.java",
    "DictionaryFacilitatorImpl: 跳过滑行模型的布局/词典更新",
    [
        (
            "        sTriesAreInvalid = true;\n"
            "        swipeDecoderDictionary.invalidateTries();\n",
            "        sTriesAreInvalid = true;\n"
            "        if (swipeDecoderDictionary != null) swipeDecoderDictionary.invalidateTries();\n",
        ),
        (
            "    public void updateSwipeLayoutAndDictsIfNeeded(SettingsValues values, Keyboard keyboard) {\n"
            "        if(swipeDecoderDictionary == null) return;\n",
            "    public void updateSwipeLayoutAndDictsIfNeeded(SettingsValues values, Keyboard keyboard) {\n"
            "        // Swipe typing removed: nothing to update.\n"
            "        if(true) return;\n",
        ),
    ],
)

# ---------------------------------------------------------------- 5. 设置页入口
add(
    f"{SRC}/latin/uix/settings/pages/Home.kt",
    "设置首页: 移除 Swipe Typing 入口",
    [(
        "            icon = R.drawable.keyboard\n"
        "        ),\n"
        "\n"
        "        userSettingNavigationItem(\n"
        "            title = SwipeMenu.title,\n"
        "            style = NavigationItemStyle.HomePrimary,\n"
        "            navigateTo = SwipeMenu.navPath,\n"
        "            icon = R.drawable.swipe_icon\n"
        "        ),\n"
        "\n"
        "        userSettingNavigationItem(\n"
        "            title = R.string.prediction_settings_title,\n",
        "            icon = R.drawable.keyboard\n"
        "        ),\n"
        "\n"
        "        userSettingNavigationItem(\n"
        "            title = R.string.prediction_settings_title,\n",
    )],
)

add(
    f"{SRC}/latin/uix/settings/SettingsNavigator.kt",
    "SettingsNavigator: 取消注册 SwipeMenu 页面",
    [
        (
            "import org.futo.inputmethod.latin.uix.settings.pages.SwipeMenu\n"
            "import org.futo.inputmethod.latin.uix.settings.pages.TypingSettingsMenu\n",
            "import org.futo.inputmethod.latin.uix.settings.pages.TypingSettingsMenu\n",
        ),
        (
            "    LongPressMenu,\n"
            "    SwipeMenu,\n"
            "    PredictiveTextMenu,\n",
            "    LongPressMenu,\n"
            "    PredictiveTextMenu,\n",
        ),
    ],
)


# ================================================================== 引擎
def find_repo_root(start=None) -> Path:
    """未指定 --root 时: 从当前目录向上找含 .git 的目录 (脚本放在 .github/patches/ 下也能从任意位置运行)。"""
    start = Path(start or Path.cwd()).resolve()
    for c in [start, *start.parents]:
        if (c / ".git").exists():
            return c
    return start


def read_text(path: Path):
    raw = path.read_bytes().decode("utf-8")
    crlf = "\r\n" in raw
    return raw.replace("\r\n", "\n"), crlf


def write_text(path: Path, text: str, crlf: bool):
    if crlf:
        text = text.replace("\n", "\r\n")
    path.write_bytes(text.encode("utf-8"))


def apply_stage(patches, root: Path, write: bool, verbose: bool = True):
    """返回 (是否全部锚点 OK, 实际修改的文件数)。write=False 时只检查。"""
    ok = True
    changed_files = 0

    def say(msg):
        if verbose:
            print(msg)

    for rel, desc, pairs in patches:
        path = root / rel
        say(f"[{rel}]\n  {desc}")
        if not path.is_file():
            print(f"  !! 文件不存在: {path}")
            ok = False
            continue

        text, crlf = read_text(path)
        file_changed = False
        for i, (old, new) in enumerate(pairs, 1):
            n_old = text.count(old)
            if n_old == 1:
                text = text.replace(old, new)
                file_changed = True
                say(f"  - 补丁 {i}: " + ("已应用" if write else "锚点匹配, 可应用"))
            elif n_old == 0 and text.count(new) >= 1:
                say(f"  - 补丁 {i}: 之前已经应用过, 跳过")
            elif n_old == 0:
                print(f"  !! [{rel}] 补丁 {i}: 找不到锚点 (上游代码可能已变化)")
                ok = False
            else:
                print(f"  !! [{rel}] 补丁 {i}: 锚点匹配了 {n_old} 次, 不唯一")
                ok = False

        if write and ok and file_changed:
            write_text(path, text, crlf)
            changed_files += 1

    return ok, changed_files


def main():
    ap = argparse.ArgumentParser(description="Remove swipe typing from FUTO Keyboard")
    ap.add_argument("--root", default=None, help="仓库根目录 (默认: 自动向上寻找含 .git 的目录)")
    ap.add_argument("--dry-run", action="store_true", help="只检查, 不写入")
    ap.add_argument("--stage", type=int, default=1, choices=[1, 2],
                    help="1 = 禁用并移除入口 (默认); 2 = 删除死代码 (尚未提供)")
    args = ap.parse_args()

    if args.stage == 2:
        print("stage 2 (删除 Gesture*/SwipeDecoderDictionary 等类) 还没有提供, 请先完成 stage 1 的编译验证。")
        return 2

    root = Path(args.root).resolve() if args.root else find_repo_root()
    if not (root / "java" / "src").is_dir():
        print(f"{root} 看起来不是 FUTO Keyboard 仓库根目录 (找不到 java/src)")
        return 2

    # 先整体检查一遍: 全部锚点都 OK 才真正写入, 避免改一半
    ok, _ = apply_stage(STAGE1, root, write=False, verbose=args.dry_run)
    if not ok:
        print("\n有锚点对不上, 没有修改任何文件。")
        return 1
    if args.dry_run:
        print("\ndry-run 通过: 所有锚点都能匹配。")
        return 0

    _, n = apply_stage(STAGE1, root, write=True, verbose=True)
    print(f"\n完成: 修改了 {n} 个文件。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
