"use strict";
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const ok = v => typeof v === "number" && isFinite(v);
const pct = (v, d = 1) => ok(v) ? (v * 100).toFixed(d) + "%" : "—";
const chg = (v, d = 1) => { if (!ok(v)) return "—"; const s = (v * 100).toFixed(d); return (+s > 0 ? "+" : "") + (+s === 0 ? (0).toFixed(d) : s) + "%"; };
const num = (v, d = 1) => ok(v) ? v.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }) : "—";
const MARK = { ok: ["✓", "正常"], warn: ["!", "留意"], fail: ["✕", "超限"], info: ["i", "未设标准"] };
const st = (k, t) => `<span class="st ${k}"><i aria-hidden="true">${MARK[k][0]}</i>${esc(t ?? MARK[k][1])}</span>`;
const PAGES = { home: "总览", holdings: "持仓", watch: "观察仓", calendar: "日历", review: "复盘", reports: "报告", settings: "设置" };
const DAYS = { Monday: "周一", Tuesday: "周二", Wednesday: "周三", Thursday: "周四", Friday: "周五", Saturday: "周六", Sunday: "周日" };
let S = null, D = null, edit = null, sim = null, wasRunning = false;

async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : { method: "POST", headers: { "X-Token": $("meta[name=token]").content, "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const j = await r.json();
  if (!r.ok) throw Error(j.error || "操作失败");
  return j;
}
function toast(t) { const e = $("#toast"); e.textContent = t; e.hidden = false; clearTimeout(toast.t); toast.t = setTimeout(() => e.hidden = true, 5000); }
async function run(btn, fn) { if (btn) btn.disabled = true; try { return await fn(); } catch (e) { toast(e.message); } finally { if (btn) btn.disabled = false; } }

// ---------- 图 ----------
const ticks = (a, b, n = 5) => { const s = (b - a) / n || 1, m = 10 ** Math.floor(Math.log10(s)), k = [1, 2, 5, 10].find(x => x * m >= s) * m, o = []; for (let v = Math.ceil(a / k) * k; v <= b + 1e-9; v += k) o.push(v); return o; };
const COLORS = ["var(--s1)", "var(--s2)", "var(--s3)"];
function lineChart(id, series, fmt, opt = {}) {      // series: {名称: [[日期, 值]]}
  const names = Object.keys(series), W = 1000, H = 280, L = 62, R = opt.labels ? 110 : 16, T = 12, B = 26;
  const X = s => Date.parse(s), all = names.flatMap(n => series[n]);
  if (all.length < 2 || new Set(all.map(p => p[0])).size < 2) return `<p class="sub">数据不足，至少需要两个交易日。</p>`;
  const x0 = Math.min(...all.map(p => X(p[0]))), x1 = Math.max(...all.map(p => X(p[0])));
  let y0 = Math.min(...all.map(p => p[1])), y1 = Math.max(...all.map(p => p[1])); const pad = (y1 - y0 || 1) * .06; y0 -= pad; y1 += pad;
  const x = v => L + (v - x0) / (x1 - x0) * (W - L - R), y = v => T + (y1 - v) / (y1 - y0) * (H - T - B);
  let g = ticks(y0, y1).map(v => `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="var(--grid)"/><text x="${L - 8}" y="${y(v) + 4}" text-anchor="end">${fmt(v)}</text>`).join("");
  for (let i = 0; i <= 4; i++) { const v = x0 + (x1 - x0) * i / 4; g += `<text x="${x(v)}" y="${H - 6}" text-anchor="${i === 0 ? "start" : i === 4 ? "end" : "middle"}">${new Date(v).toISOString().slice(0, 10)}</text>`; }
  g += names.map((n, i) => `<path fill="none" stroke="${COLORS[i]}" stroke-width="2" stroke-linejoin="round" d="M${series[n].map(p => x(X(p[0])).toFixed(1) + "," + y(p[1]).toFixed(1)).join("L")}"/>`).join("");
  if (opt.labels) {                                   // 末端标签，间距不足时错开
    const ends = names.map(n => ({ n, y: y(series[n].at(-1)[1]) })).sort((a, b) => a.y - b.y);
    ends.forEach((e, i) => { if (i && e.y - ends[i - 1].y < 15) e.y = ends[i - 1].y + 15; });
    g += ends.map(e => `<text x="${W - R + 8}" y="${e.y + 4}">${esc(e.n)}</text>`).join("");
  }
  setTimeout(() => {
    const el = document.getElementById(id); if (!el) return; const c = $(".cross", el), tip = $("#tip");
    el.onpointermove = ev => {
      const b = el.getBoundingClientRect(), t = x0 + ((ev.clientX - b.left) / b.width * W - L) / (W - L - R) * (x1 - x0);
      const at = names.map(n => series[n].reduce((p, q) => Math.abs(X(q[0]) - t) < Math.abs(X(p[0]) - t) ? q : p));
      const cx = x(X(at[0][0])); c.setAttribute("x1", cx); c.setAttribute("x2", cx); c.style.display = "";
      tip.innerHTML = `${esc(at[0][0])}<br>` + names.map((n, i) => `<span class="key" style="background:${COLORS[i]}"></span>${esc(n)} <b>${fmt(at[i][1])}</b>`).join("<br>"); tip.hidden = false;
      tip.style.left = Math.min(ev.clientX + 14, innerWidth - tip.offsetWidth - 8) + "px"; tip.style.top = ev.clientY + 14 + "px";
    };
    el.onpointerleave = () => { tip.hidden = true; c.style.display = "none"; };
  });
  return (names.length > 1 ? `<div class="legend">${names.map((n, i) => `<span><span class="key" style="background:${COLORS[i]}"></span>${esc(n)}</span>`).join("")}</div>` : "") +
    `<svg id="${id}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(opt.label || names.join("、"))}">${g}<line class="cross" y1="${T}" y2="${H - B}" stroke="var(--axis)" style="display:none"/></svg>`;
}
const table = (head, rows) => `<div class="scroll"><table><thead><tr>${head.map(h => `<th class="${h[0] === "#" ? "n" : ""}">${esc(h.replace(/^#/, ""))}</th>`).join("")}</tr></thead><tbody>${rows.join("")}</tbody></table></div>`;
const tr = (cells, go) => `<tr${go ? ` data-go="${esc(go)}" tabindex="0"` : ""}>${cells.map(c => Array.isArray(c) ? `<td class="n">${c[0]}</td>` : `<td${/^(\d{4}-\d\d-\d\d|今天|已过 \d+ 天|\d+ 天后|[^\x00-\x7f]{2})$/.test(c) ? ' class="nw"' : ""}>${c}</td>`).join("")}</tr>`;

// ---------- 页面 ----------
const healthTable = h => table(["状态", "项目", "#数值", "说明"], h.checks.map(c => tr([st(c.status, c.label), esc(c.name), [esc(c.value)], esc(c.text)])));
const left = d => Math.round((Date.parse(d) - Date.parse(new Date().toLocaleDateString("sv"))) / 864e5);
const when = d => { const n = left(d); return n < 0 ? `已过 ${-n} 天` : n === 0 ? "今天" : `${n} 天后`; };
const command = c => c ? `<code>${esc(c)}</code> <button class="link" data-copy="${esc(c)}">复制</button>` : "";
const eventRow = e => tr([esc(e.date), esc(when(e.date)), esc(e.kind), esc(e.text) + (e.source ? ` <span class="sub">${/^https:/.test(e.source) ? `<a href="${esc(e.source)}" target="_blank" rel="noreferrer">来源</a>` : esc(e.source)}</span>` : ""), command(e.command)]);

const srcLink = s => /^https?:\/\//.test(s.url || "") ? `<a href="${esc(s.url)}" target="_blank" rel="noreferrer">${esc(s.name)}</a>（${esc(s.grade || "")}）` : `${esc(s.name)}${s.grade ? `（${esc(s.grade)}）` : ""}`;
function newsBlock(n) {
  if (!n?.checked) return "";
  return (n.items.length ? `<h3>影响投资判断的消息</h3>` + n.items.map(x => `<div class="news"><p>${x.status === "closed" ? st("info", "已了结") : st("warn", x.level)} <b>${esc(x.ticker)}</b> · ${esc(x.direction)} · ${esc(x.headline)} <span class="sub">${esc(x.published)}</span></p>
    <p>${esc(x.why)}</p><p class="sub">关系到：${esc(x.touches)}</p><p class="sub">来源：${x.sources.map(srcLink).join("、")}</p>${x.command ? `<p>${command(x.command)}</p>` : ""}<p><button data-read="${esc(JSON.stringify({ id: x.id, version: x.version }))}">已读，不再显示</button></p></div>`).join("") : "") +
    (n.read?.length ? `<details><summary>已读的消息（${n.read.length} 条）</summary><ul class="sub">${n.read.map(x => `<li>${esc(x.ticker)} · ${esc(x.headline)} <span>${esc(x.published)}</span> <button class="link" data-read="${esc(JSON.stringify({ id: x.id, undo: true }))}">恢复显示</button></li>`).join("")}</ul></details>` : "") +
    `<details><summary>${esc(n.checked)} 查了哪些来源，筛掉了什么（${n.screened.length} 条）</summary><ul class="sub">${n.sources.map(s => `<li>${s.status === "ok" ? "✓" : "✕"} ${esc(s.name)}${s.note ? "：" + esc(s.note) : ""}</li>`).join("")}</ul>${n.screened.length ? `<ul class="sub">${n.screened.map(x => `<li>${esc(x.headline)}：${esc(x.reason)}</li>`).join("")}</ul>` : ""}</details>`;
}

const CV = { tech: "技术", industry: "产业", capital: "资本" };
// 典型周期示意图，按用户最初的三曲线图重画。横坐标 0–13 只表示先后，不代表时间；与 scripts/sectors.py 的 phase() 一致
const PHASES = [["技术突破", 0], ["资本抢跑", .92], ["回报验证", 2.5], ["业绩爆发", 3.33], ["过度扩张", 5.5], ["产业出清", 7], ["二次爆发", 8.6], ["胜者为王", 10.6]];
const CYCLE = {
  tech: [[0, 4], [.92, 17], [1.6, 27], [2.5, 36], [4, 54], [5, 67], [5.8, 74], [7, 81], [8.6, 83], [10, 88], [13, 96]],
  industry: [[0, 4], [1, 10], [1.6, 18], [2.5, 24], [3.33, 22], [4, 32], [5, 49], [6, 62], [7, 71], [8, 52], [8.6, 39], [10, 48], [11.3, 61], [13, 67]],
  capital: [[0, 4], [1, 15], [1.6, 33], [2.5, 52], [3.33, 15], [4, 37], [5, 57], [5.8, 67], [7, 41], [8, 23], [8.6, 27], [10, 59], [11.3, 74], [13, 81]],
  lag: [[8, 23], [9, 26], [10, 22], [11, 16], [13, 13]],
};
function smooth(p) {                                  // 单调三次插值，不会超出峰谷
  const s = p.slice(1).map((q, i) => (q[1] - p[i][1]) / (q[0] - p[i][0])), m = p.map((_, i) => i === 0 ? s[0] : i === p.length - 1 ? s.at(-1) : s[i - 1] * s[i] <= 0 ? 0 : 2 * s[i - 1] * s[i] / (s[i - 1] + s[i]));
  return v => { let i = 0; while (i < p.length - 2 && v > p[i + 1][0]) i++; const h = p[i + 1][0] - p[i][0], u = (v - p[i][0]) / h; return (1 + 2 * u) * (1 - u) ** 2 * p[i][1] + u * (1 - u) ** 2 * h * m[i] + u * u * (3 - 2 * u) * p[i + 1][1] + u * u * (u - 1) * h * m[i + 1]; };
}
function cycleChart(rows) {
  const W = 1000, L = 10, R = 76, T = 34, P = 270, row = 22, H = T + P + 12 + rows.length * row, x = v => L + v / 13 * (W - L - R), y = v => T + P - v / 100 * P;
  const F = Object.fromEntries(Object.entries(CYCLE).map(([k, p]) => [k, smooth(p)])), col = k => COLORS[Object.keys(CV).indexOf(k === "lag" ? "capital" : k)];
  const path = k => { const p = CYCLE[k], a = p[0][0], n = 120; return "M" + Array.from({ length: n + 1 }, (_, i) => a + (13 - a) * i / n).map(v => x(v).toFixed(1) + "," + y(F[k](v)).toFixed(1)).join("L"); };
  const on = i => rows.some(s => s.phase.from < (PHASES[i + 1]?.[1] ?? 13) && s.phase.to > PHASES[i][1]);
  let g = PHASES.map(([n, a], i) => { const b = PHASES[i + 1]?.[1] ?? 13; return `<rect x="${x(a) + 1}" y="0" width="${x(b) - x(a) - 2}" height="26" rx="4" fill="${on(i) ? "var(--accent)" : "var(--grid)"}"/><text x="${(x(a) + x(b)) / 2}" y="18" text-anchor="middle" style="fill:${on(i) ? "var(--on)" : "var(--ink)"}">${n}</text>${i ? `<line x1="${x(a)}" x2="${x(a)}" y1="${T}" y2="${T + P}" stroke="var(--grid)"/>` : ""}`; }).join("");
  g += `<line x1="${L}" x2="${x(13)}" y1="${T + P}" y2="${T + P}" stroke="var(--axis)"/>`;
  g += Object.keys(CYCLE).map(k => `<path fill="none" stroke="${col(k)}" stroke-width="2.5"${k === "lag" ? ` stroke-dasharray="2 4"` : ""} d="${path(k)}"/>`).join("");
  g += [["tech", 96, "技术"], ["capital", 81, "领先企业"], ["industry", 67, "产业"], ["lag", 13, "落后企业"]].map(([, v, n]) => `<text x="${x(13) + 8}" y="${y(v) + 4}">${n}</text>`).join("");
  g += rows.map((s, i) => { const a = x(s.phase.from), b = x(s.phase.to), m = (s.phase.from + s.phase.to) / 2, t = T + P + 12 + i * row;
    return `<line x1="${x(m)}" x2="${x(m)}" y1="${y(F.industry(m))}" y2="${t}" stroke="var(--ink)" stroke-dasharray="2 3" opacity=".5"/>${["industry", "capital"].map(k => `<circle cx="${x(m)}" cy="${y(F[k](m))}" r="5" fill="var(--surface)" stroke="${col(k)}" stroke-width="2.5"/>`).join("")}<rect x="${a}" y="${t}" width="${b - a}" height="12" rx="6" fill="var(--accent)"/><text x="${b + 8}" y="${t + 10.5}" style="fill:var(--ink);font-weight:600">${esc(s.name)}</text>`; }).join("");
  g += [["预期见顶", 2.5, 52, -10, "capital"], ["估值回落", 3.33, 15, 20, "capital"], ["资本先见顶", 6.75, 41, 14, "capital"], ["产业后见顶", 7.75, 71, 4, "industry"], ["出清与分化", 8, 23, 20, "capital"]].map(([n, a, v, d, k]) => `<text x="${x(a)}" y="${y(v) + d}" text-anchor="${n === "资本先见顶" ? "end" : "middle"}" class="halo" style="fill:${col(k)}">${n}</text>`).join("");
  return `<div class="scroll"><svg class="cycle" viewBox="0 0 ${W} ${H}" role="img" aria-label="典型周期示意图：${esc(rows.map(s => `${s.name}在${s.phase.name}`).join("，"))}">${g}</svg></div>`;
}
function radarBlock(r, name) {                       // 雷达是二手汇总，只作线索
  const x = r?.sectors?.[name]; if (!x) return "";
  const g = v => (v > 0 ? "+" : "") + num(v, 0) + "%";
  return `<p class="sub"><b>雷达景气（满分 5）：</b>${x.scores.map(s => `${esc(s.name)} ${num(s.score)}，${esc(s.trend)}`).join("；") || "没有行业分数"}</p>
    <details><summary>雷达明细（${esc(r.as_of)}）</summary>${x.growth.length ? table(["公司", "口径", "#同比（最近一季）", "#前一季", "#再前一季", "截至"], x.growth.map(q => tr([esc(q.ticker), /^https:/.test(q.source || "") ? `<a href="${esc(q.source)}" target="_blank" rel="noreferrer">${esc(q.basis)}</a>` : esc(q.basis), ...[0, 1, 2].map(i => [q.rows[i] ? g(q.rows[i][1]) : "—"]), esc(q.rows[0][0])]))) : ""}
    <ul class="sub">${x.months.map(m => `<li><b>${esc(m.name)}（${esc(m.date)}）</b>：${m.notes.map(esc).join("；")}</li>`).join("")}${x.scores.map(s => `<li><b>${esc(s.name)}</b><ul>${s.notes.map(n => `<li>${esc(n)}</li>`).join("")}</ul></li>`).join("")}</ul></details>`;
}
function cycleBlock(x, cy) {
  if (!x || x.error) return "";
  const rows = x.rows.filter(s => s.phase).sort((a, b) => b.phase.from - a.phase.from), rest = x.rows.filter(s => s.stage && !s.phase), f = v => chg(v, 0);
  if (!rows.length) return "";
  const err = Object.entries(cy?.errors || {}), one = s => { const h = cy?.sectors[s.name] || {}, i = h.industry, c = h.capital;
    const act = { tech: h.tech ? `最新数据 ${h.tech.last[0]}` : "没有数据", industry: i ? `最近一季 ${num(i.last[1] / 1e9, 1)} 十亿美元，同比 ${f(i.yoy)}` : "没有数据", capital: c ? `距一年高点 ${f(c.from_high)}，半年 ${f(c.half_year)}` : "没有数据" };
    return `<details><summary><b>${esc(s.name)}</b>：依据和数据</summary><ul class="sub">${Object.keys(CV).map(q => `<li><b>${CV[q]}：${esc(s.curves[q].position)}</b>。${esc(s.curves[q].note)}<br>数据：${esc(act[q])}${h[q] ? `。口径：${esc(h[q].metric)}（${/^https:/.test(h[q].source) ? `<a href="${esc(h[q].source)}" target="_blank" rel="noreferrer">来源</a>` : esc(h[q].source)}）` : ""}</li>`).join("")}<li><b>先行指标：${esc(s.curves.leading.position)}</b>。${esc(s.curves.leading.note)}</li>${s.override ? `<li>未按规则定档的理由：${esc(s.override)}</li>` : ""}</ul>${radarBlock(cy?.radar, s.name)}</details>`; };
  return `<section><h2>各行业在周期中的位置</h2><p class="sub">曲线是<b>典型周期的示意</b>，不是数据，也<b>不预测股价</b>。横轴只表示先后，不代表时间；行业可能停留、后退或跳过某一段。蓝条是按产业和资本曲线的方向找到的相符区段，不参与档位和调仓计算。</p>
  <div class="legend">${Object.keys(CV).map((k, i) => `<span><span class="key" style="background:${COLORS[i]}"></span>${{ tech: "技术能力", industry: "产业景气", capital: "资本市场定价" }[k]}</span>`).join("")}</div>${cycleChart(rows)}
  ${table(["行业", "相符区段", "技术", "产业", "资本", "先行指标", "档位", "结论"], rows.map(s => tr([`<b>${esc(s.name)}</b>`, esc(s.phase.name), ...["tech", "industry", "capital", "leading"].map(k => esc(s.curves[k].position)), esc(s.tier), `<span class="act">${esc(s.decision)}</span>`])))}
  ${rest.length ? `<p class="sub">没有标出：${esc(rest.map(s => s.name).join("、"))}（没有三条曲线的判断）。</p>` : ""}
  ${err.length ? `<p>${st("warn", "部分取数失败")} ${esc(err.map(e => e.join("：")).join("；"))}</p>` : ""}${cy ? `<p class="sub">数据取得日期：${esc(cy.as_of)}。代表公司用来代表行业，不一定是你的持仓。${cy.radar ? `${esc(cy.radar.name)} 的内容是二手汇总，只作线索。` : ""}</p>` : `<p>还没有数据，请运行 ${command("python scripts/cycle.py")} 后更新数据。</p>`}${rows.map(one).join("")}</section>`;
}
function sectorBlock(x) {
  if (!x) return "";
  if (x.error) return `<section class="err"><h2>行业配置</h2><p>行业目标文件有误：${esc(x.error)}</p></section>`;
  const K = { ok: "ok", over: "warn", under: "info", low: "warn" }, L = { ok: "范围内", over: "偏高", under: "偏低", low: "偏低" }, plan = x.planned > 0;
  const pp = v => { const s = (v * 100).toFixed(1); return (+s > 0 ? "+" : "") + (+s === 0 ? "0.0" : s); };
  return `<section><h2>行业配置和未来半年的调仓建议</h2><p>${x.expired ? st("warn", "已过期") + " " : ""}${esc(x.date)} 评估，下次 ${esc(x.next_review)}，信心：${esc(x.confidence || "未写")}。${command("/invest-cycle")}</p>
  <p class="sub">周期只决定每个行业放多少，买卖哪一只看个股研究。只算直接持仓，不含指数基金里的部分。目标是判断，不是计算出的最优解。${plan ? `差距按计划卖出（${pct(x.planned)}）完成后计算，所得计入现金。` : ""}${x.new_money ? `假设半年新增资金为总资产的 ${pct(x.new_money)}；买卖金额按现在总资产的比例表示，半年后占比不计涨跌。` : "没有填写新增资金，只列出方向。"}</p>
  ${table(["状态", "行业", "档位", "#现在", ...(plan ? ["#卖出计划后"] : []), "#目标", "#差距（百分点）", "结论", "#半年后", "做法"], x.rows.map(s => tr([st(K[s.state], L[s.state]), esc(s.name), esc(s.tier || "—"), [pct(s.now)], ...(plan ? [[pct(s.after)]] : []), [pct(s.target, 0)], [pp(s.diff)], `<span class="act">${esc(s.decision)}</span>`, [pct(s.end)], esc(s.text)])))}
  ${x.unmapped.length ? `<p>${st("warn", "没有归类")} ${esc(x.unmapped.join("、"))}</p>` : ""}
  <details><summary>判断依据和换档条件</summary>${table(["行业", "周期判断", "转为偏防守", "转为偏进取"], x.rows.filter(s => s.stage).map(s => tr([esc(s.name), esc(s.stage), esc(s.down_when || "—"), esc(s.up_when || "—")])))}${x.report ? `<p><a href="#report/${encodeURIComponent(x.report)}">查看报告</a></p>` : ""}</details></section>`;
}
function home() {
  const todo = D.todo || D.alerts, r = D.risk, p = r.portfolio_1y_current_weights, act = Object.entries(D.stocks).filter(([, s]) => s.held && s.suggestion?.tone === "act"), buy = Object.entries(D.stocks).filter(([, s]) => s.suggestion?.tone === "buy"), soon = D.events.filter(e => left(e.date) <= 45);
  const O = { ok: "没有发现问题", warn: "没有超限，有需要留意的项目", fail: "有项目超出上限" };
  return `<section><h2>持仓健康</h2><p>${st(D.health.overall, O[D.health.overall])}</p>${healthTable(D.health)}${newsBlock(D.news)}</section>
  ${sectorBlock(D.sectors)}${cycleBlock(D.sectors, D.cycle)}
  <section class="tiles">${[["现金", pct(r.cash)], ["年化波动", pct(p.annual_volatility)], ["相对标普的 beta", num(p.beta, 2)], ["过去一年最大回撤（按当前占比）", pct(p.max_drawdown)], ["外币资产", pct(r.foreign_currency)]].map(t => `<div class="tile"><span>${t[0]}</span><strong>${t[1]}</strong></div>`).join("")}</section>
  <div class="two"><section><h2>需要处理</h2>${todo.length || act.length ? `<ul>${todo.map(a => `<li><b>${esc(a.level)}</b>：${esc(a.text)} ${/^https:\/\/www\.sec\.gov\//.test(a.url || "") ? `<a href="${esc(a.url)}" target="_blank" rel="noreferrer">原文</a> ` : ""}${command(a.command)}${a.raised ? ` <span class="sub">${esc(a.raised.slice(0, 10))} 提醒</span> <button class="link" data-seen="${esc(JSON.stringify({ id: a.id, raised: a.raised }))}">已读</button>` : ""}</li>`).join("")}${act.map(([t, s]) => `<li><a href="#stock/${esc(t)}">${esc(s.name)}</a>：${esc(s.suggestion.action)}</li>`).join("")}</ul>` : "<p>目前没有。</p>"}
  ${D.todo_read?.length ? `<details><summary>已读的提醒（${D.todo_read.length} 条）</summary><ul class="sub">${D.todo_read.map(a => `<li>${esc(a.text)} <button class="link" data-seen="${esc(JSON.stringify({ id: a.id, undo: true }))}">恢复显示</button></li>`).join("")}</ul></details>` : ""}
  <h3>可考虑买入或加仓</h3>${buy.length ? `<ul>${buy.map(([t, s]) => `<li><a href="#stock/${esc(t)}">${esc(s.name)}</a>：${esc(s.suggestion.action)}</li>`).join("")}</ul>` : `<p class="sub">目前没有。需要完整研究支持、价格合适且仓位有空间。</p>`}
  ${Object.keys(D.failed).length ? `<p>${st("fail", "监测失败")} ${esc(Object.entries(D.failed).map(x => x.join("：")).join("；"))}</p>` : ""}</section>
  <section><h2>未来 45 天</h2>${soon.length ? table(["日期", "距今", "类型", "事项"], soon.map(e => tr([esc(e.date), esc(when(e.date)), esc(e.kind), esc(e.text)]))) : "<p>没有重要日期。</p>"}</section></div>
  <section><h2>情景损失</h2><p class="sub">假设的跌幅，不是预测。</p>${table(["情景", "#组合变化"], Object.entries(r.scenarios).map(([k, v]) => tr([esc(k), [chg(v)]])))}<details><summary>计算口径</summary><ul class="sub">${r.warnings.map(w => `<li>${esc(w)}</li>`).join("")}</ul></details></section>`;
}
const themeSel = (id, v) => `<select id="${id}" aria-label="主题"><option value="">选择主题</option>${S.themes.map(t => `<option${t === v ? " selected" : ""}>${esc(t)}</option>`).join("")}</select>`;
function holdings() {
  const W = D.risk.weights, info = Object.fromEntries(S.holdings.map(h => [h.ticker, h]));
  if (!edit) {
    const rows = Object.entries(W).sort((a, b) => b[1] - a[1]).map(([t, w]) => { const s = D.stocks[t]; return s ? tr([`<b>${esc(s.name)}</b> <span class="sub">${esc(t)}</span>`, esc(s.theme), [pct(w)], [pct(s.risk_contribution)], [num(s.price, 2) + ` <span class="sub">${esc(s.currency)}</span>`], [chg(s.day)], [chg(s.month)], `<span class="act">${esc(s.suggestion.action)}</span>`], "stock/" + t) : tr([`<b>现金</b> <span class="sub">${esc(info[t]?.currency)}</span>`, "现金", [pct(w)], ["—"], ["—"], ["—"], ["—"], "—"]); });
    return `<section><div class="row"><h2>当前持仓</h2><button class="main" id="edit">调整持仓</button></div><p class="sub">占比以 ${esc(D.risk.weights_as_of)} 记录为准，按股价和汇率推算到 ${esc(D.risk.price_date)}。点击一行查看个股分析。</p>${table(["名称", "主题", "#占比", "#风险贡献", "#价格", "#日涨跌", "#近一月", "建议"], rows)}</section>`;
  }
  const rows = edit.map((r, i) => tr([`<b>${esc(r.name || r.ticker)}</b> <span class="sub">${esc(r.ticker)}</span>`, `<input class="w" type="number" min="0" max="100" step="0.01" data-i="${i}" data-k="weight" value="${esc(r.weight)}" aria-label="${esc(r.ticker)} 占比">`,
    r.ticker.startsWith("CASH") || S.proxy_holdings.includes(r.ticker) ? `<span class="sub">不适用</span>` : `<input class="w" type="number" min="0" step="any" data-i="${i}" data-k="cost" value="${esc(r.cost)}" aria-label="${esc(r.ticker)} 成本"> <span class="sub">${esc(r.currency)}</span>`, `<button class="link" data-del="${i}">${r.ticker.startsWith("CASH") ? "" : "移除"}</button>`]));
  return `<section><h2>调整持仓</h2><p class="sub">这里只更新记录，不会下单。请填买卖<b>之后</b>的占比；初始值是按最新价格推算的当前占比。成本为每股买入均价，可不填。</p>
  ${table(["名称", "占比 %", "每股成本（选填）", ""], rows)}<div class="row"><b id="sum"></b><button id="tocash">差额计入现金</button></div>
  <div class="row"><input id="nt" placeholder="新代码，如 AMD 或 7203.T" aria-label="新代码">${themeSel("nth")}<button id="addrow">加入一行</button></div>
  <div class="row"><button id="sim">试算健康状况</button><button class="main" id="save">保存</button><button id="cancel">取消</button></div></section>${sim ? compare(sim) : ""}`;
}
function compare(x) {
  const a = D.risk, b = x.risk, v = r => { const p = r.portfolio_1y_current_weights; return p.annual_volatility; };
  const rows = [["现金", a.cash, b.cash], ["年化波动", v(a), v(b)], ["外币资产", a.foreign_currency, b.foreign_currency], ...Object.keys(a.scenarios).map(k => ["情景：" + k, a.scenarios[k], b.scenarios[k]])];
  return `<section><h2>试算结果（未保存）</h2><p>${st(x.health.overall, x.health.overall === "fail" ? "调整后有项目超限" : x.health.overall === "warn" ? "调整后没有超限，有需要留意的项目" : "调整后没有发现问题")}</p><div class="two"><div>${table(["指标", "#现在", "#调整后"], rows.map(r => tr([esc(r[0]), [pct(r[1])], [pct(r[2])]])))}</div><div>${healthTable(x.health)}</div></div></section>`;
}
function stock(t) {
  const s = D.stocks[t]; if (!s) return `<section>没有 ${esc(t)} 的数据。</section>`;
  const g = s.suggestion, v = s.verdict, q = s.valuation, back = s.held ? "holdings" : "watch";
  const val = q && !q.error ? [["市值", ok(q.market_cap) ? num(q.market_cap / 1e9, 1) + " 十亿 " + esc(s.currency) : "—"], ["市盈率（近四季）", num(q.pe_ttm)], ["市销率（近四季）", num(q.ps_ttm)], ["EV/营业利润", num(q.ev_ebit_ttm)], ["自由现金流收益率", pct(q.fcf_yield_ttm)], ["毛利率", pct(q.gross_margin_now)], ["价格隐含的现金流年增速", pct(q.implied_growth_on_ttm_fcf)]] : [];
  return `<section><div class="row"><h1>${esc(s.name)}</h1><span class="sub">${esc(t)} · ${esc(s.theme)} · ${s.held ? "持有 " + pct(s.weight) : "观察中"}</span><a href="#${back}">返回</a></div>
  <div class="box act-${esc(g.tone)}"><p><span class="act">${esc(g.action)}</span> <span class="sub">依据：${esc(g.basis)}</span></p><ul>${g.reasons.map(x => `<li>${esc(x)}</li>`).join("")}</ul><p class="sub">${s.is_fund ? "" : `仓位上限 ${pct(g.cap, 0)}（${esc(g.cap_reason)}）`}${ok(g.room) ? `；还可容纳 ${pct(g.room)}（受「${esc(g.room_reason)}」限制）` : ""}${s.is_fund ? "" : "。"}这是按规则整理的建议，由你决定。</p></div></section>
  ${s.error ? `<section class="err">${esc(s.error)}</section>` : `<section><h2>近一年价格（${esc(s.currency)}，含股息调整）</h2>${lineChart("px", { [s.name]: s.series }, v => num(v, v < 100 ? 2 : 0))}
  <div class="tiles" style="margin-top:12px">${[["最新 " + s.date, num(s.price, 2)], ["近一月", chg(s.month)], ["距一年高点", chg(s.from_high)], ["年化波动", pct(s.vol, 0)], ["200 日均线", num(s.ma200, 2)], ["下次财报（预计）", esc(s.next_earnings || "未知")], s.held ? ["风险贡献", pct(s.risk_contribution)] : ["与组合相关性", num(s.corr_portfolio, 2)]].map(x => `<div class="tile"><span>${esc(x[0])}</span><strong>${x[1]}</strong></div>`).join("")}</div></section>`}
  <div class="two">${s.is_fund ? "" : `<section><h2>估值</h2>${q?.error ? `<p>${st("fail", "取数失败")} ${esc(q.error)}</p>` : table(["指标", "#数值"], val.map(x => tr([esc(x[0]), [x[1]]])))}<p class="sub">来源：${esc(q?.source || "未知")}。“—”表示没有数据或不适用（例如亏损）。</p>${(q?.warnings || []).map(w => `<p class="sub">注意：${esc(w)}</p>`).join("")}</section>
  <section><h2>研究结论</h2>${v ? `<p><b>${esc(v.kind)}</b> · ${esc(v.date)}，有效至 ${esc(v.expires)} · 信心 ${esc(v.confidence)}</p><h3>主要风险</h3><ul>${(v.risks || []).map(x => `<li>${esc(x)}</li>`).join("")}</ul><h3>退出条件</h3><ul>${(v.exit || []).map(x => `<li>${esc(x)}</li>`).join("")}</ul><h3>什么情况下考虑加仓</h3>${v.add_when?.length ? `<ul>${v.add_when.map(x => `<li>${esc(x)}</li>`).join("")}</ul><p class="sub">满足后重新研究，不会自动建议加仓。</p>` : `<p class="sub">这份研究没有写明。</p>`}<p class="sub">最高买入价：${ok(v.entry_price_max) ? num(v.entry_price_max, 2) : "未给出"}；重新研究的价格：${ok(v.review_price) ? num(v.review_price, 2) : "未给出"}</p><p><a href="#report/${encodeURIComponent(v.report)}">查看完整报告</a></p>` : "<p>还没有。</p>"}
  <h3>让 Claude 分析</h3><p class="sub">在本项目的 Claude Code 对话中粘贴命令；完成后点“更新数据”，结论会显示在这里。</p><p>${command("/invest-quick " + t)} 快速，单个分析</p><p>${command("/invest-research " + t)} 完整，含反方意见，买卖前使用</p></section>`}</div>
  ${s.held ? "" : `<section><h2>试算买入</h2><div class="row"><label for="buy">买入占比 %</label><input class="w" id="buy" type="number" min="0.1" max="50" step="0.1" value="3"><button data-buy="${esc(t)}">试算</button><span class="sub">其他持仓（含现金）按比例缩减。</span></div></section>${sim ? compare(sim) : ""}`}`;
}
function watch() {
  const rows = Object.entries(D.stocks).filter(([, s]) => !s.held).map(([t, s]) => tr([`<b>${esc(s.name)}</b> <span class="sub">${esc(t)}</span>`, esc(s.theme), [num(s.price, 2)], [chg(s.month)], [chg(s.from_high)], [num(s.valuation?.pe_ttm)], [num(s.corr_portfolio, 2)], esc(s.next_earnings || "未知"), `<span class="act">${esc(s.suggestion.action)}</span>`, `<button class="link" data-unwatch="${esc(t)}">删除</button>`], "stock/" + t));
  return `<section><h2>观察仓</h2>${rows.length ? table(["名称", "主题", "#价格", "#近一月", "#距高点", "#市盈率", "#与组合相关性", "下次财报", "建议", ""], rows) : "<p>还没有观察的股票。</p>"}
  <div class="row"><input id="wt" placeholder="代码，如 AMD 或 7203.T" aria-label="代码">${themeSel("wth")}<input id="wn" placeholder="观察理由（选填）" aria-label="观察理由"><button class="main" id="watchadd">加入观察</button></div><p class="sub">没有有效研究结论时，不会给出进场建议。</p></section>`;
}
function calendar() {
  return `<section><h2>重要日期</h2>${table(["日期", "距今", "类型", "事项", "到时运行"], D.events.map(eventRow))}</section>
  <section><h2>我的提醒</h2>${S.reminders.length ? table(["日期", "内容", ""], S.reminders.map(r => tr([esc(r.date), esc(r.text), `<button class="link" data-unremind="${esc(JSON.stringify({ date: r.date, text: r.text }))}">删除</button>`]))) : ""}<div class="row"><input type="date" id="rd" aria-label="日期"><input id="rt" placeholder="提醒内容" aria-label="提醒内容" size="36"><button class="main" id="remind">添加提醒</button></div></section>`;
}
function review() {
  const p = D.performance; if (!p) return `<section class="err">复盘数据计算失败：${esc(D.errors["复盘"] || "未知原因")}</section>`;
  const a = p.actual, h = p.hypothetical, W = ["1个月", "3个月", "6个月", "1年"], as = n => Object.fromEntries(Object.entries(n).map(([k, s]) => [k, s.map(q => [q[0], q[1] - 1])]));
  const f = v => chg(v, 0), few = a.days < 5;
  return `<section><h2>实际回报（日元，含股息）</h2><p class="sub">从 ${esc(a.start)} 开始记录，共 ${a.days} 天、${a.snapshots} 次持仓记录。每次保存持仓后按新占比继续计算；不含手续费和税，出入金不影响结果。</p>
  ${few ? "<p>记录刚开始，几天后才有可看的曲线。之前的回报无法还原，因为没有当时的持仓。</p>" : lineChart("act", as(a.series), v => chg(v, 1), { labels: 1, label: "实际回报对比" })}
  <div class="tiles">${Object.entries(a.total).map(([k, v]) => `<div class="tile"><span>${esc(k)}</span><strong>${chg(v, 2)}</strong></div>`).join("")}</div></section>
  <section><h2>假设回报：过去一年一直保持当前占比</h2><p class="sub"><b>不是你的真实业绩。</b>当前持仓是事后选出的，结果通常偏好。只用来了解这个组合的性格。</p>${lineChart("hyp", as(h.series), f, { labels: 1, label: "假设回报对比" })}
  ${table(["", ...W.map(w => "#" + w)], Object.entries(h.windows).map(([n, w]) => tr([esc(n), ...W.map(k => [chg(w[k])])])))}</section>
  <section><h2>各持仓回报（日元）</h2>${table(["名称", "#记录以来对组合贡献", ...W.map(w => "#" + w), "#相对成本（交易货币）"], p.holdings.map(x => tr([esc(D.stocks[x.ticker]?.name || x.ticker), [chg(x.tracked_contribution, 2)], ...W.map(k => [chg(x[k])]), [chg(x.since_cost)]])))}<p class="sub">上市不足该区间的显示“—”。在“调整持仓”中填写成本后，才显示相对成本的回报（不含股息和汇率）。</p></section>
  <section><h2>决策记录</h2>${D.decisions.length ? table(["日期", "代码", "决定", "#之后回报", "#同期标普500", "#超额", "复查日"], D.decisions.map(d => tr([esc(d.date), esc(d.ticker), esc(d.action), [chg(d.return)], [chg(d.benchmark_return)], [chg(d.excess)], esc(d.horizon_end)]))) : "<p>还没有。</p>"}<p class="sub">对错和原因的复盘请运行 ${command("/invest-review")}</p></section>`;
}
const reports = () => `<section><h2>研究报告</h2><ul>${S.reports.map(r => `<li><a href="#report/${encodeURIComponent(r)}">${esc(r)}</a></li>`).join("")}</ul></section>`;
function settings() {
  const s = S.settings, v = x => ok(x) ? +(x * 100).toFixed(2) : "", f = (k, l, x) => `<div class="row"><label for="${k}" style="width:190px">${l}</label><input class="w" type="number" id="${k}" min="0" max="100" step="any" value="${v(s[k])}"> % <span class="sub">${x}</span></div>`;
  return `<section><h2>数据更新</h2><p>上次更新：${esc(D?.updated?.replace("T", " ") || "从未")}</p><p class="sub">自动更新由 Windows 计划任务执行，不需要打开本界面，但电脑须开机并已登录；错过的会在之后补跑。有新提醒时弹出通知。</p><div id="sched">正在读取…</div></section>
  <section><h2>健康标准</h2>${f("max_single_stock", "单只个股上限", "")}${f("max_theme", "单一主题上限", "AI 相关合计也用这个上限")}${f("min_cash", "现金下限", "")}${f("max_cash", "现金上限", `连续超过 ${S.settings.cash_high_days ?? 30} 天才提醒；留空则不检查`)}${f("max_loss", "可接受的最大损失", "与最差情景比较；留空则不检查")}${f("max_foreign_currency", "外币资产上限", "留空则不检查")}<button class="main" id="saveset">保存标准</button></section>
  <section><h2>退出</h2><p class="sub">关闭浏览器不会停止后台程序。</p><button id="quit">停止界面程序</button></section>`;
}
async function sched() {
  const el = $("#sched"); try {
    const x = await api("/api/schedule"); if (!$("#sched")) return;
    el.innerHTML = `<div class="row"><select id="sm" aria-label="频率"><option value="off">关闭</option><option value="daily">每天</option><option value="weekly">每周</option></select><select id="sd" aria-label="星期">${Object.entries(DAYS).map(d => `<option value="${d[0]}">${d[1]}</option>`).join("")}</select><input type="time" id="stm" aria-label="时间"><button class="main" id="ssave">保存</button></div><p class="sub">${x.mode === "off" ? "目前关闭。" : `下次：${esc(x.next || "未知")}；上次：${esc(x.last || "尚未运行")}${x.last ? (x.result === 0 ? "，成功" : `，结果代码 ${esc(x.result)}`) : ""}`}</p>`;
    $("#sm").value = x.mode; $("#sd").value = x.day || "Saturday"; $("#stm").value = x.time || "08:00";
    const t = () => { $("#sd").hidden = $("#sm").value !== "weekly"; $("#stm").hidden = $("#sm").value === "off"; }; $("#sm").onchange = t; t();
    $("#ssave").onclick = e => run(e.target, async () => { await api("/api/schedule", { mode: $("#sm").value, day: $("#sd").value, time: $("#stm").value }); toast("已保存"); sched(); });
  } catch (e) { el.textContent = e.message; }
}
function md(t) {                                      // 简单 Markdown；先转义再加标记
  const inl = s => esc(s).replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>").replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noreferrer">$1</a>').replace(/(^|[\s（(：])(https?:\/\/[^\s<）)，。；]+)/g, '$1<a href="$2" target="_blank" rel="noreferrer">$2</a>');
  const L = t.split(/\r?\n/), o = []; let i = 0;
  while (i < L.length) {
    const l = L[i];
    if (/^```/.test(l)) { const b = []; while (++i < L.length && !/^```/.test(L[i])) b.push(L[i]); i++; o.push(`<pre>${esc(b.join("\n"))}</pre>`); }
    else if (/^\s*\|/.test(l)) { const r = []; while (i < L.length && /^\s*\|/.test(L[i])) r.push(L[i++]); const c = x => x.trim().replace(/^\||\|$/g, "").split("|").map(y => inl(y.trim())); o.push(`<div class="scroll"><table>${r.filter(x => !/^[\s|:\-]+$/.test(x)).map((x, k) => `<tr>${c(x).map(y => k ? `<td>${y}</td>` : `<th>${y}</th>`).join("")}</tr>`).join("")}</table></div>`); }
    else if (/^#{1,6} /.test(l)) { const n = Math.min(l.match(/^#+/)[0].length, 3); o.push(`<h${n}>${inl(l.replace(/^#+ /, ""))}</h${n}>`); i++; }
    else if (/^\s*([-*]|\d+\.) /.test(l)) { const n = /^\s*\d/.test(l) ? "ol" : "ul", b = []; while (i < L.length && /^\s*([-*]|\d+\.) /.test(L[i])) b.push(`<li>${inl(L[i++].replace(/^\s*([-*]|\d+\.) /, ""))}</li>`); o.push(`<${n}>${b.join("")}</${n}>`); }
    else { if (l.trim()) o.push(`<p>${inl(l.replace(/^> ?/, ""))}</p>`); i++; }
  }
  return o.join("");
}

// ---------- 渲染与事件 ----------
function render() {
  const [page, arg] = (location.hash.slice(1) || "home").split("/"), a = decodeURIComponent(arg || ""), key = page === "stock" ? (D?.stocks[a]?.held === false ? "watch" : "holdings") : page === "report" ? "reports" : page;
  $("#nav").innerHTML = Object.entries(PAGES).map(([k, v]) => `<a href="#${k}"${k === key ? ' class="on" aria-current="page"' : ""}>${v}</a>`).join(""); $("#tip").hidden = true;
  const m = $("#main"), top = (S?.job.error ? `<section class="err">${st("fail", "上次更新失败")} ${esc(S.job.error)}</section>` : "") + (D && Object.keys(D.errors).length ? `<section class="err">${st("warn", "部分数据缺失")} ${esc(Object.entries(D.errors).map(x => x.join("：")).join("；"))}</section>` : "");
  if (page === "report") { m.innerHTML = `<section class="md">正在读取…</section>`; api("/api/report?path=" + encodeURIComponent(a)).then(r => $(".md", m).innerHTML = `<p><a href="#reports">全部报告</a> <span class="sub">${esc(r.path)}</span></p>` + md(r.text)).catch(e => m.textContent = e.message); return; }
  if (!D && page !== "settings" && page !== "reports") { m.innerHTML = top + "<section><p>还没有数据，请点右上角“更新数据”（约 20 秒）。</p></section>"; return; }
  m.innerHTML = top + ({ home, holdings, watch, calendar, review, reports, settings }[page] || (page === "stock" ? () => stock(a) : home))();
  if (page === "settings") sched();
  if (edit) sum();
}
const sum = () => { const e = $("#sum"); if (e) { const s = edit.reduce((a, r) => a + (+r.weight || 0), 0); e.textContent = `合计 ${s.toFixed(2)}%`; $("#save").disabled = $("#sim").disabled = Math.abs(s - 100) > .5; } };
async function load() { S = await api("/api/state"); D = S.data; status(S.job); render(); }
function status(j) { $("#update").disabled = j.running; $("#status").textContent = j.running ? "正在更新，约 20 秒…" : D ? `更新于 ${D.updated.slice(5, 16).replace("T", " ")}` : ""; if (j.running && !wasRunning) { wasRunning = true; setTimeout(poll, 1500); } }
async function poll() { try { const j = await api("/api/job"); if (j.running) return setTimeout(poll, 1500); wasRunning = false; const st = await api("/api/state"); S = st; D = st.data; status(st.job); if (!edit) render(); toast(j.error ? "更新失败" : "数据已更新"); } catch { wasRunning = false; $("#status").textContent = "与后台程序断开，请重新启动"; } }
const go = async (path, body, msg) => { const r = await api(path, body); toast(msg); await load(); return r; };

document.addEventListener("input", e => { const { i, k } = e.target.dataset; if (edit && i !== undefined && k) { edit[i][k] = e.target.value; sim = null; sum(); } });
document.addEventListener("keydown", e => { if (e.key === "Enter" && e.target.dataset.go) location.hash = e.target.dataset.go; });
document.addEventListener("click", e => {
  const b = e.target.closest("button"), d = b?.dataset;
  if (!b) { const r = e.target.closest("tr[data-go]"); if (r && !e.target.closest("a,input,code")) location.hash = r.dataset.go; return; }
  if (d.copy) return navigator.clipboard.writeText(d.copy).then(() => toast("已复制 " + d.copy), () => toast("复制失败，请手动选择"));
  if (d.del) { edit.splice(+d.del, 1); sim = null; return render(); }
  if (d.unwatch) return run(b, () => go("/api/watch/remove", { ticker: d.unwatch }, "已删除，正在更新"));
  if (d.read) return run(b, async () => { const x = JSON.parse(d.read); await api("/api/news/read", x); await load(); toast(x.undo ? "已恢复显示" : "已标为已读，可在「已读的消息」中恢复"); });
  if (d.seen) return run(b, async () => { const x = JSON.parse(d.seen); await api("/api/alert/read", x); await load(); toast(x.undo ? "已恢复显示" : "已标为已读，可在「已读的提醒」中恢复"); });
  if (d.unremind) return run(b, () => go("/api/reminder", { ...JSON.parse(d.unremind), remove: true }, "已删除"));
  if (d.buy) return run(b, async () => { const y = scrollY; sim = await api("/api/simulate", { add: `${d.buy}=${+$("#buy").value / 100}` }); render(); scrollTo(0, y); });
  const A = {
    update: () => go("/api/update", {}, "开始更新"),
    edit: () => { sim = null; const h = Object.fromEntries(S.holdings.map(x => [x.ticker, x])); edit = Object.entries(D.risk.weights).filter(([t]) => h[t]).sort((x, y) => y[1] - x[1]).map(([t, w]) => ({ ...h[t], name: D.stocks[t]?.name || (t.startsWith("CASH") ? "现金" : t), weight: (w * 100).toFixed(2) })); render(); },
    cancel: () => { edit = sim = null; render(); },
    tocash: () => { let c = edit.find(r => r.ticker.startsWith("CASH")); if (!c) edit.push(c = { ticker: "CASH_JPY", name: "现金", currency: "JPY", theme: "现金", note: "现金合计", weight: 0 }); const v = +c.weight + 100 - edit.reduce((a, r) => a + (+r.weight || 0), 0); if (v < 0) throw Error(`合计超出 ${(-v).toFixed(2)}%，现金不足以抵减`); c.weight = v.toFixed(2); sim = null; render(); },
    addrow: async () => { const t = $("#nt").value.trim().toUpperCase(), theme = $("#nth").value; if (!theme) throw Error("请选择主题"); if (edit.some(r => r.ticker === t)) throw Error("已在列表中"); const i = await api("/api/lookup", { ticker: t }); let lev = 1; if (i.fund && !S.funds.includes(t)) { lev = prompt(`${i.name} 是基金。杠杆倍数是多少？普通基金填 1。`, "1"); if (lev === null) return; } edit.push({ ...i, theme, leverage: +lev || 1, weight: 0, cost: "", note: i.name }); render(); },
    sim: async () => { sim = await api("/api/simulate", { rows: edit }); render(); $("#main").lastElementChild.scrollIntoView({ behavior: "smooth" }); },
    save: async () => { await api("/api/holdings", { rows: edit }); edit = sim = null; toast("已保存，正在更新"); await load(); },
    watchadd: () => go("/api/watch/add", { ticker: $("#wt").value, theme: $("#wth").value, note: $("#wn").value }, "已加入，正在更新"),
    remind: () => go("/api/reminder", { date: $("#rd").value, text: $("#rt").value }, "已添加"),
    saveset: () => go("/api/settings", Object.fromEntries(["max_single_stock", "max_theme", "min_cash", "max_cash", "max_loss", "max_foreign_currency"].map(k => [k, $("#" + k).value])), "已保存，正在更新"),
    quit: async () => { await api("/api/quit", {}); $("#main").innerHTML = "<section>程序已停止，可以关闭此页。</section>"; $("#update").disabled = true; }
  }[b.id];
  if (A) run(b, async () => { await A(); if (S) $("#update").disabled = S.job.running; });
});
addEventListener("hashchange", () => { sim = null; if (edit && !location.hash.startsWith("#holdings")) { edit = null; toast("已放弃未保存的修改"); } render(); scrollTo(0, 0); });
addEventListener("beforeunload", e => { if (edit) e.preventDefault(); });
$("#update").disabled = true; load().catch(e => $("#main").textContent = e.message);
