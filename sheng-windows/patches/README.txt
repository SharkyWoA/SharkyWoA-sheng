========================================================================
SharkyWoA 16GB 适配补丁（sheng / SM8550 / 小米平板 6S Pro 12.4）
========================================================================

两个补丁，分别对应两个仓库，基准是 2026-12-06 的 main 分支。

------------------------------------------------------------------------
0001-uefi-sheng-16gb-memory-map.patch     ->  UEFI-sheng
------------------------------------------------------------------------
Library/MemoryMapLib/MemoryMapLib.c
    新增 SHENG_16GB_MEMORY_MAP 分支：
      - 0xE7CB0000..0xF3800000 保持保留（沿用 12 GiB 已验证布局）
      - DRAM bank 1 low  = 0x880000000 + 0x39D00000
      - DRAM bank 1 high = 0x8C0000000 + 0x340000000  (13 GiB，上界 0xC00000000)
        合计约 15.7 GiB 映射、~14.9 GiB 可用

scripts/build_local.sh
    支持 SHENG_16GB_MEMORY_MAP=1（与 12GB 互斥），并在构建结束后
    额外产出 out_local/UEFI-sheng-16gb.img

.github/workflows/ci.yml
    在 8GB、12GB 之后追加一次 16GB 增量构建，打包 UEFI-sheng-16gb.img

README.md
    增加 "16 GiB memory map" 一节

------------------------------------------------------------------------
0002-sheng-installer-16gb-ram-variant.patch  ->  SharkyWoA-sheng
------------------------------------------------------------------------
installer/install.sh
    --ram 8|12|16；交互菜单 3 个选项；自动选择
    dist/UEFI-sheng-16gb.img

README.md
    内存版本说明更新为 8/12/16 三套

------------------------------------------------------------------------
应用
------------------------------------------------------------------------
    cd UEFI-sheng
    git apply /path/to/0001-uefi-sheng-16gb-memory-map.patch

    cd SharkyWoA-sheng
    git apply /path/to/0002-sheng-installer-16gb-ram-variant.patch

构建（需要作者自己的 winuefi-builder 容器）：

    docker exec -e SHENG_16GB_MEMORY_MAP=1 winuefi-builder bash /winuefi/scripts/build_local.sh

产物 out_local/UEFI-sheng-16gb.img，放进 SharkyWoA-sheng/dist/ 后
安装器即可 --ram 16 直接使用。

------------------------------------------------------------------------
生成时做过的校验
------------------------------------------------------------------------
1. 每个 hunk 的 old/new 行数和 @@ 头一致。
2. 用一个独立的 unified-diff 解析器把补丁重新应用回原始文件，
   逐行与目标文本比对，全部一致（无 offset、无 fuzz）。
3. 目标文本与二进制镜像的差异交叉核对：
   MemoryMapLib.c 的 16GB 分支对应镜像里 FD 偏移 0xEF88 的
   8 字节长度字段 0x02 -> 0x03（即 0x240000000 -> 0x340000000）。

------------------------------------------------------------------------
说明
------------------------------------------------------------------------
- 16GB 布局没有 16GB 真机验证，属于按 12 GiB 已验证布局外推。
  如果某台机器在低 bank 上出问题，可把 16GB 分支里的 low bank
  改成 0x3B300000（8 GiB 布局的边界）再试。
- 补丁没有 From/Subject 头，用 git apply 而不是 git am。
