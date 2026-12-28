# SD 卡直出文件

刷完 `firmware/GF10AV12_m5_sd_boot_v013e.bin` 后，把下面两个文件复制到 SD 卡**根目录**（文件名全大写）：

| 文件 | 大小 | SHA256 |
|---|---|---|
| `GF10LDR.BIN` | 48,508 | `c60ce4271f578da03ab60b75f09bd04dec16ba431384e9a993b401b650fd60ab` |
| `GF10LUTS.BIN` | 94,752 | `3291a0dc9c05b337eccbb085c7b94f50c572cd0dff6e4dd2d167598557fb71d1` |

开机后不碰任何键等约 8～10 秒，长按 `DISP.` 约 0.7 秒呼出 LUT 菜单。

注意：这两个文件是 **A 批专用**，切勿与 B 批 ZPITT 包的同名文件混用。`tools/` 电脑工具内置的副本也是 A 批版本。
