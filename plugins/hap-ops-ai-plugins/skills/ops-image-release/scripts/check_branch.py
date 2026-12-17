"""Check the requested OPS branch before a real build. Never push or start jobs."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

from preview import plan, verify_origin


def git(*args, missing=None):
    result = subprocess.run(["git", "--no-optional-locks", *args], stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, timeout=90)
    if result.returncode == 0:
        return result.stdout
    if result.returncode == missing:
        return b""
    raise ValueError(f"git {args[0]} 检查失败，请停止构建并核对仓库及访问权限")


def worktree_state():
    # Porcelain v2 includes the staged object IDs. Paths are relative to the root.
    status = git("status", "--porcelain=v2", "-z", "--no-renames",
                 "--untracked-files=all", "--ignore-submodules=none")
    digest = hashlib.sha256(status)
    if not status:
        return 0, digest.hexdigest()
    root = Path(os.fsdecode(git("rev-parse", "--show-toplevel").rstrip(b"\r\n")))
    entries = status.rstrip(b"\0").split(b"\0")
    for entry in entries:
        # Preserve spaces and newlines in filenames. Renames are emitted as D + A.
        split_at = {b"1": 8, b"u": 10, b"?": 1}.get(entry[:1])
        if not split_at:
            raise ValueError("无法识别工作区状态，停止构建")
        fields = entry.split(b" ", split_at)
        if len(fields) != split_at + 1:
            raise ValueError("工作区状态不完整，停止构建")
        if fields[0] != b"?" and fields[6 if fields[0] == b"u" else 5] == b"000000":
            continue  # No working-tree file after deletion.
        path = root / os.fsdecode(fields[-1])
        mode = path.lstat().st_mode
        # Untracked entries carry no mode in Git's porcelain output.
        digest.update((stat.S_IFMT(mode) | stat.S_IMODE(mode)).to_bytes(4, "big"))
        if stat.S_ISLNK(mode):
            digest.update(hashlib.sha256(os.fsencode(os.readlink(path))).digest())
        elif stat.S_ISREG(mode):
            content = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    content.update(chunk)
            digest.update(content.digest())
        else:
            raise ValueError("工作区包含变动的子仓库或特殊文件，无法完整核对差异")
    return len(entries), digest.hexdigest()


def check(branch):
    plan(branch, build_only=True)
    verify_origin()
    ref = "refs/heads/" + branch
    lines = git("ls-remote", "--heads", "--exit-code", "origin", ref, missing=2)
    matches = [line.split(b"\t")[0] for line in lines.splitlines()
               if line.endswith(b"\t" + ref.encode())]
    if len(matches) != 1 or not re.fullmatch(rb"[0-9a-f]{40}", matches[0]):
        raise ValueError("远端同名分支不存在或提交无法核实，停止构建")
    remote = matches[0].decode()
    local = git("rev-parse", "--verify", "--quiet", ref, missing=1).decode().strip()
    head = git("symbolic-ref", "--quiet", "HEAD", missing=1).decode().strip()
    changes, digest = worktree_state()
    ahead = behind = None
    if local == remote:
        state = "一致"
        ahead = behind = 0
    elif not local:
        state = "本地无同名分支"
    elif git("rev-parse", "--is-shallow-repository").strip() == b"true":
        state = "浅克隆，无法准确计算差异"
    else:
        # Obtain missing history without updating any branches or FETCH_HEAD.
        if not git("rev-parse", "--verify", "--quiet", remote + "^{commit}", missing=1):
            git("fetch", "--no-tags", "--no-write-fetch-head", "--no-recurse-submodules",
                "--refmap=", "origin", ref)
        counts = git("rev-list", "--left-right", "--count", local + "..." + remote)
        ahead, behind = map(int, counts.split())
        state = "分叉" if ahead and behind else "领先" if ahead else "落后"
    return {
        "branch": branch, "currentRef": head or None, "local": local or None,
        "remote": remote, "state": state, "ahead": ahead, "behind": behind,
        "changedPaths": changes, "worktreeDigest": digest,
        "decision": "ready" if local == remote and not changes and head == ref else "confirm",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--branch", help="预览时确定的目标分支")
    mode.add_argument("--check-push-target", action="store_true", help="仅在本地核对 origin 推送目标")
    args = parser.parse_args()
    try:
        if args.check_push_target:
            verify_origin(check_push=True)
            print("origin 推送目标核对通过")
            sys.exit(0)
        report = check(args.branch)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        parser.error(str(exc) if isinstance(exc, ValueError) else "无法完成 Git 检查，停止构建")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    sys.exit(0 if report["decision"] == "ready" else 3)
