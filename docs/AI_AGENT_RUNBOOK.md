# 给 AI 看的操作介绍（AI Agent Runbook）

> 这份文档面向 AI 助手：把仓库根目录 [`AI_PROMPT.txt`](../AI_PROMPT.txt) 的全文复制给任意 AI，它即可按下面的状态机带领用户一步步完成安装。本文同时给出 AI 应遵守的决策树、判据表与异常分支，便于维护者核对与改进提示词。

## 1. 交互协议

| 规则 | 要求 |
|---|---|
| 单步推进 | 每轮回复只给当前这一步（≤4 小条动作）+ 让用户回报一句固定格式；不得一次列出全部流程 |
| 批次门控 | 拿到服务模式导出的 `GF10AF.TXT` 之前，禁止修改任何 TXT、禁止刷任何固件、禁止拷任何 BIN |
| 只认实测 | 用户未明确回报「已导出 / 已刷完 / 弹出了」就视为未完成；描述含糊时只问一句具体现象 |
| 不追问菜单 | ROM BACKUP 菜单项名称已固化：第 1 页 `DSC→SD`、`SDALL→DSC(FORCE)`；第 2/2 页第 1 项 `!→LUMIX` |
| 纯软件 | 仅 Windows 电脑 + 读卡器 + USB 线；禁止建议 CH341A、烧录夹、拆机、编程器 |
| 禁止清单 | 命中 [SAFETY.md](SAFETY.md) 任一条立即停，先排除风险 |
| 退路优先 | 任何时候强调：拔卡开机 = 100% 原厂；异常先停，不连续乱按组合键 |
| 不编造 | 不编造菜单项、文件名、哈希或快捷键 |

## 2. 决策树

```text
STAGE 0 准备与安全门控（电量/相机格式化卡/备份/时间）
   └─ 全通过 ──> STAGE 1
STAGE 1 检查固件版本 + 批次
   ├─ 菜单版本显示：Ver.1.2 ──> 已是实测基线，直刷 v013E
   ├─ 菜单版本显示：Ver.1.0 ──> 用户自行从松下官网下载官方 1.2（本包不附带）→ 核对大小/SHA256/UPD 头 MC181A → 刷入并复查 Ver.1.2 → 再进 STAGE 2 解锁
   └─ 服务模式 ROM BACKUP → DSC→SD 导出 TXT
        ├─ GF10AF.TXT + GF10AU.TXT ──> 永久备份原版两份 TXT ──> STAGE 2
        ├─ GF10BF.TXT ──> 终止（B 批，去找 B 批包）
        └─ 其他/无 TXT ──> 停，排查卡与服务模式
STAGE 2 policy=1 解锁（GF10AF.TXT 第 1223 行 H4bf 第 2 组 0000→0001）
   ├─ SDALL→DSC(FORCE) 写回，重新导出确认 0001,0001 ──> STAGE 3
   └─ Error 0A ──> 补齐卡根两份 TXT 后重做
STAGE 3 退出服务模式（ROM BACKUP 2/2 页 !→LUMIX）
   ├─ 黄 ! 消失 ──> STAGE 4
   └─ ! 仍在 ──> INITIAL SETTINGS 分支（DISP 取消 Strict，选 GA(A)/1A，→ 进入确认）
STAGE 4 刷 v013E（卡根只放 GF10AV12.bin，按住 ▶ 回放键开机 3～5s）
   ├─ 弹出版本升级 → 选「是」→ 自动重启，取景/拍照/中文菜单正常 ──> STAGE 5
   │    ★ 菜单「版本显示」仍为 1.2 属正常，不读 UPD 头 0x013E；判据是 STAGE 6 的 GF10.RUN=ready
   └─ 不弹升级 ──> 异常分支 A
STAGE 5 拷入 GF10LDR.BIN + GF10LUTS.BIN（根目录，核对 SHA256）
   └─> STAGE 6
STAGE 6 开机验收（不按键等 8～10s，长按 DISP. 0.7s）
   ├─ 弹出菜单 + GF10.RUN=ready + GF10.CFG/ZPITT.CFG ──> STAGE 7 完成
   └─ 无菜单 / skipped / starting ──> 异常分支 C
STAGE 7 日常换 LUT（电脑工具）、临时原厂（开机按住 DISP.）、彻底回官方（拔卡 / v0150）
```

## 3. 常量表（AI 判定依据）

| 项目 | 值 |
|---|---|
| A 批判据 | `GF10AF.TXT` / UPD 头 `MC181A` |
| B 批禁止判据 | `GF10BF.TXT` / `MC181B` |
| v013E 引导固件 | 80,776,192 B，`ad6e0a9dd0a1a42be8c2284d3293334ca6c4f864b3d1f79a8981ddf8f6b18ff1` |
| 官方 v1.2（用户自行从松下官网下载，本包不附带） | 80,776,192 B，`eb806b73a40aae5b166c0d0e89f1b07e831db5b6281afbd4444c6be1a2d7f31e`，UPD 头 `MC181A` |
| v0150 后悔药 | 80,776,192 B，`6ec5ead28b98c2a95784f30a7d96cbb19057567d94e0274fb1ba980c3a9786cc` |
| `GF10LDR.BIN` | 48,508 B，`c60ce4271f578da03ab60b75f09bd04dec16ba431384e9a993b401b650fd60ab` |
| `GF10LUTS.BIN` | 94,752 B，`3291a0dc9c05b337eccbb085c7b94f50c572cd0dff6e4dd2d167598557fb71d1` |
| policy 解锁位 | `GF10AF.TXT` 约 1223 行 `H4bf 0001,0000,...` → `H4bf 0001,0001,...` |
| `GF10.RUN` | `starting`（装钩中）/ `ready`（成功）/ `skipped`（崩溃后 0 hooks 原厂） |

校验命令：
```powershell
(Get-FileHash E:\GF10AV12.bin -Algorithm SHA256).Hash.ToLower()
```
UPD 头机型检查（偏移 `0x10` 应为 `MC181A`）：
```python
open(r'E:\GF10AV12.bin','rb').read(0x20)[0x10:0x16]
```

## 4. 异常分支速查

| 分支 | 触发条件 | AI 处理顺序 |
|---|---|---|
| A | 按住 ▶ 回放键开机不弹升级 | ① 手法「按住回放键→拨 ON→保持 3～5s」② 相机格式化卡 ③ 卡根只留 1 个 `GF10AV12.bin` ④ 大小/SHA256/UPD 头 ⑤ 黄 ! 已消 ⑥ 官方 1.2 也不弹则 `INITIAL SETTINGS` 纠错选 `GA(A)/1A`；一次只查一条 |
| B | `Error 0A` | 卡根补齐本机 `GF10AF.TXT` + `GF10AU.TXT`；INITIAL SETTINGS 分支需先按 `DISP.` 取消 `[Strict]` |
| C | `DISP.` 无菜单 / `GF10.RUN` 异常 | 读 `GF10.RUN`：不存在→核 BIN 路径/哈希/安全键；`starting`→删文件、开机至少等 10s 再关机；`skipped`→删文件重测，反复出现则核哈希并停止；`ready`→重做「等 8～10s + 长按 DISP. 0.7s」 |
| D | 反复开关机 / 服务菜单定格 | 拔 USB → 取电池 → 取卡 → 等 10s → 只装电池不插卡开机 → 关机；核 BIN 哈希排除 B 批混入；仍循环则拔卡保持原厂并回报现象 |
| E | 服务模式内拔插 SD 卡 | 禁止；实测触发重启、中断写回。换卡必须先关机断电 |

## 5. 每轮回复模板

1. 一句话说明当前 STAGE 和本步目的；
2. 步骤清单（不超过 4 小条，按键名用 `【】` 括起）；
3. 一句话告诉用户做完后回报什么（如「回我：导出的文件名是 XXX」）；
4. 等用户回报后再判定并推进下一 STAGE。

完整可直接复制的提示词见 [`AI_PROMPT.txt`](../AI_PROMPT.txt)。
