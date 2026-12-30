# 更新日志

## [1.0.2] - 2026-12-30

### 变更
- 项目更名为 **Lumix DC-GF10 A LUT-Incamera**（GitHub 仓库名 `Lumix-DC-GF10-A-LUT-Incamera`）
- `README.md` 改为中英双语：中文版在前，紧接完整英文版，并添加语言切换入口

## [1.0.1] - 2026-12-28

### 变更
- 移除仓库内 `firmware/official_v12/GF10AV12.bin`（松下官方固件版权归松下，改由用户自行从官网下载；仓库仅保留 SHA256 `eb806b73…` 供核对）
- `AI_PROMPT.txt`、`docs/AI_AGENT_RUNBOOK.md`、`docs/INSTALL.md`、`docs/FAQ.md`、`README.md` 同步补充「从松下官网下载官方 Ver.1.2 → 核对大小/SHA256/UPD 头 MC181A → 刷入」的完整指引
- 新增 [`docs/IMPLEMENTATION_APPROACH.md`](docs/IMPLEMENTATION_APPROACH.md)：实现思路与关键推导过程

## [1.0.0] - 2026-12-27

### 新增
- GF10 **A 批**（`GF10AF.TXT` / `MC181A`）机内 LUT 直出完整方案
- 引导固件 `GF10AV12_m5_sd_boot_v013e.bin`（v0x013E，含 `0x3CC00` SD 引导桩，挂钩 `0x363838`）
- 纯原厂回滚固件 `GF10AV12_rescue_v0150.bin`（v0x0150，program 分区与官方 1.2 逐字节一致）
- A 批适配的 `GF10LDR.BIN`：30+ 项地址重定位、ISP 中继洞迁至 `0x0003C9D4` 保持单半字原子写、5 处未验证 UI 判据放宽
- `GF10LUTS.BIN`：32 套 LUT（25 套基线 + 7 套自定义）
- A 批版电脑工具（内置 LDR/LUTS 已替换为 A 批版本）
- 完整文档：准备与禁止清单、安装步骤、FAQ、按键速查、技术说明
- [`AI_PROMPT.txt`](AI_PROMPT.txt) 与 [`docs/AI_AGENT_RUNBOOK.md`](docs/AI_AGENT_RUNBOOK.md)：可复制给任意 AI 的逐步引导协议
- 全仓库 `SHA256SUMS.txt`
