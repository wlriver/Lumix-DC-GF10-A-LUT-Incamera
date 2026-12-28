# GF10 A 批 · 机内 LUT 直出

> 让松下 Lumix DC-GF10 **A 批**机身在取景界面直接呼出机内 LUT 菜单，实时套用 32 套 LUT 拍摄。
> 无需外接监视器、无需电脑常驻、无需拆机、无需任何硬件编程器。

![LUT 菜单预览](assets/01_zpitt_tab_lut.png)

---

## ⚠️ 先看这一条：适用范围

| 项目 | 要求 |
|---|---|
| 机型 | Panasonic Lumix **DC-GF10**（不含 GF9 / GX80 / GX85 / G7 等任何非 GF10 机型） |
| **批次** | **仅 A 批**：服务模式 `ROM BACKUP → DSC→SD` 导出文件名为 **`GF10AF.TXT`**，UPD 头为 **`MC181A`** |
| **机身固件版本** | 实测路径为 **`Ver.1.2`（0x0120）→ v013E（0x013E）**；若机身还是 `Ver.1.0`，请先**自行从松下官网下载** DC-GF10 官方 Ver.1.2（A 批 / MC181A）升级（本仓库不附带官方固件，校验值见下），再按步骤解锁 `policy=1` 并刷 v013E（1.0 直刷未实测，不建议） |
| **严禁** | **B 批**（导出 `GF10BF.TXT` / `MC181B`）❌ 网上流传的 ZPITT 公开包是 B 批专用，两者地址、引导桩、签名密钥完全不同，跨批刷入会导致反复开关机甚至无法启动 |

**不确定自己是哪一批？** 先按 [安装步骤](docs/INSTALL.md) 第 1 步导出 TXT 确认，看到 `GF10AF.TXT` 才继续。

---

## 特性

- **纯软件安装**：Windows 电脑 + 读卡器 + 相机 USB 线即可完成，不需要 CH341A / 烧录夹 / 拆机
- **机内实时 LUT**：32 套 LUT（25 套基线 + 7 套自定义），取景界面长按 `DISP.` 约 0.7 秒呼出菜单
- **可视化调色**：强度、影调曲线、胶片调色、双 LUT 混色、ON/OFF 瞬间对比、星标收藏
- **自由换滤镜**：配套 Windows 工具导入任意 `.cube`（最多 64 套），一键同步 SD 卡，**以后不用再刷机身固件**
- **多层安全设计**：CRC32 双重校验、`GF10.RUN` 崩溃熔断、开机按住 `DISP.` 回纯原厂、**拔卡开机即 100% 官方**
- **可无条件回滚**：附赠 `v0150` 后悔药固件（版本号高于引导版，program 分区与官方 1.2 逐字节一致）

---

## 给 AI 的一键引导（推荐新手使用）

不想自己逐条读文档？把 [`AI_PROMPT.txt`](AI_PROMPT.txt) 的全文复制粘贴发给任意 AI（WorkBuddy / ChatGPT / Claude / Gemini 等），它会带着你**先检查机身固件版本与批次，再逐步引导刷写与验收**，每轮只推进一步，命中禁止条件会立即叫停。

给 AI 看的详细说明与决策树见 [`docs/AI_AGENT_RUNBOOK.md`](docs/AI_AGENT_RUNBOOK.md)。

---

## 快速开始

1. 阅读 [操作前准备与禁止刷入清单](docs/SAFETY.md)（**动手前必读**）
2. 按 [安装步骤](docs/INSTALL.md) 完成 5 步：
   `确认 A 批 + 备份 TXT` → `解锁 policy=1` → `退出服务模式` → `刷入 v013E 引导固件` → `拷入 2 个 SD 文件`
3. 开机不按键等 8～10 秒，长按 `DISP.` 约 0.7 秒呼出 LUT 菜单
4. 遇到任何异常先查 [FAQ 与故障排查](docs/FAQ.md)，**拔掉 SD 卡开机永远是安全退路**

### 想了解这套方案是怎么设计出来的？

见 [实现思路：从问题到落地](docs/IMPLEMENTATION_APPROACH.md) —— 讲述路线取舍、四层递进拆解、关键推导转折与可迁移的方法论（[TECHNICAL.md](docs/TECHNICAL.md) 则记录最终架构与地址规格）。

### 关键文件校验值

| 文件 | 大小 | SHA256 |
|---|---|---|
| `firmware/GF10AV12_m5_sd_boot_v013e.bin`（拷卡根时改名 `GF10AV12.bin`） | 80,776,192 | `ad6e0a9dd0a1a42be8c2284d3293334ca6c4f864b3d1f79a8981ddf8f6b18ff1` |
| `firmware/GF10AV12_rescue_v0150.bin`（后悔药） | 80,776,192 | `6ec5ead28b98c2a95784f30a7d96cbb19057567d94e0274fb1ba980c3a9786cc` |
| `sd/GF10LDR.BIN` | 48,508 | `c60ce4271f578da03ab60b75f09bd04dec16ba431384e9a993b401b650fd60ab` |
| `sd/GF10LUTS.BIN` | 94,752 | `3291a0dc9c05b337eccbb085c7b94f50c572cd0dff6e4dd2d167598557fb71d1` |

**松下官方 Ver.1.2（机身仍为 Ver.1.0 时需自行下载，本仓库不附带）**：前往松下官网 → 服务与支持 → 相机 → `DC-GF10` → 固件下载，取 **Ver.1.2（A 批 / MC181A）** Windows 自解压升级包，解压得到 `GF10AV12.bin`。核对：80,776,192 字节 / SHA256 `eb806b73a40aae5b166c0d0e89f1b07e831db5b6281afbd4444c6be1a2d7f31e` / UPD 头偏移 `0x10` 为 `MC181A`；不匹配则不要刷。

全仓库校验：`sha256sum -c SHA256SUMS.txt`；Windows 单文件校验：`(Get-FileHash <路径> -Algorithm SHA256).Hash.ToLower()`。

---

## 目录结构

```text
.
├── README.md                      # 本文件
├── AI_PROMPT.txt                  # 一键复制给 AI 的完整引导提示词
├── SHA256SUMS.txt                 # 全仓库文件哈希清单
├── LICENSE / THIRD_PARTY_NOTICES.md
├── SECURITY.md / CONTRIBUTING.md / CODE_OF_CONDUCT.md / CHANGELOG.md
├── docs/
│   ├── AI_AGENT_RUNBOOK.md        # 给 AI 的操作介绍与状态机
│   ├── SAFETY.md                  # 准备清单与 9 条禁止刷入情形
│   ├── INSTALL.md                 # 完整安装步骤
│   ├── FAQ.md                     # 常见问题与故障排查
│   ├── KEYBOARD.md                # 机内按键速查
│   ├── TECHNICAL.md               # 技术原理与 A/B 批差异
│   └── IMPLEMENTATION_APPROACH.md # 实现思路：从问题到落地
├── firmware/                      # v013E 引导版、v0150 后悔药（不含松下官方固件）
├── sd/                            # 拷到 SD 卡根目录的 2 个文件
├── tools/                         # 电脑版 LUT 工具（内置文件已换成 A 批版）
└── assets/                        # 机内界面与电脑工具预览图
```

## 机内按键速查

| 操作 | 按键 |
|---|---|
| 呼出 LUT 菜单 | 取景界面长按 `DISP.` 约 0.7 秒 |
| 切换 4 大页面 | `Fn1`（LUT / 影调 / 调色 / 混色） |
| 切换 LUT / 选项目 | 上下方向键 或 后拨轮 |
| 调强度 / 调数值 | 左右方向键 |
| 瞬间对比原厂色彩 | `Q.MENU` / `Fn2` |
| 极简预览栏开关 | `▶` 回放键 |
| 收藏 / 重置 | `Fn3` / 删除键 |
| 只看收藏 | 红色录像键 `●` |
| 保存并退出 / 取消退出 | `MENU/SET` / `DISP.` |

## 回退与原厂模式

- **临时原厂（不拔卡）**：关机 → **先按住 `DISP.` 不放** → 按电源开机 → 保持到取景亮起约 1 秒再松手。本次 0 hooks 纯原厂，下次正常开机自动恢复 LUT。
- **只要原厂色彩、留菜单**：菜单把当前 LUT 选到 `OFF`。
- **彻底回官方**：拔掉 SD 卡开机即 100% 官方；或把 `v0150` 改名 `GF10AV12.bin` 放卡根，按住 `▶` 回放键开机刷入。

---

## 发布到 GitHub

本目录即为仓库根目录，可直接推送：

```bash
git init
git add .
git commit -m "Initial release: GF10 A-series in-camera LUT"
git branch -M main
git remote add origin https://github.com/<你的用户名>/<仓库名>.git
git push -u origin main
```

> 仓库约 233 MB，单个最大文件 77 MB，均在 GitHub 单文件 100 MB / 仓库建议 1 GB 限制内。若希望仓库更轻，可把 `firmware/` 与 `tools/` 的大文件改放 GitHub Releases，并在 README 补下载链接。

---

## 致谢与免责

- 机内菜单、合成引擎与电脑工具源码基于 ZPITT 的 GF10 LUT 项目（B 批）进行 A 批适配，保留原作者署名，详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
- 松下官方固件版权归 Panasonic 所有；本仓库仅提供个人设备升级与恢复用途的镜像，不得冒称官方或商业转售。
- **本仓库不包含任何签名私钥**。
- 本项目为第三方实验性固件改造，涉及修改机身固件与 EEPROM 策略位；刷机有风险，操作前请完整阅读 [SAFETY.md](docs/SAFETY.md) 并自行备份照片与原始 TXT。作者不对误操作、断电或批次判断错误造成的设备损坏负责。
