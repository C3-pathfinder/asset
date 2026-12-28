"""敏感性：在 scenario.json 上改动假设后重算，写 sensitivity.json。各公司的改法见 research/*/sensitivity_cases.py，直接运行该文件即可。"""
import copy, json
import scenario
def sens(t,cases):
    d=json.load(open(scenario.common.ROOT / f"research/2026-12-28_{t}/scenario.json",encoding="utf-8")); out={}
    for n,f in {"原假设":lambda x:None,**cases}.items():
        x=copy.deepcopy(d); f(x); r=scenario.run(x)
        out[n]={**{k:round(v["value_today"],1) for k,v in r["scenarios"].items()},"加权":round(r["weighted_today"],1),"较现价":f"{r['today_vs_price']:+.1%}"}
    json.dump(out,open(scenario.common.ROOT / f"research/2026-12-28_{t}/sensitivity.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
    for k,v in out.items(): print(t,k,v)
def key(x,s): return next(k for k in x["scenarios"] if s in k)
def S(s,**k): return lambda x:x["scenarios"][key(x,s)].update(k)
def P(a,b,c):
    def f(x):
        for s,p in zip(("悲观","基准","乐观"),(a,b,c)): x["scenarios"][key(x,s)]["prob"]=p
    return f
