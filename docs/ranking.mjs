import {extendTracking,validateConsensus,validateProspective} from "./consensus.mjs?v=20261220-consensus";
import {names as tracked, validateTracking, verifyLive, renderTracking} from "./rank-tracking.mjs?v=20261220-consensus";
import {candidateWindow} from "./overview.mjs?v=20261220-week";
import {adaptiveNames} from "./adaptive.mjs?v=20261220-rank";

const labels={...adaptiveNames,selector:"1口選択"};
const models=Object.keys(adaptiveNames), methods=Object.keys(labels);
const cutoffs=[1,5,10,50,100];
const protocol="43bdeb6813d715e7317d324f54f2009dd4b64eac7de0e8eced3fc2fd74305e3e";
const count=(n,max=Number.MAX_SAFE_INTEGER)=>Number.isSafeInteger(n)&&n>=0&&n<=max;
const allowed=r=>r?.protocol_sha256===protocol&&r.tickets_per_model===1&&
  r.production_promotion_authorized===false&&r.prediction_skill_confirmed===false&&r.actual_purchase===false;
const check=condition=>{if(!condition)throw new Error("順位比較と検証記録が一致しません");};
const sum=(arr,fn)=>arr.reduce((s,item)=>s+fn(item),0);

function validatePeriod(p,n,tests) {
  check(count(n)&&p?.evaluated_draws===n);
  for(const name of methods) {
    const m=p.models?.[name];
    check(m&&(n?Number.isFinite(m.mean_rank)&&m.mean_rank>=1&&m.mean_rank<=10000:m.mean_rank===null));
    let previous=0;
    for(const k of cutoffs) {
      const hits=m.hits?.[k];
      check(count(hits,n)&&hits>=previous);
      previous=hits;
      if(tests&&name!=="uniform") {
        const prob=m.bonferroni_p?.[k];
        check(Number.isFinite(prob)&&prob>=0&&prob<=1&&(hits>0||prob===1));
      }
    }
    if(name!=="selector") {
      check(count(p.choices?.[name],n)&&count(p.choice_hits?.[name],Math.min(p.choices[name],m.hits[1])));
    }
  }
  check(sum(models,k=>p.choices[k])===n&&sum(models,k=>p.choice_hits[k])===p.models.selector.hits[1]);
}

function validateTotal(all,parts) {
  for(const key of methods) {
    const m=all.models[key];
    const mean=sum(parts,p=>p.evaluated_draws*p.models[key].mean_rank)/all.evaluated_draws;
    check(Math.abs(m.mean_rank-mean)<.0000011);
    for(const k of cutoffs)check(m.hits[k]===sum(parts,p=>p.models[key].hits[k]));
    if(key!=="selector") {
      for(const field of ["choices","choice_hits"])check(all[field][key]===sum(parts,p=>p[field][key]));
    }
  }
}

function validateChoice(next,a,last) {
  check(allowed(next)&&next.version==="numbers4-straight-rank-v1"&&
    next.target_round===last+1&&next.data_cutoff_round===last&&models.includes(next.selected_model)&&
    next.number===a.next.numbers[next.selected_model]&&/^[0-9a-f]{64}$/.test(next.adaptive_record_sha256));
  const sizes=[Math.min(250,last-1),Math.max(0,Math.min(250,last-251))];
  check(sizes.every((size,i)=>next.window_sizes?.[i]===size));
  let chosen="uniform", worst=Infinity, total=Infinity;
  for(const name of models.slice(1)) {
    const pair=sizes.map((size,i)=>next.recent_then_older_rank_sums?.[i]?.[name]);
    check(pair.every((v,i)=>count(v,10000*sizes[i])&&v>=sizes[i]));
    const w=Math.max(...pair), t=pair[0]+pair[1];
    if(sizes[1]===250&&w<250*5000.5&&(w<worst||(w===worst&&t<total))){
      chosen=name;worst=w;total=t;
    }
  }
  check(next.selected_model===chosen&&next.reason===(sizes[1]<250?"warmup":
    chosen==="uniform"?"no_eligible_model":"two_windows"));
}

export function validateRanks(s) {
  const live=s.auto_learning?.rank_research;
  if(live!==undefined) {
    const n=live?.evaluated_draws, base=s.auto_learning.adaptive_research;
    check(allowed(live)&&live.scope==="witnessed_verified_ranks_only"&&base&&count(n,base.evaluated_draws));
    validatePeriod(live,n,false);
    check(n?count(live.first_round)&&count(live.last_round)&&live.first_round>=base.first_round&&
      live.last_round<=base.last_round&&live.last_round-live.first_round+1>=n:
      live.first_round===null&&live.last_round===null);
    for(const key of models)check(live.models[key].hits[1]<=base.models[key].straight_hits);
  }
  verifyLive(live);
  validateProspective(live);
  const r=s.straight_ranks;
  if(r==null)return;
  const a=s.adaptive_straight, last=r.last_round;
  check(allowed(r)&&a&&r.version==="numbers4-straight-rank-v1"&&r.scope==="secondary_replay_only_not_issued"&&
    r.officially_verified===false&&r.independent_holdout===false&&r.uniform_expected_rank===5000.5&&
    r.hit_test_family_size===105&&r.protocol?.adaptive_sha256===a.protocol_sha256&&
    count(last)&&last>=2&&last===a.last_round&&r.last_draw_date===a.last_draw_date&&
    r.archive_git_blob_sha1===a.archive_git_blob_sha1);
  for(const key of ["all","early","late"]) {
    if(key==="late"&&last<=5000){check(r.late===null);continue;}
    const p=r[key], adaptive=a[key];
    validatePeriod(p,adaptive.evaluated_draws,true);
    check(p.first_round===adaptive.first_round&&p.last_round===adaptive.last_round);
    for(const name of models)check(p.models[name].hits[1]===adaptive.models[name].straight_hits);
  }
  check(Array.isArray(r.blocks)&&r.blocks.length===Math.ceil((last-1)/500));
  r.blocks.forEach((p,i)=>{
    const start=2+500*i, end=Math.min(start+499,last);
    validatePeriod(p,end-start+1,false);
    check(p.first_round===start&&p.last_round===end);
  });
  check(r.blocks[0].choices.uniform===r.blocks[0].evaluated_draws);
  validateTotal(r.all,r.blocks);
  validateTotal(r.all,r.late?[r.early,r.late]:[r.early]);
  validateChoice(r.next,a,last);
  validateTracking(r,a);
  validateConsensus(r,a);
}

export function renderRanks(data) {
  const el=id=>document.getElementById(id);
  const text=(id,value)=>{el(id).textContent=value;};
  const fmt=(n,d=0)=>n.toLocaleString("ja-JP",{minimumFractionDigits:d,maximumFractionDigits:d});
  const live=data.auto_learning?.rank_research, r=data.straight_ranks;
  text("rank-live",data.auto_learning?.integrity_blocker?"照合保留":live?.evaluated_draws?
    fmt(live.evaluated_draws)+"回中 "+fmt(live.models.selector.hits[1])+"回的中、平均"+fmt(live.models.selector.mean_rank,2)+"位":
    "照合済みの成績なし");
  const paired=live?.top_comparison?.period;
  if(!data.auto_learning?.integrity_blocker&&paired)
    text("rank-live",el("rank-live").textContent+"。新旧とも事前記録のある"+fmt(paired.evaluated_draws)+
      "回の完全一致は従来 "+paired.models.selector.hits[1]+"回、新方式 "+paired.models.challenger.hits[1]+"回");
  const witnessed=live?.consensus?.period;
  if(!data.auto_learning?.integrity_blocker&&witnessed)
    text("rank-live",el("rank-live").textContent+"。再順位付けは事前照合済み"+fmt(witnessed.evaluated_draws)+
      "回中 "+fmt(witnessed.hits[1])+"回的中");
  const period=el("rank-period"), cutoff=el("rank-k"), body=el("rank-rows"),model=el("rank-model");
  const previous=period.value;
  period.onchange=cutoff.onchange=model.onchange=null;
  period.replaceChildren();
  body.replaceChildren();
  el("rank-panel").hidden=!r;
  if(!r)return;
  const next=r.next, t=extendTracking(r), c=r.consensus;
  const active=c?{...tracked,consensus:"再順位付け"}:t?tracked:labels;
  const observed=candidateWindow({...data,latest_research_forecast:next}).hold;
  text("rank-label",observed?"対象回を確認中":"第"+fmt(next.target_round)+"回・従来の研究1口");
  text("rank-pick",observed?"表示保留":labels[next.selected_model]+"　"+next.number);
  text("rank-reason",observed||(next.reason==="warmup"?"500回の準備期間は一様基準を使います。":
    next.reason==="no_eligible_model"?"両区間で条件を満たす方式がないため一様基準を使います。":
    "直近250回とその前250回で、理論平均より良い方式のうち、悪い方の区間の平均順位が最も良い方式を選択しました。"));
  el("rank-challenger").hidden=!t||Boolean(observed);
  el("rank-analysis").hidden=!t;
  el("consensus-pick").hidden=!c||Boolean(observed);
  el("consensus-paired").hidden=!c;
  if(c&&!observed){
    const pick=c.next;
    text("consensus-number",pick.number+"（未発行）");
    text("consensus-reason",pick.overlap?
      "動的合成と隣接桁の上位100件に共通する"+fmt(pick.overlap)+"件から、両方式のうち低い方の順位が最も良い番号を選択。動的合成で"+
      fmt(pick.adaptive.indexOf(pick.number)+1)+"位、隣接桁で"+fmt(pick.adjacent.indexOf(pick.number)+1)+"位です。":
      "共通する上位100件がないため、動的合成の1位を維持します。");
  }else{
    text("consensus-number","");text("consensus-reason","");
  }
  if(t){
    const other=next.top_choice;
    const why=other.reason==="top_in_both"?"両区間で上位の得点が高い方式に変更":
      other.reason==="warmup"?"準備中のため従来と同じ":"切替条件を満たさず従来を維持";
    text("rank-alternative",observed?"表示保留":labels[other.selected_model]+"　"+other.number+"（"+why+"）");
    const prev=model.value;
    model.replaceChildren();
    for(const [key,name] of Object.entries(active))model.add(new Option(name,key));
    model.value=Object.hasOwn(active,prev)?prev:"selector";
  }
  const choices=new Map();
  const option=(id,title,p)=>{
    if(!p)return;
    choices.set(id,t?t.periods[id]:p);
    period.add(new Option(title,id));
  };
  option("all","全評価期間",r.all);
  for(const n of [100,250,500])option("last"+n,"直近"+n+"回",t?.periods["last"+n]);
  option("trained","準備後（第502回以降）",t?.periods.trained);
  option("early","第5,000回まで",r.early);
  option("late","第5,001回以降",r.late);
  r.blocks.forEach(p=>option("b"+p.first_round,"第"+fmt(p.first_round)+"〜"+fmt(p.last_round)+"回",p));
  if(choices.has(previous))period.value=previous;
  const update=()=>{
    const p=choices.get(period.value), k=Number(cutoff.value), n=p.evaluated_draws;
    text("rank-range","第"+fmt(p.first_round)+"〜"+fmt(p.last_round)+"回の"+fmt(n)+"回分　理論該当率 "+fmt(k/100,2)+"%");
    text("rank-count",k===1?"1位":k+"位以内");
    body.replaceChildren();
    for(const [name,title] of Object.entries(active)){
      const row=document.createElement("tr"), h=document.createElement("th"), m=p.models[name];
      h.scope="row";h.textContent=title;row.append(h);
      if(name==="selector"||name==="challenger"||name==="consensus")row.className="rank-"+name;
      for(const value of [fmt(m.mean_rank,2),fmt(m.hits[k])+"回",fmt(100*m.hits[k]/n,4)+"%"]){
        const cell=document.createElement("td");cell.textContent=value;row.append(cell);
      }
      body.append(row);
    }
    if(t){
      text("rank-breakdown","モデルの切替 "+fmt(p.changed_model)+"回、実際に番号が変わったのは"+
        fmt(p.changed_ticket)+"回。"+(k===1?"完全一致":k+"位以内")+"は新方式だけ "+
        fmt(p.gained[k])+"回、従来だけ "+fmt(p.lost[k])+"回。");
      renderTracking(t,p,model.value);
    }else{
      text("rank-breakdown","一様基準を直接採用 "+fmt(p.choices.uniform)+"回、そのうち完全一致 "+fmt(p.choice_hits.uniform)+"回。");
    }
    if(c){
      const diff=p.models.consensus.paired.selector;
      text("consensus-paired","従来の1口と再順位付けで番号が異なったのは"+fmt(diff.changed)+
        "回。完全一致は再順位付けのみ "+fmt(diff.gained)+"回、従来のみ "+fmt(diff.lost)+
        "回です。再順位付けは動的合成の上位100件の順序だけを変えます。");
    }
    const tail=p.models.selector.bonferroni_p?.[k], alt=p.models.challenger?.bonferroni_p?.[k];
    text("rank-test",tail===undefined?"区間別の数字は時期による変動を見るための集計です。":
      "一様・独立な抽せんと比較した補正後のp値　従来 "+tail.toPrecision(3)+
      (t?" ／ 新方式 "+alt.toPrecision(3):"")+"（"+(t?120:105)+"比較、再順位付けを除く過去の参考値）。");
  };
  period.onchange=cutoff.onchange=update;
  model.onchange=()=>renderTracking(t,choices.get(period.value),model.value);
  update();
}
