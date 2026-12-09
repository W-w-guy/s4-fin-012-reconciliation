# -*- coding: utf-8 -*-
"""打包 + 校验和。跨平台与自洽的坑在此一次性掐死：
  1) 文本换行 —— 上游一律 newline="\n" 写（见 tools/gen.py / build_docs.py）；
  2) SHA256SUMS 不列自身（列了 sha256sum -c 恒 1 条 FAIL），但**必须打进 zip**，
     否则买家解压后没有清单可校验；
  3) report/ 是打包时的运行快照（每次跑都变），**进 zip 供人看、不进校验和**；
  4) 下划线开头的临时件（_probe/_inj/_v2/_proposal…）一律不进包：
     用 TMP_PREFIX=("_",) 通配而不是逐个列举（列举法必然漏掉投标私有件）；
  5) zip 条目固定 date_time / create_system / STORED，使两侧字节可比。
"""
import hashlib
import os
import sys
import zipfile

SKIP_DIRS = {"__pycache__", ".git", ".pytest_cache"}
SKIP_SUMS_DIRS = {"report"}          # 只排除出校验和，仍打进 zip
SKIP_EXT = {".pyc", ".zip", ".log", ".xlsx"}
TMP_PREFIX = ("_",)
KEEP_NAMES = {"__init__.py", "__main__.py"}
# 仓库配置不是交付物：.gitignore 会随开发过程改动，录进校验和必然自相矛盾
# （买家解压后 sha256sum -c 报 FAILED，看起来像文件被篡改）。
SKIP_NAMES = {".gitignore", ".gitattributes", ".gitmodules"}
SUMS_NAME = "SHA256SUMS.txt"
FIXED_DT = (2026, 1, 1, 0, 0, 0)


def sha(path):
    h = hashlib.sha256()
    h.update(open(path, "rb").read())
    return h.hexdigest()


def walk(root):
    """返回 [(绝对路径, 相对路径)]，按相对路径排序，结果确定。"""
    out = []
    for dp, dns, fns in os.walk(root):
        dns[:] = sorted(d for d in dns if d not in SKIP_DIRS)
        for fn in sorted(fns):
            if fn in KEEP_NAMES:
                pass
            elif fn.startswith(TMP_PREFIX) or fn == SUMS_NAME or fn in SKIP_NAMES:
                continue
            rel = os.path.relpath(os.path.join(dp, fn), root).replace(os.sep, "/")
            ext = os.path.splitext(fn)[1]
            # .log 只在 report/ 下作为运行证据进包；包根的 _xxx.log 是临时件，一律不进
            if ext in SKIP_EXT and not (rel.startswith("report/") and ext == ".log"):
                continue
            out.append((os.path.join(dp, fn), rel))
    out.sort(key=lambda x: x[1])
    return out


def in_sums(rel):
    return not any(rel.startswith(d + "/") for d in SKIP_SUMS_DIRS)


def write_sums(root, items):
    sel = [(fp, rel) for fp, rel in items if in_sums(rel)]
    lines = ["%s  %s" % (sha(fp), rel) for fp, rel in sel]
    path = os.path.join(root, SUMS_NAME)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
        f.write("# 本文件不列出自身；report/ 为运行快照，进包但不参与校验。\n")
    return path, len(lines)


def build(root, zip_path):
    items = list(walk(root))
    non_ascii = [rel for _, rel in items if not rel.isascii()]
    if non_ascii:
        print("NON-ASCII FILENAME", non_ascii)
        return 2
    sums, n = write_sums(root, items)
    items = items + [(sums, SUMS_NAME)]
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_STORED) as z:
        for fp, rel in items:
            zi = zipfile.ZipInfo(rel, date_time=FIXED_DT)
            zi.create_system = 0
            zi.compress_type = zipfile.ZIP_STORED
            zi.external_attr = 0o600 << 16
            z.writestr(zi, open(fp, "rb").read())
    print("FILES %d  SHA256SUMS %d  ZIP %d bytes  sha256 %s"
          % (len(items), n, os.path.getsize(zip_path), sha(zip_path)))
    print("SELFTEST zip(%d) == sums(%d) + 1 + report(%d)? %s"
          % (len(items), n, len(items) - 1 - n, "OK" if len(items) == n + 1 + (len(items) - 1 - n) else "BAD"))
    return 0


def verify_sums(root):
    """返回 (条数, 不一致列表)。"""
    path = os.path.join(root, SUMS_NAME)
    n, bad = 0, []
    for ln in open(path, encoding="utf-8"):
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        n += 1
        h, _, rel = ln.partition("  ")
        fp = os.path.join(root, rel)
        if not os.path.exists(fp) or sha(fp) != h:
            bad.append(rel)
    return n, bad


if __name__ == "__main__":
    sys.exit(build(sys.argv[1], sys.argv[2]))
