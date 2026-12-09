# -*- coding: utf-8 -*-
"""交付物注入测试：把**已交付的产物**改坏，校验链必须变红。

与 mutate.py 的分工：
  mutate.py  改 pkg/engine.py（规则），改完先跑 gen 让产物跟上，再断言；
  inject.py  改 docs/ 与 migrations/ 下**已经生成的交付物**，绝不跑 gen
             （跑了就把注入覆盖掉了，看起来像「断言太弱」实则注入被撤销）。

判据三条：
  1) 注入前先断言文件内容真的变了（没变 = INVALID，不算抓到）；
  2) 每次都在 tempfile 临时副本里做，交付树 sha256 前后必须一致；
  3) 注入后 verify 退出码非零，且 stdout 里必须出现 [FAIL] 行（只有非零码没有 FAIL 行 = WEAK）。
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERIFY = os.path.join("tools", "verify.py")


def _copy(src, dst):
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(
        "__pycache__", "*.zip", "report", ".pytest_cache", ".git"))


def _tree_hash(root):
    h = hashlib.sha256()
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in ("__pycache__", ".git", ".pytest_cache", "report")]
        for f in sorted(fn):
            if f.endswith((".zip", ".pyc", ".log")):  # .log 会被本进程持续写入，不能算进树指纹
                continue
            fp = os.path.join(dp, f)
            h.update(os.path.relpath(fp, root).replace(os.sep, "/").encode("utf-8"))
            h.update(open(fp, "rb").read())
    return h.hexdigest()


def _verify(cand):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    r = subprocess.run([sys.executable, VERIFY], cwd=cand, env=env,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (r.stdout or "") + (r.stderr or "")
    fails = [l for l in out.splitlines() if l.startswith("[FAIL]")]
    return r.returncode, fails, out


def _row(text, fid):
    for l in text.splitlines():
        if l.startswith(fid + ","):
            return l
    raise SystemExit("[FAIL] 找不到 %s 行，注入清单与产物不一致" % fid)


def build_injections():
    """返回 [(名称, 相对路径, 原文, 替换)]；原文一律取『完整一行』或唯一子串。"""
    csv_txt = open(os.path.join(ROOT, "docs", "expected_results.csv"), encoding="utf-8").read()
    p13, p14 = _row(csv_txt, "P13"), _row(csv_txt, "P14")
    p09 = _row(csv_txt, "P09")
    flows = open(os.path.join(ROOT, "docs", "flows.md"), encoding="utf-8").read().splitlines()
    p07_head = next(l for l in flows if l.startswith("## P07 "))
    return [
        # —— docs/expected_results.csv（期望表）——
        ("I01 期望表把 P09 的命中规则 R3 改成 R2（单格取值错）",
         "docs/expected_results.csv", p09, p09.replace(",R3,", ",R2,", 1)),
        ("I02 期望表删掉 P13 但复制 P14 补位（行数仍是 20，只有内容错）",
         "docs/expected_results.csv", p13, p14),
        ("I03 期望表把 P09 的组合长度 3 改成 2（表面合法、与候选矛盾）",
         "docs/expected_results.csv", p09, p09.replace('"I07,I08,I09",3', '"I07,I08,I09",2', 1)),
        # —— docs/api_spec.md（接口规格）——
        ("I04 接口规格删掉 422 状态码表那一行",
         "docs/api_spec.md",
         "| 422 | 业务校验失败 | 合计超过流水金额 / 单期超过未收金额 / 金额非正整数 / 同一请求重复分摊 / 空分摊 / operator 为空 |\n",
         ""),
        ("I05 接口规格不再写『合计超过流水金额』这条触发条件",
         "docs/api_spec.md",
         "| 422 | 业务校验失败 | 合计超过流水金额 / ", "| 422 | 业务校验失败 | "),
        # —— migrations/0001_init.sql（迁移）——
        ("I06 迁移把 payment_receipts 表改名（核销记录表消失）",
         "migrations/0001_init.sql",
         "CREATE TABLE payment_receipts (", "CREATE TABLE payment_receipts_old ("),
        ("I07 迁移去掉『核销合计不得超流水』兜底触发器",
         "migrations/0001_init.sql",
         "CREATE OR REPLACE FUNCTION trg_receipt_no_overflow()",
         "CREATE OR REPLACE FUNCTION trg_receipt_no_overflow_disabled()"),
        ("I08 迁移把金额列 BIGINT 改成 INTEGER（不再以分存）",
         "migrations/0001_init.sql", "amount_cents     BIGINT", "amount_cents     INTEGER"),
        # —— docs/flows.md（逐例判定说明）——
        ("I09 逐例说明删掉一个小节（20 → 19）",
         "docs/flows.md", p07_head, "## P07-removed"),
        ("I10 逐例说明不再写逐级判定（只留结论）",
         "docs/flows.md", "逐级判定：", "判定结论："),
    ]


def main():
    base_sha = _tree_hash(ROOT)
    injs = build_injections()
    print("交付物注入：%d 处，锚点一律完整一行；注入后**不跑 gen**（跑了会把注入覆盖掉）" % len(injs))
    caught = missed = invalid = weak = 0
    for name, rel, old, new in injs:
        tmp = tempfile.mkdtemp(prefix="inj_")
        cand = os.path.join(tmp, "c")
        _copy(ROOT, cand)
        fp = os.path.join(cand, rel.replace("/", os.sep))
        try:
            src = open(fp, encoding="utf-8").read()
        except FileNotFoundError:
            print("[INVALID] %s -> 目标文件不存在 %s" % (name, rel))
            invalid += 1
            continue
        if old not in src:
            print("[INVALID] %s -> 锚点没命中，注入本身失效（不是断言弱）" % name)
            invalid += 1
            continue
        new_src = src.replace(old, new, 1)
        if new_src == src:
            print("[INVALID] %s -> 替换后内容没变，注入无效" % name)
            invalid += 1
            continue
        open(fp, "w", encoding="utf-8", newline="\n").write(new_src)
        assert open(fp, encoding="utf-8").read() != src, "写入未生效"
        rc, fails, out = _verify(cand)
        if rc != 0 and fails:
            print("[ OK ] %s -> 被抓到 %s" % (name, fails[0][:110]))
            caught += 1
        elif rc != 0:
            print("[ WEAK ] %s -> 退出码 %d 但没有 [FAIL] 行（疑似断言器崩溃）" % (name, rc))
            weak += 1
        else:
            print("[FAIL] %s -> 未被抓到（verify 仍全绿）" % name)
            missed += 1
    after = _tree_hash(ROOT)
    same = (base_sha == after)
    print("[%s] 交付树全程只读（sha256 %s）" % ("PASS" if same else "FAIL",
                                            "未变" if same else "变了！"))
    bad = missed + invalid + weak + (0 if same else 1)
    print("INJECT %s（抓到 %d/%d，未抓 %d，失效 %d%s）" % (
        "PASS" if bad == 0 else "FAIL", caught, len(injs), missed, invalid,
        "" if weak == 0 else "，疑似崩溃 %d" % weak))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
