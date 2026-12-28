---
name: invest-earnings
description: 财报发布后，对照之前的预测和投资逻辑更新判断。用户提到某公司出了财报时使用。
argument-hint: 股票代码
---
对象：$ARGUMENTS

1. **先**从 `research/` 和 `decisions/` 摘出之前的预测与假设，写入 `research/YYYY-MM-DD_代码_earnings/before.md`，再去看财报结果，避免事后修改预期。没有历史记录就写明。
2. 同时运行 `fundamentals.py` 和 `valuation.py`。SEC 结构化数据可能晚于新闻稿；若最新季度未更新，从公司新闻稿取数并标注。
3. 启动 `financial-analyst` 写 `financial.md`；管理层指引涉及供需变化时，同时启动 `industry-analyst`。
4. 写 `update.md`：预测对实际的对照表、指引变化、每个假设是变强、不变还是变弱、是否触发退出条件，是否满足上次结论的加仓条件（`verdict.json` 的 `add_when`）。
5. 若有假设被证伪，或加仓条件全部满足，建议用户运行 `/invest-research`。
