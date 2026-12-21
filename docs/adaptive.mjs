// Research-only STRAIGHT forecasts have no authority over issued advice.
const version="numbers4-adaptive-straight-v1";
const protocol="5481530203341df7cf7739d672da888389db4a583cf4a5b7a78974beb05ad747";
const names={uniform:"一様基準",expanding:"全期間",adjacent:"隣接桁",gap:"空白期間",
             lag:"出現周期",adaptive:"動的合成",guarded:"2区間判定"};
export {names as adaptiveNames};
const experts=["expanding","adjacent","gap","lag"];
const bases=["uniform",...experts];
const check=value=>{if(!value)throw new Error("ストレートのモデル比較と検証記録が一致しません");};
const count=(x,limit=Number.MAX_SAFE_INTEGER)=>Number.isSafeInteger(x)&&x>=0&&x<=limit;
const probability=x=>Number.isFinite(x)&&x>=0&&x<=1;
const research=x=>x?.actual_purchase===false&&x.production_promotion_authorized===false&&
  x.prediction_skill_confirmed===false;
const near=(a,b)=>Math.abs(a-b)<1e-10;

function validatePeriod(c,n,historical) {
  check(research(c)&&count(n)&&c.evaluated_draws===n&&c.uniform_expected_hits===n/10000&&
        count(c.guarded_uniform_only_draws,n));
  for(const name of experts) {
    check(count(c.demotions?.[name],n)&&count(c.deterioration_draws?.[name],n));
  }
  for(const name of Object.keys(names)) {
    const m=c.models?.[name];
    check(count(m?.straight_hits,n)&&[m.mean_log_edge,m.mean_brier_edge].every(
      value=>n?Number.isFinite(value):value===null));
    if(name==="uniform"&&n)check(m.mean_log_edge===0&&m.mean_brier_edge===0);
    if(historical&&name!=="uniform") {
      const p=m.hit_tail_exploratory;
      check(probability(p)&&probability(m.bonferroni_hit_tail_exploratory)&&
            near(m.bonferroni_hit_tail_exploratory,Math.min(1,18*p))&&
            (m.straight_hits!==0||p===1)&&
            (m.straight_hits!==1||near(p,1-Math.pow(.9999,n))));
    }
  }
}

export function validateAdaptive(s) {
  const witnessed=s.auto_learning?.adaptive_research;
  if(witnessed!==undefined) {
    const n=witnessed?.evaluated_draws;
    check(witnessed?.scope==="witnessed_verified_straight_only"&&witnessed.protocol_sha256===protocol&&
          count(n,s.auto_learning.eligible_prospective_draws));
    validatePeriod(witnessed,n,false);
    check(n?count(witnessed.first_round)&&witnessed.first_round>=2&&count(witnessed.last_round)&&
            witnessed.last_round-witnessed.first_round+1>=n:
            witnessed.first_round===null&&witnessed.last_round===null);
  }
  const r=s.adaptive_straight;
  if(r==null)return;
  const last=r.last_round,p=r.next,e=s.expanding_straight;
  check(research(r)&&r.version===version&&r.protocol_sha256===protocol&&r.scope==="secondary_replay_only_not_issued"&&
        r.purchase_decision==="SKIP"&&r.tickets_per_model===1&&r.officially_verified===false&&
        r.independent_holdout===false&&r.hit_test_family_size===18&&r.split_round===5000&&
        count(last)&&last>=2&&last===s.historical_archive?.last_round&&last===e?.last_round&&
        r.archive_git_blob_sha1===s.historical_archive.git_blob_sha1&&
        r.archive_git_blob_sha1===s.online_prequential_replay?.archive_git_blob_sha1&&
        r.last_draw_date===s.historical_archive.last_draw_date);
  const stability=r.stability;
  check(stability?.block_size===500&&stability.full_blocks===Math.floor((last-1)/500)&&
        stability.remaining_draws===(last-1)%500&&Array.isArray(stability.adaptive_blocks)&&
        stability.adaptive_blocks.length===stability.full_blocks&&
        stability.adaptive_blocks.every((b,i)=>b.first_round===i*500+2&&b.last_round===i*500+501&&
          Number.isFinite(b.mean_log_edge)&&Number.isFinite(b.mean_brier_edge)&&count(b.straight_hits,500))&&
        stability.both_scores_positive?.adaptive===stability.adaptive_blocks.filter(b=>
          b.mean_log_edge>0&&b.mean_brier_edge>0).length);
  const period=(c,start,end)=>{
    validatePeriod(c,end-start+1,true);
    check(c.first_round===start&&c.last_round===end);
  };
  period(r.all,2,last);
  period(r.early,2,Math.min(last,5000));
  if(last>5000)period(r.late,5001,last);
  else check(r.late===null);
  for(const key of Object.keys(names)) {
    const m=r.all.models[key],a=r.early.models[key],b=r.late?.models[key];
    check(m.straight_hits===a.straight_hits+(b?.straight_hits??0));
    for(const metric of ["mean_log_edge","mean_brier_edge"]) {
      const mean=(a[metric]*r.early.evaluated_draws+(b?.[metric]??0)*(r.late?.evaluated_draws??0))/(last-1);
      check(near(m[metric],mean));
    }
  }
  check(r.all.guarded_uniform_only_draws===r.early.guarded_uniform_only_draws+(r.late?.guarded_uniform_only_draws??0));
  check(r.all.models.uniform.straight_hits===e.all.uniform_reference_hits&&
        r.all.models.expanding.straight_hits===e.all.straight_hits&&
        research(p)&&p.version===version&&p.protocol_sha256===protocol&&/^[a-f0-9]{64}$/.test(p.distribution_sha256)&&
        p.mode==="straight"&&p.tickets_per_model===1&&p.actual_purchase===false&&
        p.production_promotion_authorized===false&&p.target_round===last+1&&
        p.data_cutoff_round===last&&p.training_rounds===last&&
        Object.keys(names).every(name=>typeof p.numbers?.[name]==="string"&&/^[0-9]{4}$/.test(p.numbers[name]))&&
        p.numbers.expanding===e.next.numbers[0]);
  for(const policy of ["adaptive","guarded"]) {
    const w=p.weights?.[policy];
    check(w&&Object.keys(w).length===bases.length&&bases.every(k=>probability(w[k]))&&
          near(bases.reduce((sum,k)=>sum+w[k],0),1));
  }
  for(const k of experts) {
    const state=p.states?.[k];
    check((last<=500?state==="warming_up":["active","deteriorated","insufficient_consistency"].includes(state))&&
          (state==="active"||p.weights.guarded[k]===0));
  }
  if(!experts.some(k=>p.states[k]==="active")){
    check(p.weights.guarded.uniform===1&&p.numbers.guarded===p.numbers.uniform);
  }
}

export function renderAdaptive(data,held=false) {
  const el=id=>document.getElementById(id);
  const text=(id,value)=>{el(id).textContent=value;};
  const sep=n=>n.toLocaleString("ja-JP");
  const r=data.adaptive_straight, live=data.auto_learning?.adaptive_research;
  text("adaptive-live",data.auto_learning?.integrity_blocker?"照合保留":live?
    sep(live.evaluated_draws)+"回中、動的合成 "+live.models.adaptive.straight_hits+
    "回・2区間判定 "+live.models.guarded.straight_hits+"回・一様 "+live.models.uniform.straight_hits+"回的中":"未集計");
  el("adaptive-panel").hidden=!r;
  const choice=el("adaptive-period"),body=el("adaptive-rows");
  choice.onchange=null;
  body.replaceChildren();
  if(!r)return;
  const p=r.next;
  const b=r.stability;
  text("adaptive-stability",b.full_blocks?
    "全期間を500回ずつ区切ると、動的合成の両スコアが一様基準を上回ったのは"+b.full_blocks+
    "区間中"+b.both_scores_positive.adaptive+"区間です。"+
    (b.remaining_draws?"末尾の"+b.remaining_draws+"回は区間比較からのみ除いています。":""):
    "500回ごとの比較には履歴が不足しています。");
  text("adaptive-next",held?"対象回を確認中":"第"+sep(p.target_round)+"回向けの未発行候補");
  text("adaptive-number",held?"表示保留":"動的合成 "+p.numbers.adaptive+" ／ 2区間判定 "+p.numbers.guarded);
  text("adaptive-weights",bases.map(k=>names[k]+" "+(p.weights.adaptive[k]*100).toFixed(1)+"%").join("　"));
  const active=experts.filter(k=>p.states[k]==="active");
  text("adaptive-guard",active.length?"2区間を通過した方式は"+active.map(k=>names[k]).join("、")+"です。":
    "2区間の条件を満たす方式がないため、判定後の候補は一様基準と同じです。");
  el("adaptive-late").disabled=!r.late;
  if(!r.late&&choice.value==="late")choice.value="all";
  const update=()=>{
    const c=r[choice.value]||r.all;
    body.replaceChildren();
    text("adaptive-range","第"+sep(c.first_round)+"〜"+sep(c.last_round)+"回　各方式 "+sep(c.evaluated_draws)+"口");
    for(const [key,label] of Object.entries(names)) {
      const m=c.models[key],row=document.createElement("tr"),head=document.createElement("th");
      head.scope="row";head.textContent=label;row.append(head);
      const format=x=>x===0?"0":(x>0?"+":"")+x.toExponential(2);
      for(const value of [m.straight_hits+"回",format(m.mean_log_edge),format(m.mean_brier_edge)]) {
        const cell=document.createElement("td");cell.textContent=value;row.append(cell);
      }
      body.append(row);
    }
    const m=c.models.adaptive;
    text("adaptive-tail","独立で一様な抽せんを仮定すると、この期間に動的合成と同じ"+m.straight_hits+
      "回以上的中する確率は"+(m.hit_tail_exploratory*100).toFixed(2)+"%です。6方式と3期間の18比較を補正したp値は"+
      m.bonferroni_hit_tail_exploratory.toPrecision(3)+"です。");
    text("adaptive-fallback","2区間判定で一様基準のみを使った回数は"+sep(c.guarded_uniform_only_draws)+"回です。");
  };
  choice.onchange=update;
  update();
}
