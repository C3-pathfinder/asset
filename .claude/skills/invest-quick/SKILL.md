---
name: invest-quick
description: 对一只股票做一次轻量分析（单个 agent，不启动团队），给出结论文件供界面读取。用户要求快速分析持仓或观察仓个股时使用。
argument-hint: 股票代码
---
研究对象：$ARGUMENTS

用途：给没有研究结论的个股建立一份够用的判断。**买入或加仓前仍应运行 `/invest-research`**；本流程的结论不得写"买入"，最强只能是"值得做完整研究"。

1. 美股运行 `python scripts/fundamentals.py 代码` 和 `python scripts/valuation.py 代码`；没有 SEC 编号的公司从财报原文取数。运行 `python scripts/risk.py`；未持有的再运行 `python scripts/risk.py --add 代码=0.03`。
2. 搜索近 90 天的重要事件（不得在搜索词中写入持仓信息）。关键事实注明来源、日期、等级。
3. 写 `research/YYYY-MM-DD_代码_quick/memo.md`（目录已存在则加后缀），不超过一页：结论、三条支持理由、三条反对理由、估值隐含了什么、与现有持仓的重叠、证伪条件（可观察、有期限）、什么情况下考虑加仓、未知事项、信心。
4. 按下面的格式写同目录的 `verdict.json`，内容必须与 memo 一致。
5. 用三五句话向用户说明结论。不写 `decisions/`，除非用户明确说出决定。

## verdict.json 格式
```json
{"ticker":"BE","date":"YYYY-MM-DD","expires":"下次财报日后一周内，最长 90 天","kind":"快速分析","confidence":"低",
 "action_held":"若已持有的建议，如：持有，不加仓","action_new":"若未持有的建议，如：继续观察",
 "entry_price_max":null,"review_price":null,"target_weight_max":0.05,"fatal_open":null,
 "reasons":["…"],"risks":["…"],"exit":["可观察、有期限的退出条件"],
 "add_when":["可观察、有期限的条件：满足后值得重新研究是否加仓"],"report":"memo.md"}
```
只有 `kind` 为"完整研究"时，`action_new` 才可以用"买入"开头，并且必须填写 `entry_price_max`（交易货币的每股价格）；`action_held` 用"增持"或"买入"开头时同样如此。界面用同一套检查处理买入和加仓。

- `fatal_open`：是否还有未解除的致命质疑。只有为 `false` 时界面才会建议买入或加仓；快速分析没有反方环节，填 `null`。
- `add_when`：**每次都要写**，至少一条。满足后只触发重新研究，不自动加仓。不能只写"股价下跌"。
- `review_price`：低于此价值得重新研究的价格，可空。取自 `scenario_out.json` 的 `price_with_margin`，不心算；没有做情景估值就填 `null`。
