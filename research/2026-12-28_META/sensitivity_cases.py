import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from sensitivity import *
def cash(d):
    def f(x):
        for v in x["scenarios"].values(): v["add_cash"]+=d
    return f
def A(*fs):
    def f(x):
        for g in fs: g(x)
    return f
def N(v): return lambda x:x.update(net_cash=v)
def add(**k):
    def f(x):
        for s,d in k.items(): x["scenarios"][key(x,s)]["add_cash"]+=d
    return f
B=lambda **k:S("基准",**k)
P7=A(N(-8.3),add(基准=32.6,乐观=32.6,悲观=16.3))          # 加回受限现金，计入非上市股权
sens("META",{"基准利润率28%":S("基准",margin=.28),"基准利润率34%":S("基准",margin=.34),"基准倍数22":S("基准",multiple=22),
"基准倍数15":S("基准",multiple=15),"三情景现金各少1000亿":cash(-100),"三情景各计入非上市股权326亿":cash(32.6),
"基准利润率34%且倍数22":A(S("基准",margin=.34),S("基准",multiple=22)),"概率20/45/35":P(.20,.45,.35),"概率35/45/20":P(.35,.45,.20),
"P1a 基准收入4286,利润率31%":B(revenue=428.6),"P1b 基准收入4286,利润率34%":B(revenue=428.6,margin=.34),"P1c 基准收入4286,利润率36%":B(revenue=428.6,margin=.36),
"P2 乐观现金-1170":S("乐观",add_cash=-117),"P3 基准现金-1460":B(add_cash=-146),"P4 基准利润率28%且倍数16":B(margin=.28,multiple=16),
"P5 新墨西哥案全额败诉":A(B(add_cash=-102),S("悲观",add_cash=-80)),"P6 和解款不重复扣":N(-1.2),"P7 加回受限现金并计入非上市股权":P7,
"P8 取消ATM":A(B(add_cash=-107,share_change=.056),S("悲观",add_cash=-118,share_change=.077)),
"P9 P1c+P2+P7,概率20/50/30":A(B(revenue=428.6,margin=.36),S("乐观",add_cash=-117),P7,P(.20,.50,.30)),
"P9偏空 P2+P3+P4+P5":A(S("乐观",add_cash=-117),B(add_cash=-171,margin=.28,multiple=16),S("悲观",add_cash=-80))})
