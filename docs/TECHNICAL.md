# 技术说明

## 1. 硬件与运行架构

Lumix DC-GF10 内部除主应用处理器（Cortex-A7，运行官方程序分区）外，还带一颗**独立的 Cortex-M4 协处理器**，负责显示合成与 ISP 3D LUT 表投放。本项目的机内菜单、LUT 合成引擎、9×9×9 YCbCr 硬件表全部运行在 M4 上；A7 侧只增加一个极小的引导桩。

| 组件 | 地址 / 位置 | 作用 |
|---|---|---|
| 引导桩 | `0x0003CC00`（768 B） | 由 v013E 写入 program 分区，`0x363838 = bl 0x3CC00` 挂钩 `fs_mount` 后的时机 |
| M4 载荷 | `0x00800000`（≤ 48 KiB） | `A:\GF10LDR.BIN`，`GF1L` 头（magic/size/entry/CRC32） |
| 共享信箱 | `0x00800100`（256 B） | `g_ctrl`：`M4CT` 魔数、boot_stage、心跳、统计计数 |
| LUT 包缓冲 | `0x00810000`（192 KiB） | `A:\GF10LUTS.BIN`，32 套 LUT，每项 2960 B |
| 扩展配置 | `A:\GF10.CFG` / `ZPITT.CFG` | 16 B / 40 B，均带 IEEE CRC32 |
| 状态熔断 | `A:\GF10.RUN` | `starting` → `ready`；异常时 `skipped` |

## 2. 启动链

1. 开机后引导桩检查 `RAW_KEYS` 中 DISP 安全键与热重启撤回日志（`GF1J`）。
2. 异步 VFS 挂载就绪后（对 `0x8000000F` 重试最多 80×25 ms），读取 `A:\GF10LDR.BIN` 到 `0x00800000` 并校验 CRC32。
3. 创建 M4 worker 任务，等待固件就绪判据（`0x920000="LOAD"`、SWAP 原厂字节、UI 稳定）。
4. 依次安装 4 类运行时钩子：`ui_hook_install`、`key_hook_install`、`disp_install`、`lut_hook_install`。
5. 稳定运行 2 秒后把 `GF10.RUN` 从 `starting` 改写为 `ready`。

机内按键：`DISP.` 长按约 0.7 秒呼出菜单（开机阶段按住 `DISP.` 则是安全键，跳过插件）。

## 3. A 批与 B 批的关键差异（本项目的主要工作量）

网上公开的 ZPITT 包只支持 GF10 **B 批**（`GF10BF.TXT` / `MC181B`）。A 批（`GF10AF.TXT` / `MC181A`）与之在地址、密钥、引导桩上均不同：

- 引导桩挂钩点：A `0x363838 = bl 0x3CC00`；B `0x363908 = bl 0x3CEFC`。
- LUT hook 安装点：A `0x002E060E`（`bl 0x002E09D4`）；B `0x002E0B5E`（`bl 0x002E0F24`）。
- 32 位地址重定位表共 30+ 项（UI/按键/显示/ISP）。
- **ISP 中继洞重定位**：`lut_hook_install` 用「单半字原子写 + 中继洞」实现安全钩子。B 批把 `0x002E0B5E` 低半字改为 `0xF55C` 后跳到 `0x0003CF24`；但在 A 批 `0x002E060E` 上，同样的 `0xF55C` 会跳到 `0x0003C9D4`（全 FF 空区），导致重启。若强行改 A 批正确的两半字跳转会破坏原子性，因此**把中继洞直接移到 `0x0003C9D4`**（A 批固件该处全 FF，且不与引导桩 `0x3CC00..0x3CEFC` 冲突），只改 LDR 内两处 `movw` 立即数 `0xCF24 → 0xC9D4`，即可继续单半字原子写。
- A 批未验证的 UI_APP / UI_SCREEN / LCD 判据在 `fw_is_ready()` 与按键后处理中共 5 处改为 `nop`，保留 `LOAD` / SWAP 原厂字节 / RAW_KEYS 安全键三道保护。
- `GF10LUTS.BIN` 合并为 32 套（25 套基线 + 7 套自定义），ON/OFF 对比、强度、影调、混色、收藏均可用。

## 4. 安全设计

| 机制 | 说明 |
|---|---|
| CRC32 校验 | `GF10LDR.BIN` 头部与 `GF10LUTS.BIN` 头/载荷双重 CRC32 |
| 崩溃熔断 | `GF10.RUN` 停在 `starting` 时下次开机自动 0 hooks 运行并写 `skipped`，防循环 |
| 安全启动键 | 开机瞬间按住 DISP. 跳过加载 LDR，不拔卡也能回纯原厂 |
| 热重启撤回日志 | `GF1J` 记录半字补丁，热重启逆序还原，避免半安装态 |
| 拔卡即原厂 | 无 SD 卡时引导桩不加载任何代码 |
| 后悔药固件 | v0150 版本号高于 v013E，program 分区与官方 1.2 逐字节一致 |

## 5. 签名与 policy=1

`UPD\0` 固件容器头部含机型标识 `MC181A`、版本号与 ECDSA P-256 签名。机身 EEPROM `GF10AF.TXT` 的 `H4bf` 策略位为 `policy=1`（`0001,0001`）时放行自定义签名包。本仓库**不包含任何签名私钥**，仅提供已签名的固件与 SHA256 校验值；请勿尝试从其他渠道获取密钥为来历不明的固件签名。

## 6. 版本信息

- 引导固件：`GF10AV12_m5_sd_boot_v013e.bin`（v0x013E，基于松下官方 A 批 1.2）
- 恢复固件：`GF10AV12_rescue_v0150.bin`（v0x0150）
- 机内程序：`GF10LDR.BIN` = `GF10LDR_A_full.bin`（48,508 B，SHA256 `c60ce427…0ab`）
- LUT 包：`GF10LUTS.BIN`（94,752 B，32 套，SHA256 `3291a0dc…71d1`）

## 7. 致谢

机内菜单与电脑工具源码基于 ZPITT 的 GF10 LUT 项目（B 批）进行 A 批适配；松下官方固件版权归松下公司所有。详见 [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)。
