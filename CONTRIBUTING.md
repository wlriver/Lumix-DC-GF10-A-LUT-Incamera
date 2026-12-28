# 贡献指南

感谢你愿意帮助更多 GF10 A 批用户用上机内 LUT 直出。

## 可以贡献什么

- 补充/修正 FAQ 与故障排查案例（尤其是新批次机身、不同语言菜单、不同卡的记录）
- 改进 [`AI_PROMPT.txt`](AI_PROMPT.txt) 与 [`docs/AI_AGENT_RUNBOOK.md`](docs/AI_AGENT_RUNBOOK.md)，让 AI 引导更准确、更安全
- 提交新的 `.cube` LUT 预设（请注明来源与授权，勿提交来路不明的二进制）
- 改进 `tools/` 电脑工具（保持内置 `zpitt_release/GF10LDR.BIN` 与 `m0_output/GF10LUTS.BIN` 为 A 批版本）

## 提交前检查

1. **绝不提交签名私钥、本机导出的 `GF10AF.TXT` / `GF10AU.TXT` 或任何个人校准数据**。
2. **绝不提交 B 批固件或 B 批 `GF10LDR.BIN`**，避免用户混用导致反复开关机。
3. 修改二进制后同步更新 [`SHA256SUMS.txt`](SHA256SUMS.txt)：
   ```bash
   python - <<'EOF'
   import hashlib
   from pathlib import Path
   root = Path('.')
   files = sorted(p for p in root.rglob('*') if p.is_file() and p.name != 'SHA256SUMS.txt' and '.git' not in p.parts)
   lines = [f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(root).as_posix()}' for p in files]
   (root / 'SHA256SUMS.txt').write_bytes(('\n'.join(lines) + '\n').encode('utf-8'))
   EOF
   ```
4. 文档改动请保持「批次门控、禁止清单、应急退路」三条不被弱化。

## 提交流程

Fork → 新建分支 → 修改并自测 → 提交 PR，说明改动原因与验证情况。固件/地址类改动请附上反汇编或实测依据，不接受未经设备验证的猜测性修改。
