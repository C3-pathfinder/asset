# 虚拟投资研究团队

用 Claude Code 和 Python 脚本辅助个人投资研究：程序负责计算和提醒，LLM 负责解读，决定由用户自己做。不下单，不连接券商。

流程、脚本和规则见 [CLAUDE.md](CLAUDE.md)。

## ⚠️ 给负责数据更新的 agent
**本仓库不含真实数据。`demo/` 里的持仓、决策和上限全是虚构的，不要当作用户的持仓使用。** 真实数据只在你本地的 `portfolio/`、`research/`、`decisions/`、`data/`、`alerts/` 里，以本地为准。

- 已有真实数据的目录，不要运行 `scripts/init_demo.py`，也不要把 `demo/` 里的文件复制到 `portfolio/` 或 `decisions/`。
- 如果本地 `holdings.csv` 的备注里有"虚构示例"，说明用的是假数据：立即停止更新和分析，向用户索取真实数据，不要自行推测。
- 不要上传个人数据，不要用 `git add -f`。
- `research/2026-12-28_META/` 是真实的研究，不是虚构示例；用户要求公开。更新程序后它会直接出现在本地 `research/`。组合风险文件 `risk.md` 没有上传。若本地 `portfolio/watchlist.csv` 还没有 META，请加一行：`META,1326801,AI利用,,Meta Platforms`（列顺序以本地表头为准；主题名以本地 `limits.json` 为准）。

**2026-12-28 当天及之前下载过本仓库的（提交记录多于一条、最早一条不是“虚拟投资研究团队：程序、流程说明和虚构示例”），第一次更新不要用 `git pull`、`git merge` 或 `git rebase`**：当天仓库移除了个人数据并重写了历史，直接拉取会删除或弄乱本地的真实数据，合并后再推送还会把旧数据重新公开。请这样做一次：

1. 把整个项目文件夹复制到别处备份。
2. 运行 `git status`。如果改过程序文件（`scripts/`、`gui/`、`tests/`、`.claude/`、`CLAUDE.md`），或改过 `macro_events.json`、`news_sources.json`，先告诉用户：第 3 步会用仓库版本覆盖它们。
3. 依次运行：
   ```
   git fetch origin
   git reset origin/main
   git restore .
   ```
4. 确认 `portfolio/holdings.csv` 与备份完全一致，再继续工作。

做完这一次，以后更新程序可以正常使用 `git pull`，它不会再碰个人数据。

## 安装
```
pip install pandas yfinance
python scripts/init_demo.py
```

第二条命令只用于没有个人数据的全新目录：它会放入 `demo/` 里的**虚构示例**，让程序可以运行；已有持仓文件时不会改动。之后在界面里换成自己的持仓即可，这些文件不会被 git 上传。

## 界面
双击 `start_gui.bat`，或运行 `python scripts/app.py`，打开 http://127.0.0.1:8791 。
