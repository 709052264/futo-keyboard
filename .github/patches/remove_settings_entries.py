#!/usr/bin/env python3
"""
remove_settings_entries.py — 去掉 FUTO Keyboard 设置首页里的:
    * Update Notice   (顶部的更新提示卡片  ConditionalMigrateUpdateNotice)
    * Donation        (顶部的未付费提示卡片 ConditionalUnpaidNoticeWithNav, 以及 "Payment/Donate" 入口)
    * Help & Feedback (入口)
    * Credits         (入口)
  可选: --also-update-check 同时去掉 "Check for updates manually" 入口。

用法 (脚本放在 .github/patches/ 下, 可在仓库内任意目录运行):
    python3 .github/patches/remove_settings_entries.py --dry-run
    python3 .github/patches/remove_settings_entries.py
    python3 .github/patches/remove_settings_entries.py --also-update-check

特点:
  * 只改 Home.kt 一个文件; 每处替换要求锚点恰好匹配一次, 对不上就整体报错退出, 不写入任何内容
  * 幂等: 已经删除过的项会识别并跳过
  * 与 remove_swipe.py 的补丁互不冲突, 先后顺序都可以

注意:
  * 只是从设置首页拿掉入口, 对应的页面/路由仍然注册着, 不会因为别处还在跳转而崩溃。
  * "开发者选项" 是在 Help & Feedback 里连点版本号打开的, 去掉 Help 入口后无法再打开开发者设置
    (如果之前已经开启过, 设置首页仍会显示它)。
"""

import argparse
import sys
from pathlib import Path

HOME_KT = "java/src/org/futo/inputmethod/latin/uix/settings/pages/Home.kt"

# (说明, old, new, 目标已达成的判断(text -> bool), 是否可选)
PATCHES = [
    (
        "Update Notice 卡片",
        "            ConditionalMigrateUpdateNotice()\n",
        "",
        lambda t: "ConditionalMigrateUpdateNotice()" not in t,
        False,
    ),
    (
        "Donation 提示卡片",
        "            ConditionalUnpaidNoticeWithNav(navController)\n",
        "",
        lambda t: "ConditionalUnpaidNoticeWithNav(navController)" not in t,
        False,
    ),
    (
        "Donation / Payment 入口",
        "        //if(!isPaid) {\n"
        "        userSettingNavigationItem(\n"
        "            title = R.string.payment_screen_short_title,\n"
        "            style = NavigationItemStyle.HomePrimary,\n"
        "            navigateTo = \"payment\",\n"
        "            icon = R.drawable.dollar_sign,\n"
        "        ).copy(visibilityCheck = {\n"
        "            useDataStoreValue(IS_ALREADY_PAID) == false\n"
        "        }, appearInSearchIfVisibilityCheckFailed = false),\n"
        "        //}\n"
        "\n",
        "",
        lambda t: "R.string.payment_screen_short_title" not in t,
        False,
    ),
    (
        "Help & Feedback 入口",
        "        userSettingNavigationItem(\n"
        "            title = R.string.help_menu_title,\n"
        "            style = NavigationItemStyle.HomeSecondary,\n"
        "            navigateTo = \"help\",\n"
        "            icon = R.drawable.help_circle\n"
        "        ),\n"
        "\n",
        "",
        lambda t: "R.string.help_menu_title" not in t,
        False,
    ),
    (
        "Credits 入口",
        "\n"
        "        userSettingNavigationItem(\n"
        "            title = R.string.credits_menu_title,\n"
        "            style = NavigationItemStyle.MiscNoArrow,\n"
        "            navigateTo = \"credits\",\n"
        "        ),\n",
        "",
        lambda t: "R.string.credits_menu_title" not in t,
        False,
    ),
    (
        "Check for updates manually 入口 (--also-update-check)",
        "        userSettingNavigationItem(\n"
        "            title = R.string.settings_check_for_updates_manually,\n"
        "            style = NavigationItemStyle.Misc,\n"
        "            navigate = { nav -> nav.context.openManualUpdateCheck() }\n"
        "        ),\n"
        "\n",
        "",
        lambda t: "R.string.settings_check_for_updates_manually" not in t,
        True,
    ),
]


def find_repo_root(start=None) -> Path:
    """未指定 --root 时: 从当前目录向上找含 .git 的目录 (脚本放在 .github/patches/ 下也能从任意位置运行)。"""
    start = Path(start or Path.cwd()).resolve()
    for c in [start, *start.parents]:
        if (c / ".git").exists():
            return c
    return start


def main():
    ap = argparse.ArgumentParser(description="Remove update notice / donation / help / credits from settings")
    ap.add_argument("--root", default=None, help="仓库根目录 (默认: 自动向上寻找含 .git 的目录)")
    ap.add_argument("--dry-run", action="store_true", help="只检查, 不写入")
    ap.add_argument("--also-update-check", action="store_true",
                    help='同时去掉 "Check for updates manually" 入口')
    args = ap.parse_args()

    root = Path(args.root).resolve() if args.root else find_repo_root()
    path = root / HOME_KT
    if not path.is_file():
        print(f"在 {root} 下找不到 {HOME_KT} (请用 --root 指定 app 仓库根目录)")
        return 2

    raw = path.read_bytes().decode("utf-8")
    crlf = "\r\n" in raw
    text = raw.replace("\r\n", "\n")

    ok = True
    changed = False
    print(f"[{HOME_KT}]")
    for desc, old, new, done, optional in PATCHES:
        if optional and not args.also_update_check:
            continue
        if done(text):
            print(f"  - {desc}: 已经不存在, 跳过")
            continue
        n = text.count(old)
        if n == 1:
            text = text.replace(old, new)
            changed = True
            print(f"  - {desc}: " + ("可删除" if args.dry_run else "已删除"))
        else:
            print(f"  !! {desc}: 锚点匹配了 {n} 次 (上游代码可能已变化)")
            ok = False

    if not ok:
        print("\n有锚点对不上, 没有修改任何文件。")
        return 1
    if changed and not args.dry_run:
        if crlf:
            text = text.replace("\n", "\r\n")
        path.write_bytes(text.encode("utf-8"))
        print("\n完成。")
    elif args.dry_run:
        print("\ndry-run 通过: 所有锚点都能匹配。")
    else:
        print("\n没有需要修改的内容。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
