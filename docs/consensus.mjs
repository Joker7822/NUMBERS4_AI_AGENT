// This panel uses the same periods as the existing comparison. Never write
// computed ranks back into the signed inputs, or treat an old forecast as new.
const protocol="cb8a577953878105708592522c368d37e515bdbfe5f700c22c688a9e8253589a";
const cuts=[1,5,10,50,100], refs=["adaptive","adjacent","uniform","selector","challenger"];
const check=v=>{if(!v)throw new Error("再順位付けの記録を確認できません");};
const count=(v,n)=>Number.isSafeInteger(v)&&v>=0&&v<=n;
const digits=v=>typeof v==="string"&&/^[0-9]{4}$/.test(v);
const safe=c=>c?.protocol_sha256===protocol&&c.production_promotion_authorized===false&&
  c.prediction_skill_confirmed===false&&c.actual_purchase===false&&c.tickets_per_model===1;
const sum=(items,value)=>items.reduce((s,x)=>s+value(x),0);

function validatePeriod(p,source){
  const n=p?.evaluated_draws;
  check(Number.isSafeInteger(n)&&n>0&&Number.isFinite(p.mean_rank)&&p.mean_rank>=1&&
    p.mean_rank<=10000&&count(p.no_overlap,n));
  let last=0;
  for(const k of cuts){
    const h=p.hits?.[k];
    check(count(h,n)&&h>=last);
    last=h;
  }
  if(source){
    check(n===source.evaluated_draws&&p.first_round===source.first_round&&p.last_round===source.last_round&&
      p.hits[100]===source.models.adaptive.hits[100]&&
      Math.abs(p.mean_rank-source.models.adaptive.mean_rank)<=99*p.hits[100]/n+.0000011);
  }
  for(const k of refs){
    const q=p.paired?.[k];
    check(q&&count(q.changed,n)&&count(q.baseline_hits,n)&&count(q.gained,p.hits[1])&&
      count(q.lost,q.baseline_hits)&&q.gained+q.lost<=q.changed&&
      p.hits[1]-q.baseline_hits===q.gained-q.lost&&p.hits[1]-q.gained<=n-q.changed);
    if(source)check(q.baseline_hits===source.models[k].hits[1]);
  }
  check(p.paired.adaptive.changed<=n-p.no_overlap);
}

export function validateProspective(live){
  const c=live?.consensus;
  if(c===undefined)return;
  check(safe(c)&&c.scope==="witnessed_verified_ranks_only");
  const p=c.period;
  if(p===null)return;
  const other=live.top_comparison?.period;
  check(other&&count(p?.evaluated_draws,other.evaluated_draws)&&Number.isSafeInteger(p.first_round)&&
    Number.isSafeInteger(p.last_round)&&p.first_round>=other.first_round&&p.last_round<=other.last_round&&
    p.last_round-p.first_round+1>=p.evaluated_draws);
  validatePeriod(p,p.evaluated_draws===other.evaluated_draws?other:null);
  for(const k of refs)check(p.paired[k].baseline_hits<=other.models[k].hits[1]);
  check(p.hits[100]<=other.models.adaptive.hits[100]);
}

export function validateConsensus(r,a){
  const c=r.consensus;
  if(c===undefined)return;
  const t=r.tracking, spec=c?.protocol, next=c?.next;
  check(t&&safe(c)&&c.scope==="secondary_replay_only_not_issued"&&c.officially_verified===false&&
    c.independent_holdout===false&&spec?.version==="numbers4-straight-consensus-v1"&&
    spec.ranking_sha256===r.protocol_sha256&&spec.head==="adaptive"&&spec.comparison==="adjacent"&&
    spec.limit===100&&spec.order==="shared_first_min_worst_then_sum_then_adaptive_rank"&&
    spec.remainder==="original_adaptive_order"&&spec.primary_endpoint==="straight_top_1"&&
    safe(next)&&next.version===spec.version&&next.target_round===r.last_round+1&&next.data_cutoff_round===r.last_round);
  for(const k of ["adaptive","adjacent"]){
    const head=next[k];
    check(Array.isArray(head)&&head.length===100&&head.every(digits)&&new Set(head).size===100&&
      head[0]===a.next.numbers[k]);
  }
  const shared=next.adaptive.map((number,i)=>({number,i,j:next.adjacent.indexOf(number)}))
    .filter(x=>x.j>=0).sort((x,y)=>Math.max(x.i,x.j)-Math.max(y.i,y.j)||x.i+x.j-y.i-y.j||x.i-y.i);
  check(next.overlap===shared.length&&next.number===(shared[0]?.number??next.adaptive[0]));
  check(c.periods&&Object.keys(c.periods).length===Object.keys(t.periods).length);
  for(const [id,p] of Object.entries(t.periods))validatePeriod(c.periods[id],p);
  const all=c.periods.all, blocks=r.blocks.map(b=>c.periods["b"+b.first_round]);
  for(const parts of [blocks,[c.periods.early,...(r.late?[c.periods.late]:[])]]){
    check(Math.abs(sum(parts,p=>p.mean_rank*p.evaluated_draws)/all.evaluated_draws-all.mean_rank)<.0000011);
    check(sum(parts,p=>p.no_overlap)===all.no_overlap);
    for(const k of cuts)check(sum(parts,p=>p.hits[k])===all.hits[k]);
    for(const k of refs)for(const f of ["changed","gained","lost"])
      check(sum(parts,p=>p.paired[k][f])===all.paired[k][f]);
  }
  const series=c.recent_ranks;
  check(Array.isArray(series)&&series.length===t.recent_rows.length);
  series.forEach((v,i)=>{
    const x=t.recent_rows[i].positions.adaptive;
    check(count(v,10000)&&v>0&&(x>100?v===x:v<=100));
  });
  const last=series.slice(-100), recent=c.periods.last100??all;
  check(Math.abs(recent.mean_rank-sum(last,x=>x)/last.length)<.000001);
  for(const k of cuts)check(recent.hits[k]===last.filter(x=>x<=k).length);
}

export function extendTracking(r){
  const c=r.consensus, t=r.tracking;
  if(!c)return t;
  const periods={};
  for(const [id,p] of Object.entries(t.periods)){
    const added=c.periods[id], rates={};
    for(const k of cuts)rates[k]=100*added.hits[k]/p.evaluated_draws;
    periods[id]={...p,models:{...p.models,consensus:{...added,hit_percent:rates}}};
  }
  const keys=r.blocks.filter(p=>p.evaluated_draws===500).map(p=>"b"+p.first_round);
  const mean=k=>c.periods[k].mean_rank;
  const sorted=keys.slice().sort((x,y)=>mean(x)-mean(y));
  const profile={best:sorted[0]??null,worst:keys.find(k=>mean(k)===mean(sorted.at(-1)))??null,
    above_expectation:keys.filter(k=>mean(k)<5000.5).length,below_expectation:keys.filter(k=>mean(k)>5000.5).length};
  const recent=t.recent_rows.map((row,i)=>({...row,positions:{...row.positions,consensus:c.recent_ranks[i]}}));
  return {...t,periods,profiles:{...t.profiles,consensus:profile},recent_rows:recent};
}
