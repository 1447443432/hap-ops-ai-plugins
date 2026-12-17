"""Prepare one OPS record, or submit a matching, explicitly confirmed review."""

import argparse
import hashlib
import json
import re
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

from preview import plan


APP = "86892856-1fb7-4cee-b4a9-36caa9e8798a"
OPTIONS = ("品牌", "CPU", "镜像")


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", value):
        raise ValueError("请提供单个有效的 ID 或选项 key，不能传数组或拼接值")
    return value


def resolve_controls(controls, fields):
    if not isinstance(controls, list) or not all(isinstance(c, dict) for c in controls):
        raise ValueError("需要工作表的原始控件列表")
    ids, keys = {}, {}
    for name, value in fields.items():
        matches = [c for c in controls if c.get("controlName") == name]
        if len(matches) != 1:
            raise ValueError(f"{name} 控件缺失或重名")
        control = matches[0]
        ids[name] = identifier(control.get("controlId"))
        if name not in OPTIONS:
            continue
        options = control.get("options")
        if (control.get("type") not in (9, 11) or not isinstance(options, list)
                or not all(isinstance(o, dict) for o in options)):
            raise ValueError(f"{name} 需要单选控件及完整选项列表")
        flags = ("isDeleted", "isDelete", "disabled", "isDisabled", "isHidden")
        candidates = [o for o in options if o.get("value") == value
                      and not any(o.get(flag) for flag in flags)]
        if len(candidates) != 1:
            raise ValueError(f"{name} 无法唯一匹配启用选项 {value}")
        key = identifier(candidates[0].get("key"))
        if key.lower().startswith("add_") or sum(o.get("key") == key for o in options) != 1:
            raise ValueError(f"{name} 选项 key 重复或使用新增选项标记")
        keys[name] = key
    if len({v.lower() for v in ids.values()}) != len(fields):
        raise ValueError("控件 ID 重复")
    return ids, keys


def snapshot(data):
    if data["site"] != "https://meihua.mingdao.com":
        raise ValueError("请核对明道云站点")
    if data["app"] != APP or data["worksheet"] != "大镜像构建":
        raise ValueError("目标应用或工作表不符")
    if data["complete"] is not True or data["duplicates"] != []:
        raise ValueError("查重未完成或已有匹配记录")
    if not isinstance(data["reuse"], list):
        raise ValueError("请提供同源镜像复用记录 ID 列表")
    if not re.fullmatch(r"[0-9a-f]{40}", data["sha"]) or not re.fullmatch(r"[1-9][0-9]*", data["build"]):
        raise ValueError("请核对 Jenkins 构建编号和提交")
    if not data["image"]:
        raise ValueError("缺少已核验的源镜像")
    fields = plan(data["branch"], data["version"], data["cpu"], data["image"])["fields"]
    if "keys" in data or "ids" in data:
        raise ValueError("请使用最新工作表控件数据，禁止手填 ID 和选项 key")
    ids, keys = resolve_controls(data["controls"], fields)
    return {
        "profile": identifier(data["profile"]), "account": identifier(data["account"]),
        "org": identifier(data["org"]), "site": data["site"],
        "app": APP, "sheet": identifier(data["sheet"]), "worksheet": data["worksheet"],
        "job": "ops", "branch": data["branch"], "build": data["build"], "sha": data["sha"],
        "duplicates": [], "reuse": sorted(identifier(row) for row in data["reuse"]),
        "fields": fields, "ids": ids, "keys": keys, "fillDefaults": False,
    }


def digest(review):
    return hashlib.sha256(json.dumps(review, sort_keys=True).encode()).hexdigest()


def receipt(ticket):
    if not re.fullmatch(r"[a-f0-9]{32}", ticket):
        raise ValueError("确认单编号无效")
    return Path(tempfile.gettempdir()) / ("ops-image-review-" + ticket)


def prepare(data):
    review = snapshot(data)
    ticket = secrets.token_hex(16)
    # Persist only the digest across turns, never account data or credentials.
    with receipt(ticket).open("x", encoding="ascii") as out:
        out.write(digest(review))
    return {"ticket": ticket, "review": review}


def submit(data, ticket, reply):
    if reply != "确认创建":
        raise ValueError("尚未获得明确的创建确认")
    path = receipt(ticket)
    expected = path.read_text(encoding="ascii")
    # Only one caller can consume this receipt, including after an uncertain write.
    path.unlink()
    review = snapshot(data)
    if digest(review) != expected:
        raise ValueError("参数发生变化，请重新回显并确认")
    args = ["hap", "--profile", review["profile"], "--json", "worksheet", "record",
            "create", review["sheet"], "--app-id", APP, "--no-defaults"]
    for name, value in review["fields"].items():
        if name in OPTIONS:
            value = review["keys"][name]
        elif isinstance(value, bool):
            value = int(value)
        args.extend(["-f", f"{review['ids'][name]}={value}"])
    return subprocess.run(args, check=True).returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("prepare")
    discard = actions.add_parser("discard")
    discard.add_argument("--ticket", required=True)
    create = actions.add_parser("submit")
    create.add_argument("--ticket", required=True)
    create.add_argument("--reply", required=True)
    args = parser.parse_args()
    try:
        if args.action == "discard":
            receipt(args.ticket).unlink(missing_ok=True)
            return 0
        data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
        if args.action == "prepare":
            print(json.dumps(prepare(data), ensure_ascii=False, indent=2))
            return 0
        return submit(data, args.ticket, args.reply)
    except subprocess.CalledProcessError:
        parser.error("创建结果需查重核实，禁止自动重试")
    except (KeyError, TypeError, OSError, ValueError) as exc:
        parser.error(str(exc) if isinstance(exc, ValueError) else "输入或确认单无效，请重新核实")


if __name__ == "__main__":
    sys.exit(main())
