# 电脑版 GF10 LUT 工具（A 批适配版 · 免安装）

原始工具来自 ZPITT 的 GF10 LUT 工具，特此致谢。本目录内置的 `zpitt_release/GF10LDR.BIN` 与 `m0_output/GF10LUTS.BIN` 已全部替换为 A 批版本，与 `sd/` 完全一致，可以放心点「一键同步 SD 卡」。

## 怎么打开

双击 `启动_GF10_LUT工具.bat`（启动后会自动载入内置 LUT 包，也可随时点顶部「基线」一键恢复）。

## 电脑环境

- Windows 10 / 11 + Python 3（安装时勾选 Add Python to PATH）
- 若提示缺少 numpy，命令行执行 `pip install numpy`

## 常用操作

1. 导入任意 `.cube` 滤镜（最多支持 64 套 LUT）并加载本地照片实时预览。
2. 调影调曲线、胶片调色、双 LUT 混色、星标收藏。
3. 点「一键同步 SD 卡」把 `GF10LUTS.BIN` 与 `GF10LDR.BIN` 写进 SD 卡根目录——以后换滤镜永远不用再刷机。

## 注意

- 同步前先关机取出 SD 卡，不要在相机读写卡时插拔。
- 同步后把卡插回相机，开机等约 8～10 秒再长按 `DISP.` 呼出菜单。
- 若曾从别处下载过 B 批包，切勿把 B 批的 `GF10LDR.BIN` 拷进来覆盖。
