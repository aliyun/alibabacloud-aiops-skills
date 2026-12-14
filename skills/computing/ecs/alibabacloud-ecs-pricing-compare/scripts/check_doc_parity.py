#!/usr/bin/env python3
"""文档↔代码结构性一致探针：列规格以渲染器为准，文档只查结构（锚点、禁写清单单一副本、无悬空指针）。

中文伴读件已删（无运行时消费者），文档侧只查英文正本；渲染器仍是双语，
因为对客答案要出中文，所以渲染器的 zh/en 列规格与确认标签照查。
"""
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EN = os.path.join(ROOT, "references", "reporting-rules.md")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import report_render as RR  # noqa: E402


def read(path):
    with io.open(path, encoding="utf-8") as fh:
        return fh.read()


def cols(header):
    return [c.strip() for c in header.strip().strip("|").split("|")]


def main():
    failures = []
    en = read(EN)

    for name, expect in (("QUOTE_HEADER", 7), ("COMPARE_HEADER", 11)):
        table = getattr(RR, name)
        zh_cols, en_cols = cols(table["zh"]), cols(table["en"])
        if len(zh_cols) != expect or len(en_cols) != expect:
            failures.append("%s column count zh=%d en=%d expect=%d"
                            % (name, len(zh_cols), len(en_cols), expect))
        if [c for c in zh_cols if not c] or [c for c in en_cols if not c]:
            failures.append("%s has an empty column name" % name)

    # 列规格只允许有一个载体：渲染器。文档里再出现表头字面量就是冗余副本。
    for name in ("QUOTE_HEADER", "COMPARE_HEADER"):
        literal = getattr(RR, name)["en"].strip().strip("|")
        if literal in en:
            failures.append("en doc still duplicates the %s literal" % name)

    if "The after-table notes and the footer are all emitted by the template" not in en:
        failures.append("template-owned after-table anchor missing in en")
    # 禁令类句子是承重的：删掉它们，模型就会把用户裁掉的句子自撰回来（0.0.43 g5 实证）。
    ban_en = ("the campaign-asymmetry sentence", "the unknown-leg sentence", "the sold-out recap",
              "the SP share sentence", "the by-zone breakdown", "the default-disk-unchecked sentence",
              "the rate source", "the taken rate column", "unconfigured combinations",
              "the meaning of a 10.00 rate", "the data-disk scope", "disk-tier breakdowns",
              "the payable-whether-used commitment reminder", "deduction-takes-the-smaller",
              "no-stacking", "never-above-pay-as-you-go")
    en_flat = re.sub(r"\s+", " ", en)
    for token in ban_en:
        if token not in en_flat:
            failures.append("ban-list entry %r missing in en" % token)
    if "`display`" not in en:
        failures.append("display mirror not documented in en")

    # 禁写清单只允许有一个副本（rules）。SKILL 指过来，不再抄；抄了就会改一处漏一处。
    skill_en = read(os.path.join(ROOT, "SKILL.md"))
    if "never-above-pay-as-you-go" in skill_en:
        failures.append("SKILL still copies the ban list instead of pointing at reporting-rules")
    if "reporting-rules.md section 1" not in skill_en:
        failures.append("SKILL does not point at the single ban-list copy")

    # 小时数只留 JSON（用户裁定 2026-12-07）：rules 必须写明基线不带小时数，
    # 且点名客户 explicit 问口径时才出那句——否则这条裁定没有载体。
    if "the baseline carries no hour counts" not in en:
        failures.append("rules do not state that the baseline carries no hour counts")
    if "term conversion uses 720 hours per month and 8760 hours per year" not in en:
        failures.append("rules lost the explicit-ask convention example")

    # 每个 flag 都要有 help：related-commands 让 agent 以 --help 为准，空 help 等于没写。
    import argparse
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "ecs_price_cli", os.path.join(ROOT, "scripts", "ecs_price_cli.py"))
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    subs = [a for a in cli.build_parser()._actions
            if isinstance(a, argparse._SubParsersAction)]
    checked = 0
    for act in subs:
        for name, sp in act.choices.items():
            for a in sp._actions:
                if not a.option_strings or a.dest == "help":
                    continue
                checked += 1
                flag = a.option_strings[0]
                if not (a.help or "").strip():
                    failures.append("%s %s has no help text" % (name, flag))
                elif isinstance(a, argparse._AppendAction) and "repeatable" not in a.help:
                    failures.append("%s %s is repeatable but its help does not say so" % (name, flag))

    # 确认标签必须覆盖客户能确认的维度，否则 --user-confirmed 传了也被静默丢弃。
    need = {"region", "zone", "instance-type", "instance-family", "platform", "image-id",
            "sp-type", "sp-pay-mode", "sp-cycle", "scope", "term", "payment-options",
            "charge-types", "durations", "quantity", "sample-instance-types",
            "spot-strategy", "spot-price-limit", "spot-duration",
            "system-disk-category", "system-disk-size", "system-disk-pl",
            "bandwidth-mbps", "internet-charge-type"}
    for lang in ("zh", "en"):
        miss = sorted(need - set(RR.CONFIRM_LABEL[lang]))
        if miss:
            failures.append("CONFIRM_LABEL[%s] missing %s" % (lang, ",".join(miss)))

    # 删掉的中文伴读件不得留下悬空指针，否则 agent 会去读一个不存在的文件。
    for dirpath, _dirs, files in os.walk(ROOT):
        if ".git" in dirpath:
            continue
        for fn in files:
            if not fn.endswith((".md", ".py", ".yaml", ".json", ".jsonc")):
                continue
            path = os.path.join(dirpath, fn)
            for m in re.finditer(r"[\w./-]*\.zh-CN\.md", read(path)):
                failures.append("dangling zh-CN pointer %s in %s"
                                % (m.group(0), os.path.relpath(path, ROOT)))

    # 平台包装硬要求：SKILL.md 正文少于 500 行。安装时平台会注入一段
    # <!-- a1-skill:refs --> 标记包裹的可观测埋点块（实测 26 行），按标记排除，
    # 否则仓库 498 绿、安装件 524 恒红（0.0.70 的章节数门禁踩过同一个坑）。
    authored = re.sub(r"<!-- a1-skill:refs -->.*?<!-- /a1-skill:refs -->", "",
                      skill_en, flags=re.S)
    skill_lines = len([l for l in authored.split("\n") if l.strip()])
    if skill_lines >= 500:
        failures.append("SKILL.md authored content is %d lines, must be under 500" % skill_lines)
    # 平台静态规范检测按整文件 raw 行数卡 500，且实测比 wc -l 多计 1 行（仓库 503 → 报 504），
    # 与上面的非空正文口径不是一回事；仓库侧留余量卡 495，避免再踩线。
    raw_lines = len(skill_en.split("\n"))
    if raw_lines > 495:
        failures.append("SKILL.md raw file is %d lines; the platform static scan caps 500 and counts "
                        "one line more than wc -l" % raw_lines)

    if failures:
        print("parity failed:")
        for item in failures:
            print(" -", item)
        return 1
    print("parity ok: quote 7 cols, comparison 11 cols (renderer zh+en), anchors present, no doc copy, "
          "ban list single-sourced (%d), hours-internal rule, %d flags all documented, no dangling zh pointer, "
          "SKILL %d authored / %d raw lines"
          % (len(ban_en), checked, skill_lines, raw_lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())