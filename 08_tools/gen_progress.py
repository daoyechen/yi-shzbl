#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从台账生成项目进度表，避免手改漂移。

只读数据源：
  50_data/52_l1_assembly/{shanghan,jingui}/viewer_data.json   条数 / 版本 / 句数
  50_data/51_notes/00_注本清单.csv                            注本归属（宋本→SH、赵开美本→JG）
  50_data/51_notes/<id>/notes.json                            条注 / 笔记 实数
  30_dispatch/31_注释本/*_派发包.zip                          在途包
  10_material/15_catalog/02_H04_交付_20261121/C1_子书目.json  backlog

写入：
  README.md            <!-- PROGRESS:BEGIN --> … <!-- PROGRESS:END -->
  00_base/项目进度.md   <!-- AUTO:*:BEGIN --> … <!-- AUTO:*:END -->

用法：
  python3 08_tools/gen_progress.py           # 写入
  python3 08_tools/gen_progress.py --check   # 只比对；不一致退出 1
"""
import csv
import json
import re
import sys
from datetime import date
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
L1 = BASE / "50_data/52_l1_assembly"
NOTES = BASE / "50_data/51_notes"
DISP = BASE / "30_dispatch/31_注释本"
C1 = BASE / "10_material/15_catalog/02_H04_交付_20261121/C1_子书目.json"
README = BASE / "README.md"
PROGRESS = BASE / "00_base/项目进度.md"


def fmt(n):
    return f"{n:,}"


def load_l1(zone):
    d = json.loads((L1 / zone / "viewer_data.json").read_text(encoding="utf-8"))
    items = d["items"]
    vers = d.get("vers") or []
    return {
        "items": len(items),
        "vers": vers,
        "sents": sum(len(it.get("sent") or []) for it in items),
        "pians": len({it.get("pian") for it in items if it.get("pian")}),
    }


def load_notes():
    rows = list(csv.DictReader((NOTES / "00_注本清单.csv").open(encoding="utf-8-sig")))
    stat = {"SH": {"n": 0, "tiao": 0, "biji": 0}, "JG": {"n": 0, "tiao": 0, "biji": 0}}
    missing = []
    unknown = []
    for r in rows:
        nid = (r.get("注本ID") or "").strip()
        if not nid:
            continue
        p = NOTES / nid / "notes.json"
        if not p.exists():
            missing.append(nid)
            continue
        arr = json.loads(p.read_text(encoding="utf-8"))
        tiao = sum(1 for x in arr if (x.get("scope") or "tiao") == "tiao")
        target = r.get("所注版本") or ""
        side = "JG" if "赵开美" in target else ("SH" if "宋本" in target else None)
        if side is None:
            unknown.append((nid, target))
            continue
        stat[side]["n"] += 1
        stat[side]["tiao"] += tiao
        stat[side]["biji"] += len(arr) - tiao
    return stat, missing, unknown


def load_inflight():
    out = []
    for zp in sorted(DISP.glob("*_派发包.zip")):
        parts = zp.stem.replace("_派发包", "").split("_")
        code = "_".join(parts[:2]) if len(parts) >= 2 and parts[0].isdigit() else zp.stem
        book = zp.stem.replace("_派发包", "")
        task = DISP / zp.stem.replace("_派发包", "") / "任务书.md"
        side = "SH"
        if task.exists():
            text = task.read_text(encoding="utf-8")
            m = re.search(r"^#\s*注本结构化任务书\s*·\s*(.+?)\s*$", text, re.M)
            if m:
                book = m.group(1)
            if "赵开美" in text and "宋本《伤寒论》" not in text:
                side = "JG"
        out.append({"code": code, "book": book, "zip": zp.name, "side": side})
    return out


def load_backlog():
    d = json.loads(C1.read_text(encoding="utf-8"))
    subs = [s for it in d.get("items", []) for s in it.get("子书", [])]
    kw = ("伤寒", "金匮", "仲景")
    rel = [s for s in subs if any(k in (s.get("书名", "") + s.get("注家", "")) for k in kw)]
    return {"total": len(subs), "related": len(rel)}


def collect():
    sh, jg = load_l1("shanghan"), load_l1("jingui")
    notes, missing, unknown = load_notes()
    inflight = load_inflight()
    backlog = load_backlog()
    return {"sh": sh, "jg": jg, "notes": notes, "missing": missing,
            "unknown": unknown, "inflight": inflight, "backlog": backlog}


def version_line(s, kind):
    vers = s["vers"]
    if kind == "SH":
        ancient = [v for v in vers if v != "倪本"]
        txt = f"宋本底本 + {len(ancient)} 古本对照"
        if "倪本" in vers:
            txt += " + 倪本"
        return txt, len(vers) + 1
    return f"赵开美底本 + {len(vers)} 对照", len(vers) + 1


def render_l1(d):
    sh, jg = d["sh"], d["jg"]
    sh_c, sh_t = version_line(sh, "SH")
    jg_c, jg_t = version_line(jg, "JG")
    rows = [
        "| 书 | 编号空间 | 条数 | 结构 | 版本数（含底本） | 完成度 |",
        "|---|---|---:|---|---:|---|",
        f"| 《伤寒论》 | SH | {fmt(sh['items'])} | 条级；条内句级 {fmt(sh['sents'])} 句 "
        f"| **{sh_t}**（{sh_c}） | {sh_t} / {sh_t} |",
        f"| 《金匮要略》 | JG | {fmt(jg['items'])} | {jg['pians']} 篇；条内句级 {fmt(jg['sents'])} 句 "
        f"| **{jg_t}**（{jg_c}） | {jg_t} / {jg_t} |",
        f"| 合计 | — | **{fmt(sh['items'] + jg['items'])}** | — | **{sh_t + jg_t}** "
        f"| **{sh_t + jg_t} / {sh_t + jg_t}** |",
    ]
    return "\n".join(rows)


def render_l2(d):
    n = d["notes"]
    done = n["SH"]["n"] + n["JG"]["n"]
    tiao = n["SH"]["tiao"] + n["JG"]["tiao"]
    biji = n["SH"]["biji"] + n["JG"]["biji"]
    flight = len(d["inflight"])
    total = done + flight
    rows = [
        "| 书 | 注本 | 条注 | 笔记 | 站上可见 |",
        "|---|---:|---:|---:|---|",
        f"| SH · 伤寒论 | {n['SH']['n']} | {fmt(n['SH']['tiao'])} | {fmt(n['SH']['biji'])} | 是 |",
        f"| JG · 金匮要略 | {n['JG']['n']} | {fmt(n['JG']['tiao'])} | {fmt(n['JG']['biji'])} | 是 |",
        f"| 合计 | **{done}** | **{fmt(tiao)}** | **{fmt(biji)}** | — |",
        "",
        f"注本完成度：**{done} / {total}**"
        + (f"（另有 {flight} 包在途，见下）" if flight else "（无在途包）")
        + f"。待验书目里还有 {d['backlog']['total']} 个子书（{d['backlog']['related']} 个涉伤寒金匮）"
          "未分派，未计入分母。",
    ]
    return "\n".join(rows)


def render_dispatch(d):
    if not d["inflight"]:
        return "无在途包。"
    rows = ["| 包 | 书 | 状态 |", "|---|---|---|"]
    for p in d["inflight"]:
        rows.append(f"| {p['code']} | {p['book']} | 在途 |")
    return "\n".join(rows)


def render_readme(d):
    sh, jg, n = d["sh"], d["jg"], d["notes"]
    sh_c, sh_t = version_line(sh, "SH")
    jg_c, jg_t = version_line(jg, "JG")
    done = n["SH"]["n"] + n["JG"]["n"]
    tiao = n["SH"]["tiao"] + n["JG"]["tiao"]
    biji = n["SH"]["biji"] + n["JG"]["biji"]
    flight = len(d["inflight"])
    total = done + flight
    flight_sh = sum(1 for p in d["inflight"] if p["side"] == "SH")
    sh_total = n["SH"]["n"] + flight_sh
    sh_prog = f"{n['SH']['n']} / {sh_total}" + (f"（另 {flight_sh} 包在途）" if flight_sh else "")
    rows = [
        "> 一页看总量。本表由 `08_tools/gen_progress.py` 从台账生成，勿手改；"
        "完整版见 [`00_base/项目进度.md`](00_base/项目进度.md)。",
        "",
        "| 项 | 规模 | 已完成 | 进度 |",
        "|---|---:|---:|---:|",
        f"| 伤寒论 骨架（SH） | {fmt(sh['items'])} 条 · {sh_t} 版（{sh_c.replace('底本', '底')}） "
        f"| {sh_t} 版 | {sh_t} / {sh_t} |",
        f"| 金匮要略 骨架（JG） | {fmt(jg['items'])} 条 · {jg['pians']} 篇 · {jg_t} 版 "
        f"| {jg_t} 版 | {jg_t} / {jg_t} |",
        f"| 伤寒论 注本 | — | {n['SH']['n']} 部 / {fmt(n['SH']['tiao'])} 条注 / "
        f"{fmt(n['SH']['biji'])} 笔记 | {sh_prog} |",
        f"| 金匮要略 注本 | — | {n['JG']['n']} 部 / {fmt(n['JG']['tiao'])} 条注 / "
        f"{fmt(n['JG']['biji'])} 笔记 | {n['JG']['n']} / {n['JG']['n']} |",
        f"| 合计 | {fmt(sh['items'] + jg['items'])} 条 · {sh_t + jg_t} 版 "
        f"| **{done} 部注本 / {fmt(tiao)} 条注 / {fmt(biji)} 笔记** | 注本 {done} / {total} |",
        "",
        f"待验书目另有 {d['backlog']['total']} 个子书（{d['backlog']['related']} 个涉伤寒金匮）"
        "未分派，未计入分母。",
    ]
    return "\n".join(rows)


def replace_block(text, key, body, path):
    b, e = f"<!-- {key}:BEGIN -->", f"<!-- {key}:END -->"
    if b not in text or e not in text:
        sys.exit(f"{path} 缺标记 {b} / {e}")
    i, j = text.index(b), text.index(e)
    return text[:i + len(b)] + "\n" + body.rstrip() + "\n" + text[j:]


def build():
    d = collect()
    readme = README.read_text(encoding="utf-8")
    readme2 = replace_block(readme, "PROGRESS", render_readme(d), "README.md")

    prog = PROGRESS.read_text(encoding="utf-8")
    prog = replace_block(prog, "AUTO:L1", render_l1(d), "00_base/项目进度.md")
    prog = replace_block(prog, "AUTO:L2", render_l2(d), "00_base/项目进度.md")
    prog = replace_block(prog, "AUTO:DISPATCH", render_dispatch(d), "00_base/项目进度.md")
    prog = replace_block(
        prog, "AUTO:GAP_BACKLOG",
        f"待验书目 {d['backlog']['total']} 子书未分派（其中 {d['backlog']['related']} 个涉伤寒金匮）。",
        "00_base/项目进度.md")
    prog = re.sub(r"^更新时间：.*$", f"更新时间：{date.today().isoformat()}",
                  prog, count=1, flags=re.M)
    return d, readme, readme2, prog


def main():
    d, readme, readme2, prog = build()
    check = "--check" in sys.argv
    changed = []
    if readme2 != readme:
        changed.append("README.md")
        if not check:
            README.write_text(readme2, encoding="utf-8")
    if prog != PROGRESS.read_text(encoding="utf-8"):
        changed.append("00_base/项目进度.md")
        if not check:
            PROGRESS.write_text(prog, encoding="utf-8")

    sh, jg, n = d["sh"], d["jg"], d["notes"]
    print(f"SH {sh['items']} 条 / {len(sh['vers'])+1} 版 / {sh['sents']} 句")
    print(f"JG {jg['items']} 条 / {len(jg['vers'])+1} 版 / {jg['sents']} 句")
    print(f"注本 {n['SH']['n']}+{n['JG']['n']} 部 / "
          f"{n['SH']['tiao']+n['JG']['tiao']:,} 条注 / {n['SH']['biji']+n['JG']['biji']} 笔记")
    print(f"在途 {len(d['inflight'])}：{[p['code'] for p in d['inflight']]}")
    print(f"backlog 子书 {d['backlog']['total']}（涉伤寒金匮 {d['backlog']['related']}）")
    if d["missing"]:
        print(f"警告：台账有、notes.json 缺：{d['missing']}", file=sys.stderr)
    if d["unknown"]:
        print(f"警告：所注版本无法归侧：{d['unknown']}", file=sys.stderr)
    if check:
        if changed:
            print("不一致：" + "、".join(changed), file=sys.stderr)
            return 1
        print("一致")
        return 0
    print("已写入：" + ("、".join(changed) if changed else "无变化"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
