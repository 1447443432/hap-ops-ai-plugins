"""Render an offline OPS release plan. No network, credentials or writes."""

import argparse
import json
import re
import subprocess


def verify_origin(*, check_push=False):
    origin = subprocess.check_output(["git", "remote", "get-url", "origin"],
                                     stderr=subprocess.DEVNULL, encoding="utf-8").removesuffix("\n")
    user = r"(?:[^/@?#\\\s]+@)?"
    repo = (r"(?:git@sourcecode\.mingdao\.net:|"
            rf"https://{user}sourcecode\.mingdao\.net(?::443)?/|"
            rf"ssh://{user}sourcecode\.mingdao\.net(?::22)?/)"
            r"private/MDIS(?:\.git)?/?")
    if not re.fullmatch(repo, origin):
        raise ValueError("请在 OPS（private/MDIS）仓库中运行")
    if check_push:
        # Git can expand pushInsteadOf and push to multiple URLs for one remote.
        targets = subprocess.check_output(
            ["git", "remote", "get-url", "--push", "--all", "origin"],
            stderr=subprocess.DEVNULL, encoding="utf-8").splitlines()
        if len(targets) != 1 or not re.fullmatch(repo, targets[0]):
            raise ValueError("origin 推送目标不唯一或与 OPS 仓库不符，停止推送")


def current_branch():
    """Resolve the caller's MDIS checkout, never the plugin's own branch."""
    try:
        verify_origin()
        ref = subprocess.check_output(["git", "symbolic-ref", "--quiet", "HEAD"],
                                      stderr=subprocess.DEVNULL, encoding="utf-8").strip()
        if not ref.startswith("refs/heads/"):
            raise ValueError("请明确指定 OPS 分支")
        return ref[len("refs/heads/"):]
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError("无法确定 OPS 当前分支，请明确指定 --branch") from exc


def plan(branch, version=None, cpu="AMD64", image=None, *, build_only=False):
    # Git expands @{-1} to a previous checkout. Only accept literal branch names.
    if not isinstance(branch, str) or not branch or "\x00" in branch or "@{" in branch:
        raise ValueError("请填写有效的 Jenkins 分支名")
    try:
        subprocess.run(["git", "check-ref-format", "--branch", branch], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except subprocess.CalledProcessError as exc:
        raise ValueError("Git 分支名无效") from exc
    except OSError as exc:
        raise ValueError("无法运行本地 Git，请检查安装和 PATH") from exc
    if cpu not in ("AMD64", "ARM64"):
        raise ValueError("架构仅支持 AMD64 或 ARM64")
    jenkins = {"job": "ops", "GIT_BRANCH": branch}
    if build_only:
        if version is not None or image is not None:
            raise ValueError("仅构建时请移除 --version 和 --image")
        return {"mode": "offline-preview", "buildOnly": True,
                "jenkins": jenkins, "expectedCPU": cpu}
    if not isinstance(version, str) or not re.fullmatch(r"v?[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*)?", version):
        raise ValueError("请明确 OPS 发布版本，例如 v2.1.0-beta.1")
    if not version.startswith("v"):
        version = "v" + version
    if image is not None and (
        not re.fullmatch(r"hub\.mingdao\.com/private/ops:[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", image)
        or image.lower().endswith(":latest")
    ):
        raise ValueError("需要带有明确构建标签的 OPS 源镜像地址")
    return {
        "mode": "offline-preview",
        "jenkins": jenkins,
        "worksheet": "大镜像构建",
        "fields": {
            "品牌": "mingdao", "CPU": cpu, "镜像": "ops", "版本": version,
            "构建离线镜像": True, "镜像漏扫": False, "源镜像地址": image,
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--branch", help="默认使用当前 OPS 仓库的本地分支")
    parser.add_argument("--build-only", action="store_true", help="仅预览 Jenkins 构建，无需版本号")
    parser.add_argument("--version", help="完整发布预览必填，自动补全前缀 v")
    parser.add_argument("--cpu", default="AMD64", choices=["AMD64", "ARM64"])
    parser.add_argument("--image")
    try:
        args = parser.parse_args()
        if args.branch is None:
            args.branch = current_branch()
        print(json.dumps(plan(**vars(args)), ensure_ascii=False, indent=2))
    except ValueError as exc:
        parser.error(str(exc))
