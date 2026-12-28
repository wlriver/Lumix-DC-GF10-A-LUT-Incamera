# 安全政策

## 支持范围

本仓库仅支持 **Panasonic Lumix DC-GF10 A 批**（服务模式导出 `GF10AF.TXT` / UPD 头 `MC181A`）。B 批及其他机型不在支持范围内，请勿向其刷入本仓库任何文件。

## 固件完整性

- 所有二进制文件均列在 [`SHA256SUMS.txt`](SHA256SUMS.txt)，刷机前务必校验：
  ```bash
  sha256sum -c SHA256SUMS.txt
  ```
  Windows 单文件校验：
  ```powershell
  (Get-FileHash <路径> -Algorithm SHA256).Hash.ToLower()
  ```
- 校验不匹配时**不要刷入**，请重新下载或从 GitHub Release 获取，并在 Issue 中报告。
- 刷机前必须确认 UPD 文件头偏移 `0x10` 为 `MC181A`（不是 `MC181B`）。

## 私钥与签名

本仓库**不包含任何签名私钥**，仅提供已签名的固件镜像。请勿相信任何声称可用「本仓库私钥」为第三方固件签名的说法；不要刷入来源不明、哈希不匹配的 `GF10LDR.BIN`、`GF10LUTS.BIN` 或 `GF10AV12.bin`。

## 报告安全或设备异常问题

请不要公开贴出含个人序列号或校准数据的 `GF10AF.TXT` / `GF10AU.TXT` 全文。涉及潜在安全问题时，优先通过 GitHub 的 Security Advisory 私下报告；一般刷机故障可用 Bug Report 模板提 Issue，并附上：

- 导出 TXT 的**文件名**（不需要贴全文）
- 机身菜单显示的 `Ver.` 号
- 卡根目录 `GF10.RUN` 的内容（如存在）
- 关键文件的 SHA256 前 8 位
- 故障发生的具体步骤与屏幕文字

## 安全退路

拔掉 SD 卡开机即 100% 原厂；开机瞬间按住 `DISP.` 可单次进入 0 hooks 纯原厂；`firmware/GF10AV12_rescue_v0150.bin` 可无条件回滚官方 program 分区。
