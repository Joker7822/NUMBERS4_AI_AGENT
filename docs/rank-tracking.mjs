// The original rank summary remains independently readable. This extension
// compares a second one-ticket policy only over the same scored draws.
import {adaptiveNames} from "./adaptive.mjs?v=20261220-rank";

const protocol="448759009f06fe01eefbacb6aca25079bcff540074234bf8b4dd7ca40b782c2c";
const base=Object.keys(adaptiveNames);
export const names={...adaptiveNames,selector:"従来の1口",challenger:"新方式の1口"};
const title=key=>key==="consensus"?"再順位付け":names[key];
const methods=Object.keys(names), cutoffs=[1,5,10,50,100];
const check=v=>{if(!v)throw new Error("順位推移または1口比較の整合性を確認できません");};
const count=(v,max)=>Number.isSafeInteger(v)&&v>=0&&v<=max;
const safe=r=>r?.protocol_sha256===protocol&&r.production_promotion_authorized===false&&
  r.actual_purchase===false&&r.prediction_skill_confirmed===false&&r.tickets_per_model===1;
const day=d=>typeof d==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(d)&&
  Number.isFinite(Date.parse(d))&&new Date(d).toISOString().slice(0,10)===d;
const near=(v,u)=>Number.isFinite(v)&&Math.abs(v-u)<.0000011;
const sum=(items,fn)=>items.reduce((s,i)=>s+fn(i),0);

function verifyPeriod(p,n,comparison=null,tests=false) {
  check(Number.isSafeInteger(n)&&n>0&&p?.evaluated_draws===n&&
    day(p.first_date)&&day(p.last_date)&&(n===1?p.first_date===p.last_date:p.first_date<p.last_date)&&
    count(p.changed_model,n)&&count(p.changed_ticket,p.changed_model));
  for(const key of methods){
    const m=p.models?.[key], previous=comparison?.models[key];
    check(m&&Number.isFinite(m.mean_rank)&&m.mean_rank>=1&&m.mean_rank<=10000);
    if(previous)check(m.mean_rank===previous.mean_rank);
    let last=0;
    for(const k of cutoffs){
      const h=m.hits?.[k];
      check(count(h,n)&&h>=last&&Number.isFinite(m.hit_percent?.[k])&&Math.abs(m.hit_percent[k]-100*h/n)<1e-8);
      if(previous)check(h===previous.hits[k]);
      if(tests&&key!=="uniform"){
        const v=m.bonferroni_p?.[k];
        check(Number.isFinite(v)&&v>=0&&v<=1&&(h!==0||v===1));
      }
      last=h;
    }
  }
  for(const k of cutoffs){
    const a=p.models.selector.hits[k],b=p.models.challenger.hits[k],g=p.gained?.[k],l=p.lost?.[k];
    check(count(g,b)&&count(l,a)&&g-l===b-a&&g+l<=(k===1?p.changed_ticket:p.changed_model));
  }
}

export function verifyLive(live) {
  const c=live?.top_comparison;
  if(c===undefined)return;
  check(safe(c)&&c.scope==="witnessed_verified_ranks_only");
  const p=c.period;
  if(p===null)return;
  check(p&&count(p.evaluated_draws,live.evaluated_draws)&&
    Number.isSafeInteger(p.first_round)&&Number.isSafeInteger(p.last_round)&&
    p.first_round>=live.first_round&&p.last_round<=live.last_round&&p.last_round-p.first_round+1>=p.evaluated_draws);
  verifyPeriod(p,p.evaluated_draws,p.evaluated_draws===live.evaluated_draws?live:null);
  for(const key of [...base,"selector"])for(const k of cutoffs)
    check(p.models[key].hits[k]<=live.models[key].hits[k]);
}

// Validate the point comparison independently against the preceding 500 scores.
function verifyNext(next,adaptive,periods) {
  const c=next.top_choice, incumbent=next.selected_model;
  check(safe(c)&&base.includes(c.selected_model)&&c.number===adaptive.next.numbers[c.selected_model]);
  const scores=c.recent_then_older_points, sizes=next.window_sizes;
  check(Array.isArray(scores)&&scores.length===2);
  const recent=periods.last250??periods.all, combined=periods.last500??periods.all;
  for(const key of base){
    const totals=[recent,combined].map(p=>sum(cutoffs,k=>p.models[key].hits[k]));
    check(scores.every((s,i)=>count(s?.[key],5*sizes[i])&&s[key]===totals[i]-(i?totals[0]:0)));
    if(key!=="uniform"){
      const ranks=[recent,combined].map(p=>Math.round(p.evaluated_draws*p.models[key].mean_rank));
      check(next.recent_then_older_rank_sums.every((s,i)=>s[key]===ranks[i]-(i?ranks[0]:0)));
    }
  }
  const choices=[];
  for(const [i,key] of base.entries()){
    if(key==="uniform"||sizes[1]!==250)continue;
    const points=scores.map(s=>s[key]), ranks=next.recent_then_older_rank_sums.map(s=>s[key]);
    if(Math.max(...ranks)<5000.5*250&&Math.min(...points)>4.15&&
      scores.every(s=>s[key]>s[incumbent])){
      choices.push({key,order:[-Math.min(...points),-points[0]-points[1],Math.max(...ranks),ranks[0]+ranks[1],i]});
    }
  }
  choices.sort((a,b)=>{
    for(let i=0;i<a.order.length;i++)if(a.order[i]!==b.order[i])return a.order[i]-b.order[i];
    return 0;
  });
  check(c.selected_model===(choices[0]?.key??incumbent)&&
    c.reason===(sizes[1]<250?"warmup":choices.length?"top_in_both":"retain"));
}

export function validateTracking(r,adaptive) {
  const t=r.tracking;
  if(t===undefined&&r.next.top_choice===undefined)return;
  check(safe(t)&&t.scope==="secondary_replay_only_not_issued"&&t.officially_verified===false&&
    t.independent_holdout===false&&t.protocol?.base_sha256===r.protocol_sha256&&
    t.protocol.version==="numbers4-straight-top-v1"&&t.hit_test_family_size===120&&
    t.complete_blocks===Math.floor((r.last_round-1)/500));
  const periods=t.periods, end=r.last_round;
  const ranges=[["all",2,end,r.all],["early",2,Math.min(5000,end),r.early]];
  if(r.late)ranges.push(["late",5001,end,r.late]);
  if(end>501)ranges.push(["trained",502,end]);
  for(const n of [100,250,500])if(end>n)ranges.push(["last"+n,end-n+1,end]);
  for(const p of r.blocks)ranges.push(["b"+p.first_round,p.first_round,p.last_round,p]);
  check(periods&&Object.keys(periods).length===ranges.length);
  for(const [key,start,last,source] of ranges){
    const p=periods[key];
    check(p?.first_round===start&&p.last_round===last&&(last!==end||p.last_date===r.last_draw_date));
    verifyPeriod(p,last-start+1,source,["all","early","late"].includes(key));
  }
  verifyNext(r.next,adaptive,periods);
  const blocks=r.blocks.map(p=>"b"+p.first_round);
  const full=blocks.slice(0,t.complete_blocks), all=periods.all;
  check(periods.b2.changed_model===0&&periods.b2.first_date===all.first_date);
  for(let i=1;i<blocks.length;i++)check(periods[blocks[i-1]].last_date<periods[blocks[i]].first_date);
  for(const group of [blocks,["early",...(r.late?["late"]:[])],...(periods.trained?[["b2","trained"]]:[])]){
    const parts=group.map(k=>periods[k]);
    for(const key of methods){
      const m=all.models[key];
      check(near(m.mean_rank,sum(parts,p=>p.evaluated_draws*p.models[key].mean_rank)/all.evaluated_draws));
      for(const k of cutoffs)check(m.hits[k]===sum(parts,p=>p.models[key].hits[k]));
    }
    for(const f of ["changed_model","changed_ticket"])check(all[f]===sum(parts,p=>p[f]));
    for(const f of ["gained","lost"])for(const k of cutoffs)check(all[f][k]===sum(parts,p=>p[f][k]));
  }
  for(const key of methods){
    const mean=k=>periods[k].models[key].mean_rank, profile=t.profiles?.[key];
    const extreme=dir=>full.reduce((a,k)=>a===null||dir*(mean(k)-mean(a))<0?k:a,null);
    check(profile?.best===extreme(1)&&profile.worst===extreme(-1)&&
      profile.above_expectation===full.filter(k=>mean(k)<5000.5).length&&
      profile.below_expectation===full.filter(k=>mean(k)>5000.5).length);
  }
  const rows=t.recent_rows;
  check(Array.isArray(rows)&&rows.length===Math.min(129,end-1));
  for(const [i,row] of rows.entries()){
    check(row?.round===end-rows.length+1+i&&day(row.draw_date)&&(!i||rows[i-1].draw_date<row.draw_date)&&
      typeof row.actual==="string"&&/^[0-9]{4}$/.test(row.actual)&&base.includes(row.baseline)&&base.includes(row.challenger));
    const ranks=row.positions;
    check(methods.every(k=>count(ranks?.[k],10000)&&ranks[k]>0)&&
      ranks.selector===ranks[row.baseline]&&ranks.challenger===ranks[row.challenger]);
  }
  check(rows.at(-1).draw_date===r.last_draw_date);
  const last=rows.slice(-100), recent=periods.last100??all;
  check(last[0].draw_date===recent.first_date);
  for(const key of methods){
    const m=recent.models[key];
    check(near(m.mean_rank,sum(last,x=>x.positions[key])/last.length));
    for(const k of cutoffs)check(m.hits[k]===last.filter(x=>x.positions[key]<=k).length);
  }
}

export function rollingMeans(rows,key){
  const out=[];
  let total=0;
  for(const [i,r] of rows.entries()){
    total+=r.positions[key];
    if(i>=100)total-=rows[i-100].positions[key];
    if(i>=99)out.push({round:r.round,day:r.draw_date,mean:total/100});
  }
  return out;
}

const el=id=>document.getElementById(id);
const fmt=(v,d=0)=>v.toLocaleString("ja-JP",{minimumFractionDigits:d,maximumFractionDigits:d});
const label=(id,v)=>{el(id).textContent=v;};

function drawTrend(rows,key) {
  const last=rows.at(-1), points=rollingMeans(rows,key), graph=el("rank-trend");
  label("rank-latest","第"+fmt(last.round)+"回　"+last.draw_date+"　参考番号 "+last.actual+
    " は "+fmt(last.positions[key])+"位");
  graph.replaceChildren();
  graph.toggleAttribute("hidden",points.length<2);
  if(!points.length){
    label("rank-moving","100回の結果がそろうと平均順位を表示します。");
    return;
  }
  label("rank-moving","直近100回の平均 "+fmt(points.at(-1).mean,2)+"位");
  if(points.length<2)return;
  const ref=5000.5, values=[ref,...points.map(r=>r.mean)];
  const low=Math.max(1,Math.floor((Math.min(...values)-50)/100)*100);
  const high=Math.min(10000,Math.ceil((Math.max(...values)+50)/100)*100);
  const x=i=>46+265*i/(points.length-1), y=v=>12+96*(v-low)/(high-low);
  const add=(tag,attrs,content)=>{
    const n=document.createElementNS("http://www.w3.org/2000/svg",tag);
    for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));
    if(content!==undefined)n.textContent=content;
    graph.append(n);
  };
  graph.setAttribute("aria-label",title(key)+"の100回移動平均。第"+points[0].round+"回の"+
    fmt(points[0].mean,2)+"位から第"+last.round+"回の"+fmt(points.at(-1).mean,2)+"位まで。上ほど高順位。");
  for(const v of [low,high,ref]){
    add("line",{x1:46,x2:311,y1:y(v),y2:y(v),class:v===ref?"trend-ref":"trend-axis"});
    if(v===ref||Math.abs(y(v)-y(ref))>13)
      add("text",{x:41,y:y(v)+4,"text-anchor":"end"},fmt(v,v===ref?1:0));
  }
  add("polyline",{points:points.map((r,i)=>x(i)+","+y(r.mean)).join(" ")});
  add("circle",{cx:x(points.length-1),cy:y(points.at(-1).mean),r:3});
  for(const [i,align] of [[0,"start"],[points.length-1,"end"]])
    add("text",{x:x(i),y:128,"text-anchor":align},points[i].day.replaceAll("-","/"));
}

export function renderTracking(t,period,key) {
  const profile=t.profiles[key], score=period.models[key];
  label("rank-model-period",title(key)+"　"+period.first_date+"〜"+period.last_date);
  const rows=el("rank-cutoffs");
  rows.replaceChildren();
  for(const k of cutoffs){
    const tr=document.createElement("tr");
    [k===1?"1位":k+"位以内",fmt(score.hits[k])+"回",fmt(score.hit_percent[k],4)+"%",fmt(k/100,2)+"%"]
      .forEach((s,i)=>{
        const cell=document.createElement(i?"td":"th");
        if(!i)cell.scope="row";
        cell.textContent=s;tr.append(cell);
      });
    rows.append(tr);
  }
  drawTrend(t.recent_rows,key);
  const periodText=id=>{
    if(!id)return "比較できる500回区間がありません";
    const p=t.periods[id];
    return fmt(p.models[key].mean_rank,2)+"位　"+p.first_date+"〜"+p.last_date+
      "（第"+fmt(p.first_round)+"〜"+fmt(p.last_round)+"回）";
  };
  label("rank-best",periodText(profile.best));
  label("rank-worst",periodText(profile.worst));
  label("rank-blocks","全履歴のうち500回そろった"+t.complete_blocks+"区間で、理論平均より良い区間 "+
    profile.above_expectation+"、悪い区間 "+profile.below_expectation+"。");
}
