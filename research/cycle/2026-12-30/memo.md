# 行业周期评估（2026-12-30）

利益关系：本报告由 Anthropic 的模型完成。Anthropic 是谷歌、亚马逊、微软和 SpaceX 的大客户，涉及它的判断请独立复核。

## 结论
**五个行业都维持中性档。信心：中低。** 利润仍在上升，但订单增速和客户付款能力在变差；各行业好坏证据互相冲突，不足以换档。**存储最接近转坏，其次是云服务。**

| 行业 | 产业（营业利润） | 股价（距一年高点） | 先行指标 | 档位 |
|---|---|---|---|---|
| 云服务 | 上升 | 走平（-13%） | 持平，偏坏 | 中性 |
| AI 利用 | 走平 | 上升（-6%） | 持平 | 中性 |
| 芯片设计与制造 | 上升 | 下降（-22%） | 持平，偏坏 | 中性 |
| 存储 | 上升 | 下降（-53%） | 持平，**明显偏坏** | 中性 |
| 电力、光通信 | 上升 | 下降（-42%） | 持平 | 中性 |
| 模型商 | 走平 | 未评估 | 转坏 | 未定档 |

档位分偏防守、中性、偏进取，按 `scripts/sectors.py` 的规则推出。本报告只判断行业周期，不是个股买卖建议；个人的组合数据已移出。

## 与上期（12-29）相比
- 补做了逐行业调查和反方质疑，档位没有变化。上期的换档条件均未触发；评估期刚开始，还不能判断上期对错。
- **初稿曾把存储降到偏防守，质疑后撤回**：漏了美光、闪迪的增长指引和美光 NAND 均价上涨，而且标准比其他行业更严。
- 换档条件已修订：只计今后发布的数据；升降条件同时满足时维持原档。阈值都是主观设定。
- Lumentum 正被 Marvell 收购，已移出股价代表。

## 关键证据
| 行业 | 好 | 坏 |
|---|---|---|
| 云 | AWS 收入 +39%，营业利润 178 亿美元，上年 114 亿；预计 2027、2028 年各增 40% 以上（[8-K，A](https://www.sec.gov/Archives/edgar/data/0001018724/000101872426000038/amzn-20260930xex991.htm)） | 三大云积压净增约 3,470→2,350→1,280 亿美元（A/C 混合，口径不完全一致）；亚马逊 12 个月自由现金流 -424 亿（A） |
| AI 利用 | 剔除和解费后营业利润同比约 +11%（[Meta，A](https://investor.atmeta.com/investor-news/press-release-details/2026/Meta-Reports-Third-Quarter-2026-Results/default.aspx)） | 利润率连降三季至 35.4%；自由现金流转负 |
| 芯片 | 博通 AI 收入 167→223 亿，指引 260 亿（[8-K，A](https://www.sec.gov/Archives/edgar/data/0001730168/000173016826000089/avgo-11012026x8kxex99.htm)） | 英伟达毛利率指引 74.8%→71%–72%（[A](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000088/q3fy27cfocommentary.htm)）；TrendForce 预计 AI 服务器 2028 年仅增约 8%（[B](https://www.trendforce.com/presscenter/news/20261223-13370.html)） |
| 存储 | 美光收入指引 636→680 亿（[A](https://investors.micron.com/news/press-release/2026/Micron-Technology-Inc--Reports-Record-Results-for-the-First-Quarter-of-Fiscal-2027/)）；DRAM 合约价仍涨 | 1Q27 NAND 合约价预计 -3% 至 -8%（[TrendForce，B](https://www.trendforce.com/presscenter/news/20261229-13376.html)）；iM 下调三星 2027 年利润预测 7.5%（[C](https://news.bizwatch.co.kr/article/market/2026/12/28/0010)） |
| 电力、光通信 | GE Vernova 订单 +96%（[A](https://www.sec.gov/Archives/edgar/data/0001996810/000199681026000162/gevpressrelease3q26.htm)） | 得州暂停 11 GW 并网（[C](https://www.bisnow.com/news/national/data-center-development/texas-presses-pause-on-18-data-center-projects-grid-connection-after-audit)）；Nscale 因融资停工（[C](https://techcrunch.com/2026/12/10/nscales-anthropic-data-center-on-hold-as-nvidias-austerity-bites/)） |
| 模型商 | Anthropic 收入仍快速增长（C） | OpenAI 收入放缓或停滞，2027 年算力付款至少 900 亿美元（[C](https://thenextweb.com/news/openai-compute-bill-90-billion-2027-ipo)）；Anthropic 三季度营业亏损 5.67 亿（[C](https://ppc.land/anthropic-swings-to-567m-q3-operating-loss-on-5bn-of-short-term-compute/)） |

明细见同目录 `cloud_ai.md`、`chips_power.md`、`storage.md`；反方质疑见 `challenge.md`。

## 反面证据
- **最强的反对理由**：云、芯片、存储、电力是同一笔支出的四个环节。【推断】OpenAI 和 Anthropic 已知合同约占三大云积压的 38%（粗算，只看量级）。若它们付不出钱，四个行业会一起转坏，分行业配置挡不住。
- 存储可能判得太慢：2018 年 NAND 先跌，DRAM 之后才跌（DRAM 部分仅见搜索摘要）。
- 也可能太保守：AWS、博通、GE Vernova 的数据都支持继续增长。

## 证伪条件
- 偏乐观：2027-02-28 前两家以上云厂商的 2027 年资本开支持平或低于 2026 年，或 DRAM 合约价环比下跌。
- 偏谨慎：2027-02-28 前四大云厂商都给出明显更高的金额，且英伟达收入和毛利率指引都上升。

各行业的具体换档条件没有公开。加仓条件：不适用于行业；个股须通过完整研究和最高买入价。

## 对反方质疑的回应
| 质疑 | 处理 |
|---|---|
| C1–C5 存储标准不一致、漏反证、证据重叠、一天内改判 | 接受，改回中性 |
| C6 存储升档条件已部分满足 | 接受，只计今后的指引，且须两家都增长 |
| C7 条件冲突、门槛偏低 | 大部分接受。芯片和电力仍共用资本开支条件，因为付款人相同，但各加了自身指标。Meta 与云的方向相反是有意的：Meta 是花钱的一方 |
| C8 曲线无数值定义，指数不再平衡 | 部分接受。按每日再平衡重算，各行业方向不变；定义和程序未改，列为待办 |
| C9 代表公司 | 移出 Lumentum；存储产业仍只有美光，列为限制 |
| C10–C11 积压口径、点名 Anthropic | 接受，已写明 |

## 未知
- 四大云厂商 2027 年资本开支金额；12 月存储合约价；企业级 SSD 实际合约价；GPU 租金真实方向（现货跌、一年期合约涨）。
- OpenAI 和 Anthropic 数据多为二手转述，未核原文。

## 下次核对
2027-02-01 前后：1 月存储合约价、云厂商资本开支、三星和海力士业绩。达到换档条件就提前评估，不等 2027-03-15。
