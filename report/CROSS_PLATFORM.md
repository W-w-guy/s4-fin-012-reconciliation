# CROSS_PLATFORM — Windows 与 Ubuntu 双平台实跑对照

本文件是**运行记录快照**，数字全部取自两侧真实 stdout（见同目录 windows_run.log / ubuntu_run.log）。
包内文档一律不写自身 zip 的 sha256 —— 打包一次就变，写在包里必然自相矛盾。

## 环境

| | Windows | Ubuntu |
| --- | --- | --- |
| 版本 | Windows 10 (10.0.22631) | Linux 7.0.0-38-generic |
| Python | 3.11.7 | 3.12.3 |

## 读数对照（同一份交付件，两侧各自独立执行）

| 项 | Windows | Ubuntu | 判据 |
| --- | --- | --- | --- |
| SHA256SUMS 逐条复核 | 38/38 OK | 38/38 OK | 全 OK，0 条 FAILED |
| `tools/gen.py` | rc=0 | rc=0 | 退出码 0 |
| **gen 重跑后校验和** | **38/38 OK** | **38/38 OK** | **幂等：重跑生成器不改字节** |
| `tools/verify.py` | 38/38 PASS | 38/38 PASS | 逐条 AC 断言全绿 |
| `pytest tests` | 21 passed | 21 passed | 用例数相同 |
| `tools/mutate.py` | 7/7 被抓到 | 7/7 被抓到 | 改坏引擎 7 处，每处必须变红 |
| `tools/inject.py` | 10/10 被抓到 | 10/10 被抓到 | 改坏交付物 10 处，每处必须变红 |
| 注入后交付树只读 | sha256 未变 | sha256 未变 | 注入只在临时副本里做 |
| PII 扫描 | hits=0 | hits=0 | 判据是 0 命中（scanned 数随 report/ 产物增减而漂移，不作契约） |

## 跨平台一致性怎么比

**比规范化内容，不比 zip 字节。** zip 是容器，同一份源码在不同 zlib 实现下 deflate 结果不同，
跨平台 zip sha256 必然不同，拿它判「两边一致」是 100% 假阴性。

实际做法是两侧各跑一遍 `sha256sum -c`（等价于 `kitlib/pack.py::verify_sums`），
比的是**包内每个文件的 sha256 记录值与实际值是否全部对上**。这一项两侧都是 38/38 OK。

另有一条比 zip 字节更硬的证据：**重跑 `tools/gen.py` 之后校验和仍然 38/38 OK**，
说明生成器是幂等的、产物字节由代码决定，而不是靠「打包一次就固定」。

## 已知的平台差异（都不影响结论）

1. **PII scanned 数**：Windows 侧 report/ 下的运行日志文件数多于解压后的 Ubuntu 侧，
   扫描到的文件数因此两侧不同（本文件与日志本身也被计入）。判据是 `hits=0`，不是 scanned 数相等。
2. **xlsx 不在校验和里**：openpyxl 写出的 xlsx 是 zip 容器，内部条目带本地时间与
   create_system，同机连跑两次字节都不同。xlsx 完整打进交付包供人看，
   跨平台比对的是**单元格值**（`check` 里的 V14 逐格比对 JSON 与 xlsx）。
3. **Ubuntu 侧 pytest 版本更高**（9.x），`-q` 不给汇总行，故两侧都用
   `-v --no-header -p no:cacheprovider -o addopts=` 取 PASSED 行计数。

## 复现命令

```
python tools/gen.py            # 生成数据与文档
python tools/verify.py         # 38 条 AC 断言
python -m pytest tests -v --no-header -p no:cacheprovider -o addopts=
python tools/mutate.py         # 改坏引擎 7 处
python tools/inject.py         # 改坏交付物 10 处
python tools/make_zip.py       # 打包 + SHA256SUMS
```
