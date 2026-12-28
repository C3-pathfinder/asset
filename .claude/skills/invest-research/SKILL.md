---
name: invest-research
description: 对一只股票运行完整研究流程（产业链、财务、反方、风险、组合经理），产出投资备忘录。用户要求研究个股或考虑买卖时使用。
argument-hint: 股票代码 [你的投资逻辑]
---
研究对象：$ARGUMENTS

1. 若用户没给投资逻辑，先写一个中性的待检验命题。建目录 `research/YYYY-MM-DD_代码/`，写 `brief.md`：命题、截止日期、当前持仓情况。若目录已存在，加后缀，不覆盖。
2. 同时运行（互不依赖）：`fundamentals.py`、`macro.py`、`risk.py`。美股代码若不在 `watchlist.csv`，先查到 SEC CIK 并加入。
3. 收集情报，写 `sources.md`：近 90 天的重要事件，每条附日期、链接、来源等级，以及"对命题的影响"。只列事实，不下结论。
4. **同时**启动 `industry-analyst` 和 `financial-analyst`。给每个 agent：命题、`sources.md` 路径、输出路径（`industry.md` / `financial.md`）。不要透露你自己的倾向。
5. 两份都完成后，启动 `devils-advocate`，输出 `challenge.md`。
6. 用 `data/risk.json`、`data/risk_proposed.json` 和 `data/macro.json` 写 `risk.md`：加入该股后的集中度、与现有持仓的相关性、情景损失、利率与汇率影响。加入新股的影响用 `python scripts/risk.py --add 代码=权重` 计算。
7. 启动 `portfolio-manager`，输出 `memo.md`。
8. 检查 `memo.md`：是否回应了所有 C 编号？加仓条件是否和退出条件一样具体，并写明价格或不给价格的理由？关键数字能否在脚本输出或来源中找到？有问题就退回修改。
9. 写同目录的 `verdict.json`，格式见 `.claude/skills/invest-quick/SKILL.md`，`kind` 填"完整研究"，内容与 memo 一致（界面据此显示建议）。必须填 `add_when` 和 `fatal_open`；`action_new` 用"买入"开头或 `action_held` 用"增持"开头时必须填 `entry_price_max`。
10. 向用户简报：建议、最强的反对理由、最大的未知、需要用户决定的事。

只有用户明确说出决定后，才按 `decisions/TEMPLATE.md` 写记录并追加 `decisions/log.csv`。"不行动"的决定也要记录。用户决定等财报时，`action` 固定写"持有等财报"，`horizon_end` 填财报后一周内的日期，界面据此暂停减持提醒。
