"""HTMLレポート生成（銘柄をタップするとページ内でチャートが開く）。"""
from __future__ import annotations

import html
import json
from pathlib import Path

import pandas as pd

from screener.universe import short_name


def _r(x):
    return None if x is None or pd.isna(x) else round(float(x), 2)


def _chart_payload(df: pd.DataFrame, line: pd.Series | None, days: int, mas: list[int]) -> dict:
    full = df.copy()
    for p in mas:
        full[f"ma{p}"] = full["Close"].rolling(p).mean()
    if line is not None:
        full["rs"] = line.reindex(full.index)
        full["rs_hi"] = full["rs"].rolling(252, min_periods=1).max()
    d = full.tail(days)
    out = {
        "t": [i.strftime("%Y-%m-%d") for i in d.index],
        "o": [_r(x) for x in d["Open"]],
        "h": [_r(x) for x in d["High"]],
        "l": [_r(x) for x in d["Low"]],
        "c": [_r(x) for x in d["Close"]],
        "v": [0 if pd.isna(x) else int(x) for x in d["Volume"]],
        "ma": {str(p): [_r(x) for x in d[f"ma{p}"]] for p in mas},
    }
    if line is not None:
        out["rs"] = [_r(x) for x in d["rs"]]
        out["rs_hi"] = [_r(x) for x in d["rs_hi"]]
    return out


def build_report(date_str: str, rows: list[dict], vcp_rows: list[dict], surge_rows: list[dict],
                 prices: dict[str, pd.DataFrame], rs_lines: dict[str, pd.Series],
                 condition_texts: list[str], universe_count: int, fetched_count: int,
                 cfg: dict, archive_dates: list[str], asset_prefix: str,
                 high_rs: list[dict] | None = None) -> str:
    rep = cfg.get("report", {})
    days = rep.get("chart_days", 250)
    mas = rep.get("moving_averages", [10, 21, 50])
    nmax = rep.get("name_max_chars", 6)

    # 2つのリストで同じ銘柄が出てもチャートデータは1つにまとめる
    stocks: dict[str, dict] = {}
    for r in rows + vcp_rows + surge_rows:
        code = r["code"]
        if code not in stocks:
            stocks[code] = {"short": short_name(r["name"])[:nmax],
                            "chart": _chart_payload(prices[code], rs_lines.get(code), days, mas)}
        stocks[code].update(r)
    data = {"stocks": stocks, "mas": mas,
            "lists": {"rs": [r["code"] for r in rows], "vcp": [r["code"] for r in vcp_rows],
                      "surge": [r["code"] for r in surge_rows]},
            "high_rs": [{**r, "short": short_name(r["name"])[:nmax]} for r in (high_rs or [])],
            "reason": {"top_n": int(rep.get("reason_top_n", 20))}}
    data_json = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")

    cond_html = "".join(f"<li>{html.escape(t)}</li>" for t in condition_texts)
    archive_html = "".join(
        f'<a href="{asset_prefix}archive/{d}.html">{d}</a>' for d in archive_dates[:30]
    )

    return TEMPLATE.replace("{{DATE}}", html.escape(date_str)) \
        .replace("{{COUNT}}", str(len(rows)) + (
            "（うち直前 {}）".format(sum(1 for r in rows if r.get("rs_near")))
            if any(r.get("rs_near") for r in rows) else "")) \
        .replace("{{VCOUNT}}", str(len(vcp_rows))) \
        .replace("{{SURGE_DESC}}", "売買代金{:g}億円以上・過去{}日平均比 上位{}".format(
            cfg.get("surge", {}).get("min_turnover", 5e8) / 1e8, cfg.get("surge", {}).get("avg_days", 100),
            cfg.get("surge", {}).get("top_n", 20))) \
        .replace("{{VMIN}}", str(cfg.get("vcp", {}).get("min_score", 0.8))) \
        .replace("{{UNIVERSE}}", f"{universe_count:,}") \
        .replace("{{FETCHED}}", f"{fetched_count:,}") \
        .replace("{{CONDITIONS}}", cond_html) \
        .replace("{{ARCHIVE}}", archive_html or "<span>なし</span>") \
        .replace("{{ASSET}}", asset_prefix) \
        .replace("{{DATA}}", data_json)


def write_site(site_dir: Path, date_str: str, page_for_index: str, page_for_archive: str) -> None:
    (site_dir / "archive").mkdir(parents=True, exist_ok=True)
    (site_dir / "archive" / f"{date_str}.html").write_text(page_for_archive, encoding="utf-8")
    (site_dir / "index.html").write_text(page_for_index, encoding="utf-8")


TEMPLATE = r"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>米国株スクリーニング {{DATE}}</title>
<style>
:root{--bg:#fff;--fg:#1a1a1a;--sub:#6b7280;--line:#e5e7eb;--card:#f3f4f6;--up:#e0393e;--down:#1f8a4c;--accent:#2563eb;--rs:#2563eb}
@media (prefers-color-scheme:dark){:root{--bg:#111318;--fg:#e8e8ea;--sub:#9aa0aa;--line:#2a2e36;--card:#1d2028;--accent:#60a5fa;--rs:#60a5fa}}
*{box-sizing:border-box}
body{margin:0;font-family:-apple-system,BlinkMacSystemFont,"Hiragino Sans","Noto Sans JP",sans-serif;background:var(--bg);color:var(--fg);-webkit-text-size-adjust:100%}
header{padding:16px 16px 8px}
h1{font-size:20px;margin:0 0 4px}
.meta{color:var(--sub);font-size:13px}
details{margin:8px 16px;font-size:13px;color:var(--sub)}
details ul{margin:6px 0;padding-left:20px}
.archive{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px}
.archive a{color:var(--accent);text-decoration:none;border:1px solid var(--line);border-radius:6px;padding:2px 6px}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th{position:sticky;top:0;background:var(--bg);font-size:11px;line-height:1.25;color:var(--sub);font-weight:500;text-align:left;padding:6px 5px;border-bottom:1px solid var(--line);vertical-align:bottom}
td{padding:8px 5px;border-bottom:1px solid var(--line);font-size:14px;white-space:nowrap}
th:first-child,td:first-child{padding-left:10px}th:last-child,td:last-child{padding-right:10px}
th.n,td.n{text-align:right}
tbody tr{cursor:pointer;-webkit-tap-highlight-color:transparent}
tbody tr:active{background:var(--card)}
table.static tbody tr{cursor:default}
table.static tbody tr:active{background:none}
td.name .code{display:block;color:var(--sub);font-size:11px;font-weight:400;line-height:1.2}
td.name{font-weight:600}
td.near{color:var(--sub);white-space:nowrap}
td.near .gap{font-size:11px}
td.name.both,td.name.both .code{color:#dc2626}
.rsb{display:inline-block;min-width:30px;text-align:center;border-radius:6px;padding:2px 6px;font-weight:700;color:#fff}
.hot{color:var(--up);font-weight:700}
.warn{display:inline-block;font-size:10px;color:#b45309;border:1px solid #f59e0b;border-radius:4px;padding:0 3px;margin-left:4px;vertical-align:middle}
.empty{padding:20px 16px;color:var(--sub);text-align:center;white-space:normal}
h2{font-size:16px;margin:22px 10px 4px}h2 small{font-size:12px;color:var(--sub);font-weight:400;margin-left:6px}
.note{font-size:11px;color:var(--sub);padding:6px 10px 28px;margin:0;line-height:1.9}
.copyrow{display:flex;align-items:center;gap:10px;padding:4px 10px 8px}
.copybtn{font-size:13px;padding:7px 12px;white-space:nowrap;flex:none}
.copymsg{font-size:12px;color:var(--sub)}
.st{display:inline-block;font-size:11px;border-radius:5px;padding:1px 5px;font-weight:600;white-space:nowrap}
.st-b{background:var(--up);color:#fff}.st-u{background:#f59e0b;color:#fff}.st-p{background:var(--card);color:var(--sub);border:1px solid var(--line)}
#modal{position:fixed;inset:0;background:var(--bg);display:none;flex-direction:column;z-index:10}
#modal.open{display:flex}
.mhead{display:flex;align-items:center;gap:8px;padding:10px 12px;padding-top:max(10px,env(safe-area-inset-top));border-bottom:1px solid var(--line)}
.mhead .ttl{flex:1;min-width:0}
.mhead .ttl b{display:block;font-size:16px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.mhead .ttl span{display:block;font-size:12px;color:var(--sub);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.btn{border:1px solid var(--line);background:var(--card);color:var(--fg);border-radius:8px;padding:8px 12px;font-size:15px;cursor:pointer}
.btn:disabled{opacity:.35}
.legend{display:flex;gap:10px;flex-wrap:wrap;padding:4px 12px;font-size:11px;color:var(--sub);font-variant-numeric:tabular-nums;min-height:22px}
.plabel{font-size:11px;color:var(--sub);padding:2px 12px 0;border-top:1px solid var(--line)}
#chart{flex:3;min-height:0}
#rschart{flex:1.6;min-height:0}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:4px;padding:8px 12px;padding-bottom:max(8px,env(safe-area-inset-bottom));border-top:1px solid var(--line);font-size:11px}
.stats div{color:var(--sub)}.stats b{display:block;color:var(--fg);font-size:13px;font-variant-numeric:tabular-nums}
.up,.stats b.up{color:var(--up)}.down,.stats b.down{color:var(--down)}
.links{padding:4px 12px;font-size:12px}.links a{color:var(--accent);margin-right:12px}
</style>
</head>
<body>
<header>
  <h1>米国株スクリーニング</h1>
  <div class="meta">{{DATE}} 終値時点 ・ ユニバース {{UNIVERSE}}（RS算出 {{FETCHED}}）</div>
</header>
<details><summary>過去のレポート</summary>
  <div class="archive">{{ARCHIVE}}</div>
  <div style="margin-top:6px">チャート: <a href="https://www.tradingview.com/" target="_blank" rel="noopener" style="color:var(--accent)">TradingView Lightweight Charts</a></div>
</details>
<h2>RSライン52週高値更新 <small>{{COUNT}} 銘柄</small></h2>
<div class="copyrow"><button class="btn copybtn" id="copy-rs" type="button">コピー</button><span class="copymsg"></span></div>
<table>
  <thead><tr><th>コード<br>銘柄名</th><th class="n">RS</th><th class="n">出来<br>高比</th><th class="n">RS高値<br>日ぶり</th><th class="n">営業益<br>YoY</th></tr></thead>
  <tbody id="list-rs"></tbody>
</table>
<h2>ボラティリティ収縮（VCP） <small>{{VCOUNT}} 銘柄</small></h2>
<div class="copyrow"><button class="btn copybtn" id="copy-vcp" type="button">コピー</button><span class="copymsg"></span></div>
<table>
  <thead><tr><th>コード<br>銘柄名</th><th class="n">RS</th><th class="n">出来<br>高比</th><th class="n">スコア</th><th>状態</th><th class="n">営業益<br>YoY</th></tr></thead>
  <tbody id="list-vcp"></tbody>
</table>
<h2>出来高急増</h2>
<div class="copyrow"><button class="btn copybtn" id="copy-surge" type="button">コピー</button><span class="copymsg"></span></div>
<table>
  <thead><tr><th>コード<br>銘柄名</th><th class="n">売買代金<br>倍率</th><th class="n">当日<br>騰落率</th><th class="n">時価<br>総額</th></tr></thead>
  <tbody id="list-surge"></tbody>
</table>
<h2>高RS <small id="hrs-count"></small></h2>
<table class="static">
  <thead><tr><th>コード<br>銘柄名</th><th class="n">RS</th><th class="n">時価<br>総額</th><th class="n">営業益<br>YoY</th></tr></thead>
  <tbody id="list-hrs"></tbody>
</table>

<div id="modal" role="dialog" aria-modal="true">
  <div class="mhead">
    <button class="btn" id="close" aria-label="閉じる">✕</button>
    <div class="ttl"><b id="mname"></b><span id="msub"></span></div>
    <button class="btn" id="prev" aria-label="前の銘柄">‹</button>
    <button class="btn" id="next" aria-label="次の銘柄">›</button>
  </div>
  <div class="legend" id="legend"></div>
  <div id="chart"></div>
  <div class="plabel" id="rslabel">RSライン（株価÷S&amp;P500、252営業日前=100）</div>
  <div id="rschart"></div>
  <div class="links" id="links"></div>
  <div class="stats" id="stats"></div>
</div>

<script src="{{ASSET}}assets/lightweight-charts.standalone.production.js"></script>
<script>
const DATA = {{DATA}};
const S = DATA.stocks;
const MA_COLORS = ["#f59e0b","#8b5cf6","#06b6d4","#ec4899"];
const fmt = (n,d=0)=> n==null||isNaN(n) ? "-" : n.toLocaleString("ja-JP",{minimumFractionDigits:d,maximumFractionDigits:d});
const esc = x => String(x??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const css = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const rsColor = r => r>=90?"#15803d":r>=80?"#16a34a":"#65a30d";

const LISTS = DATA.lists;
const yoyCell = s => `<td class="n ${s.op_yoy>0?'up':s.op_yoy<0?'down':''}">${esc(s.op_yoy_label)}</td>`;
const stBadge = st => st==="ブレイク"?'<span class="st st-b">ブレイク</span>':st&&st.startsWith("上抜け")?'<span class="st st-u">上抜け*</span>':'<span class="st st-p">ピボット中</span>';
function head(s){
  return `<td class="name${s.both?' both':''}"><span class="code">${esc(s.code)}</span>${esc(s.short)}${s.split_warn?'<span class="warn">分割?</span>':''}</td>
    <td class="n"><span class="rsb" style="background:${rsColor(s.rs_rating)}">${s.rs_rating}</span></td>
    <td class="n ${s.volume_ratio>=1.5?'hot':''}">${fmt(s.volume_ratio,2)}</td>`;
}
const CELLS = {
  rs: s => head(s) + (s.rs_near ? `<td class="n near">${s.rs_near_days}${s.rs_near_days_capped?"+":""}<span class="gap">（${fmt(s.rs_gap_pct,2)}%）</span></td>`
    : `<td class="n">${s.rs_high_days==null?"-":s.rs_high_days+(s.rs_high_days_capped?"+":"")}</td>`) + yoyCell(s),
  vcp: s => head(s) + `<td class="n">${fmt(s.vcp_score,2)}</td><td>${stBadge(s.vcp_status)}</td>` + yoyCell(s),
  surge: s => `<td class="name"><span class="code">${esc(s.code)}</span>${esc(s.short)}</td>
    <td class="n"><b>${fmt(s.turnover_ratio,1)}倍</b></td>
    <td class="n ${s.change_pct>0?'up':s.change_pct<0?'down':''}">${s.change_pct>0?"+":""}${fmt(s.change_pct,2)}%</td>
    <td class="n">${capText(s.market_cap)}</td>`,
};
function capText(v){
  if (v==null) return "-";
  return v>=1e12 ? "$"+fmt(v/1e12,2)+"T" : v>=1e9 ? "$"+fmt(v/1e9,1)+"B" : "$"+fmt(v/1e6)+"M";
}

// 出来高急増: Claude に理由を聞く文章をコピー
const DATE_JP = "{{DATE}}".replace(/-0?/g,"/");   // 2026-12-04 → 2026/12/4
function surgePrompt(){
  const items = (LISTS.surge||[]).map(code=>{
    const s=S[code];
    const chg=(s.change_pct>0?"+":"")+fmt(s.change_pct,1)+"%";
    return `${s.code} ${s.name}（${fmt(s.turnover_ratio,1)}倍、${chg}）`;
  });
  return `${DATE_JP}に以下の銘柄の売買代金が急増しました（カッコ内は過去100日平均比と当日騰落率）。それぞれについて、考えられる理由を推察してください。\n`+items.join("、");
}
async function copyText(t){
  try { await navigator.clipboard.writeText(t); return true; }
  catch(e){
    const ta=document.createElement("textarea"); ta.value=t; ta.setAttribute("readonly","");
    ta.style.position="fixed"; ta.style.opacity="0"; document.body.appendChild(ta); ta.select();
    let ok=false; try{ ok=document.execCommand("copy"); }catch(_){}
    document.body.removeChild(ta); return ok;
  }
}
// RSライン・VCP: 買われている理由を Claude に推測させる文章
const REASON_N = (DATA.reason||{}).top_n || 20;
const REASON_HEAD = {
  rs: ["RSライン52週高値更新", "いずれもS&P500に対して強い値動きが続いています（「RSライン高値まで」とある銘柄は高値更新の直前）。"],
  vcp: ["ボラティリティ収縮（VCP）", "上昇トレンドの中で値幅を縮めながら高値圏で推移しています。"],
};
function reasonPrompt(name){
  const all = LISTS[name]||[], codes = all.slice(0, REASON_N);
  const items = codes.map(code=>{
    const s=S[code], f=[`RS ${s.rs_rating}`];
    if (name==="vcp") f.push(`VCPスコア${fmt(s.vcp_score,2)}`, s.vcp_status);
    if (s.rs_near) f.push(`RSライン高値まで${fmt(s.rs_gap_pct,2)}%（ブレイクすれば${s.rs_near_days}${s.rs_near_days_capped?"日以上":"日"}ぶり）`);
    f.push(`営業益${s.op_yoy_label||"-"}`);
    return `${s.code} ${s.name}（${f.join("、")}）`;
  });
  const scope = all.length>codes.length ? `（全${all.length}銘柄のうち上位${codes.length}銘柄）` : "";
  const [title, desc] = REASON_HEAD[name];
  const extra = name==="vcp" ? "\n・今後のブレイク（高値更新）のきっかけになりそうな材料（決算日・イベントなど）" : "";
  const note = name==="vcp" ? "RS＝RSレーティング、VCPスコア＝0〜1、状態＝当日のピボット判定、営業益＝直近四半期の前年同期比" : "RS＝RSレーティング、営業益＝直近四半期の前年同期比";
  return `${DATE_JP}の米国株スクリーニングで「${title}」に該当した銘柄です${scope}。
${desc}各銘柄が買われている理由を、Web検索で直近の情報を確認したうえで推測してください。

【調べること】
・上昇が始まった時期と、そのきっかけになった出来事（日付つき）
・理由の種類: 決算・業績予想の修正／テーマ・需要拡大／株主還元（自社株買い・増配）／M&A・TOB・資本提携／アクティビスト／指数採用・需給／業界全体やマクロ要因（金利・為替など）／その他
・その理由が今後も続きそうか（一過性か、持続的か）${extra}

【出力】
・表: コード／銘柄名／主な理由（1〜2文）／理由の種類／きっかけの時期／持続性（高・中・低）／確度（高・中・低）
・最後に、複数の銘柄に共通する買われ方（同じテーマや業界など）があれば、2〜3行で

【注意】
・根拠にしたニュース・開示の日付を添えてください
・はっきりした材料が見つからない場合は推測で埋めず、「材料不明」としたうえで考えられる可能性を書いてください

【銘柄】（${note}）
${items.join("\n")}`;
}
const PROMPTS = {rs:()=>reasonPrompt("rs"), vcp:()=>reasonPrompt("vcp"), surge:surgePrompt};
for (const name of Object.keys(PROMPTS)) {
  const btn=document.getElementById("copy-"+name), msg=btn.nextElementSibling;
  if (!(LISTS[name]||[]).length) btn.disabled=true;
  btn.onclick = async ()=>{
    const ok = await copyText(PROMPTS[name]());
    msg.textContent = ok ? "コピーしました。Claudeアプリに貼り付けて送信してください" : "コピーできませんでした";
    setTimeout(()=>{ msg.textContent=""; }, 6000);
  };
}
for (const name of ["rs","vcp","surge"]) {
  const tb = document.getElementById("list-"+name);
  const codes = LISTS[name];
  if (!codes.length) tb.innerHTML = `<tr><td colspan="6" class="empty">本日、条件に合う銘柄はありませんでした。</td></tr>`;
  codes.forEach((code,i)=>{
    const tr = document.createElement("tr");
    tr.innerHTML = CELLS[name](S[code]);
    tr.onclick = ()=>openChart(name,i);
    tb.appendChild(tr);
  });
}
// 高RS（チャートなし）
{
  const hrs = DATA.high_rs||[], tb=document.getElementById("list-hrs");
  document.getElementById("hrs-count").textContent = hrs.length+" 銘柄";
  tb.innerHTML = hrs.length ? hrs.map(s=>`<tr><td class="name"><span class="code">${esc(s.code)}</span>${esc(s.short)}</td>
    <td class="n"><span class="rsb" style="background:${rsColor(s.rs_rating)}">${s.rs_rating}</span></td>
    <td class="n">${capText(s.market_cap)}</td>${yoyCell(s)}</tr>`).join("")
    : `<tr><td colspan="4" class="empty">本日、条件に合う銘柄はありませんでした。</td></tr>`;
}

const modal = document.getElementById("modal");
const el = document.getElementById("chart"), el2 = document.getElementById("rschart");
let chart=null, chart2=null, curList=null, cur=-1, pushed=false;

function openChart(name,i){
  curList=name; cur=i; const s=S[LISTS[name][i]];
  modal.classList.add("open");
  document.body.style.overflow="hidden";
  const h="#"+name+"-"+s.code;
  if (location.hash!==h){ history.pushState({name,i}, "", h); pushed=true; }
  document.getElementById("mname").textContent = s.name;
  const cap = s.market_cap ? ` ・ 時価総額 ${capText(s.market_cap)}` : "";
  document.getElementById("msub").textContent = `${s.code} ・ ${s.market||""}${s.sector?" ・ "+s.sector:""}${cap}`;
  document.getElementById("prev").disabled = i===0;
  document.getElementById("next").disabled = i===LISTS[name].length-1;
  document.getElementById("stats").innerHTML =
    `<div>終値<b>${fmt(s.close,2)}</b></div><div>前日比<b class="${s.change_pct>=0?'up':'down'}">${s.change_pct>0?"+":""}${fmt(s.change_pct,2)}%</b></div>`+
    (s.rs_rating!=null?`<div>RSレーティング<b>${s.rs_rating}</b></div><div>出来高比<b>${fmt(s.volume_ratio,2)}</b></div>`:"")+
    (s.turnover_ratio!=null?`<div>売買代金倍率<b>${fmt(s.turnover_ratio,1)}倍</b></div><div>売買代金<b>$${fmt(s.turnover/1e6,1)}M</b></div>`:"")+
    (s.rs_near?`<div>RS高値まで<b>${fmt(s.rs_gap_pct,2)}%</b></div><div>ブレイクなら<b>${s.rs_near_days}${s.rs_near_days_capped?"日以上":"日ぶり"}</b></div>`:"")+
    (s.rs_high_days!=null?`<div>RS高値更新<b>${s.rs_high_days+(s.rs_high_days_capped?"日以上":"日ぶり")}</b></div>`:"")+
    (s.vcp_score!=null?`<div>VCPスコア<b>${fmt(s.vcp_score,2)}</b></div><div>状態<b>${esc(s.vcp_status)}</b></div><div>ピボット<b>${fmt(s.vcp_pivot,1)}</b></div>`+
      `<div style="grid-column:span 2">収縮<b>${(s.vcp_contractions||[]).map(c=>c.depth.toFixed(1)+"%").join(" → ")}</b></div>`+
      `<div style="grid-column:span 4;font-size:10px">内訳 最後${fmt(s.vcp_parts.last_depth,2)} 値動き${fmt(s.vcp_parts.volatility,2)} 出来高${fmt(s.vcp_parts.volume_dryup,2)} 漸減${fmt(s.vcp_parts.shrinking,2)} 高値横ばい${fmt(s.vcp_parts.highs_flat,2)} 回数${fmt(s.vcp_parts.count,2)} 最初${fmt(s.vcp_parts.first_depth,2)} 安値切上${fmt(s.vcp_parts.lows_rising,2)}</div>`:"")+
    (s.op_yoy_label!=null?`<div>営業益YoY<b class="${s.op_yoy>0?'up':s.op_yoy<0?'down':''}">${esc(s.op_yoy_label)}</b></div>`+
    `<div style="grid-column:span 2">決算期<b>${s.op_period?esc(s.op_period.replace("-","/"))+"期（四半期）":"-"}</b></div>`:"");
  document.getElementById("links").innerHTML =
    `<a href="https://finance.yahoo.com/quote/${encodeURIComponent(s.code)}" target="_blank" rel="noopener">Yahoo Finance</a>`+
    `<a href="https://us.kabutan.jp/stocks/${encodeURIComponent(s.code.replace("-","."))}" target="_blank" rel="noopener">株探US</a>`+
    `<a href="https://www.tradingview.com/" target="_blank" rel="noopener" style="float:right;color:var(--sub)">Charts by TradingView</a>`;
  draw(s);
}

function baseOpts(showTime){
  const fg=css("--fg"), line=css("--line"), bg=css("--bg");
  return {
    autoSize:true,
    layout:{background:{color:bg},textColor:fg,fontSize:11,attributionLogo:false},
    grid:{vertLines:{color:line},horzLines:{color:line}},
    rightPriceScale:{borderColor:line,minimumWidth:84},
    timeScale:{borderColor:line,visible:showTime},
    crosshair:{mode:0},
    localization:{locale:"ja-JP",dateFormat:"yyyy/MM/dd"},
    handleScale:{axisPressedMouseMove:false},
  };
}

function draw(s){
  if (chart){ chart.remove(); chart=null; }
  if (chart2){ chart2.remove(); chart2=null; }
  const c=s.chart, n=c.t.length, up=css("--up"), down=css("--down"), rsc=css("--rs");

  // 株価チャート
  chart = LightweightCharts.createChart(el, {...baseOpts(false), rightPriceScale:{...baseOpts().rightPriceScale, scaleMargins:{top:0.05,bottom:0.22}}});
  const candles = chart.addCandlestickSeries({upColor:up,downColor:down,borderUpColor:up,borderDownColor:down,wickUpColor:up,wickDownColor:down});
  candles.setData(c.t.map((t,k)=>({time:t,open:c.o[k],high:c.h[k],low:c.l[k],close:c.c[k]})).filter(x=>x.open!=null&&x.close!=null));
  const vol = chart.addHistogramSeries({priceFormat:{type:"volume"},priceScaleId:"vol",lastValueVisible:false,priceLineVisible:false});
  chart.priceScale("vol").applyOptions({scaleMargins:{top:0.82,bottom:0}});
  vol.setData(c.t.map((t,k)=>({time:t,value:c.v[k],color:(c.c[k]>=c.o[k]?up:down)+"66"})));
  DATA.mas.forEach((p,j)=>{
    const ser = chart.addLineSeries({color:MA_COLORS[j%MA_COLORS.length],lineWidth:1,priceLineVisible:false,lastValueVisible:false,crosshairMarkerVisible:false});
    ser.setData(c.t.map((t,k)=>({time:t,value:c.ma[p][k]})).filter(x=>x.value!=null));
  });

  // RSラインチャート
  chart2 = LightweightCharts.createChart(el2, {...baseOpts(true), rightPriceScale:{...baseOpts().rightPriceScale, scaleMargins:{top:0.1,bottom:0.1}}});
  const rsSer = chart2.addLineSeries({color:rsc,lineWidth:2,priceLineVisible:false,lastValueVisible:true});
  const rsData = (c.rs||[]).map((v,k)=>v==null?{time:c.t[k]}:{time:c.t[k],value:v});
  rsSer.setData(rsData);
  rsSer.createPriceLine({price:100,color:css("--sub"),lineWidth:1,lineStyle:2,axisLabelVisible:false,title:""});
  const hiSer = chart2.addLineSeries({color:css("--sub"),lineWidth:1,lineStyle:1,priceLineVisible:false,lastValueVisible:false,crosshairMarkerVisible:false});
  hiSer.setData((c.rs_hi||[]).map((v,k)=>v==null?{time:c.t[k]}:{time:c.t[k],value:v}));
  // 2つのチャートの表示範囲・十字線を同期
  let syncing=false;
  const sync=(a,b)=>a.timeScale().subscribeVisibleLogicalRangeChange(r=>{ if(!r||syncing)return; syncing=true; b.timeScale().setVisibleLogicalRange(r); syncing=false; });
  sync(chart,chart2); sync(chart2,chart);
  let from=n-126;   // 全一覧とも約6か月分を表示（スクロールで1年分まで遡れる）
  const range={from:Math.max(0,from),to:n+2};
  chart.timeScale().setVisibleLogicalRange(range);
  chart2.timeScale().setVisibleLogicalRange(range);

  const legend=document.getElementById("legend");
  const showLegend=k=>{
    if(k==null||k<0||k>=n) k=n-1;
    legend.innerHTML = `<span>${c.t[k]}</span><span>終${fmt(c.c[k],1)}</span><span>出来高 ${fmt(c.v[k])}</span>`+
      DATA.mas.map((p,j)=>`<span style="color:${MA_COLORS[j%MA_COLORS.length]}">MA${p} ${fmt(c.ma[p][k],0)}</span>`).join("")+
      `<span style="color:${rsc}">RS ${fmt((c.rs||[])[k],1)}</span>`;
  };
  showLegend();
  const onMove=(src,dst,dstSer)=>p=>{
    const k = p&&p.logical!=null?Math.round(p.logical):null;
    showLegend(k);
    if(p&&p.time&&k!=null&&k>=0&&k<n){ const v = dst===chart2 ? (c.rs||[])[k] : c.c[k]; if(v!=null) dst.setCrosshairPosition(v,p.time,dstSer); }
    else dst.clearCrosshairPosition();
  };
  chart.subscribeCrosshairMove(onMove(chart,chart2,rsSer));
  chart2.subscribeCrosshairMove(onMove(chart2,chart,candles));
}

function closeChart(fromPop){
  modal.classList.remove("open");
  document.body.style.overflow="";
  if (chart){ chart.remove(); chart=null; }
  if (chart2){ chart2.remove(); chart2=null; }
  cur=-1; curList=null;
  if(fromPop) { pushed=false; return; }
  if(pushed){ pushed=false; history.back(); } else history.replaceState(null,"",location.pathname+location.search);
}
function move(d){ const j=cur+d, L=LISTS[curList]; if(j>=0&&j<L.length){ history.replaceState({name:curList,i:j},"","#"+curList+"-"+L[j]); openChart(curList,j);} }
function fromHash(){
  const m=location.hash.match(/^#(rs|vcp|surge)-(.+)$/); if(!m) return null;
  const i=LISTS[m[1]].indexOf(decodeURIComponent(m[2])); return i>=0?[m[1],i]:null;
}
document.getElementById("close").onclick=()=>closeChart(false);
document.getElementById("prev").onclick=()=>move(-1);
document.getElementById("next").onclick=()=>move(1);
document.addEventListener("keydown",e=>{ if(cur<0)return; if(e.key==="Escape")closeChart(false); if(e.key==="ArrowLeft")move(-1); if(e.key==="ArrowRight")move(1); });
window.addEventListener("popstate",()=>{ const h=fromHash(); if(h) openChart(...h); else if(cur>=0) closeChart(true); });
{ const h=fromHash(); if(h) openChart(...h); }
</script>
</body>
</html>
"""
