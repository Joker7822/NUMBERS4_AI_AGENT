// A historical BOX comparison can never supply an issued ticket or champion.
const version = "numbers4-distinct-box-v1";
const natural = x => Number.isSafeInteger(x) && x >= 0;
const probability = x => Number.isFinite(x) && x >= 0 && x <= 1;
const close = (x,y) => y === null ? x === null : Number.isFinite(x) && Math.abs(x-y) < 1e-10;
const one = a => Array.isArray(a) && a.length === 1 && typeof a[0] === "string" &&
  /^[0-9]{4}$/.test(a[0]) && new Set(a[0]).size === 4;
const research = x => x?.version === version && x.actual_purchase === false &&
  x.production_promotion_authorized === false && x.prediction_skill_confirmed === false;
const check = ok => { if (!ok) throw new Error("BOX専用比較のデータまたは検証条件が不正です"); };

function cohort(c,max) {
  check(natural(c?.tickets) && c.tickets <= max && c.cost_yen === c.tickets*200 &&
    natural(c.distinct_outcomes) && c.distinct_outcomes <= c.tickets &&
    (c.distinct_outcomes ? probability(c.descriptive_random_tail) : c.descriptive_random_tail === null));
  for (const name of ["legacy","uniform_distinct","positional_distinct"]) {
    const m = c[name], n = c.tickets;
    check(natural(m?.hits) && m.hits <= n && natural(m.covered_orders) &&
      m.covered_orders >= n*4 && m.covered_orders <= n*24 &&
      (name === "legacy" || (m.covered_orders === n*24 && m.hits <= c.distinct_outcomes)) &&
      close(m.expected_hits,m.covered_orders/10000) &&
      close(m.mean_theoretical_hit_rate,n ? m.covered_orders/(10000*n) : null) &&
      close(m.hit_rate,n ? m.hits/n : null) && natural(m.payout_yen) &&
      m.payout_yen >= m.hits && m.payout_yen <= m.hits*20000000 &&
      m.net_yen === m.payout_yen-c.cost_yen &&
      close(m.recovery_percent,n ? 100*m.payout_yen/c.cost_yen : null));
  }
}

export function validateBoxStrategy(s) {
  const evidence = s.auto_learning?.box_research;
  if (evidence !== undefined) {
    check(research(evidence) && natural(evidence.evaluated_draws) && natural(evidence.warmup_draws) &&
      evidence.evaluated_draws+evidence.warmup_draws <= s.auto_learning.eligible_prospective_draws &&
      [evidence.positional_hits,evidence.reference_hits].every(h => natural(h) && h <= evidence.evaluated_draws));
  }
  const b=s.box_strategy;
  if (b == null) return; // Old snapshots and stale or incomplete replays have no BOX section.
  const archive=s.historical_archive, replay=s.online_prequential_replay;
  const f=replay?.retrospective_box_finance, next=b.next;
  check(research(b) && b.scope === "secondary_history_research_only" && b.officially_verified === false &&
    b.purchase_decision === "SKIP" && natural(b.last_round) && b.last_round >= 2 &&
    b.last_round === archive?.last_round && b.last_draw_date === archive.last_draw_date &&
    /^[a-f0-9]{40}$/.test(b.archive_git_blob_sha1) && b.archive_git_blob_sha1 === archive.git_blob_sha1 &&
    /^[a-f0-9]{40}$/.test(b.payout_git_blob_sha1) && b.payout_git_blob_sha1 === f?.payout_git_blob_sha1 &&
    replay?.tickets_per_draw === 1 && replay.last_evaluated_round === b.last_round &&
    research(next) && next.target_round === b.last_round+1 &&
    one(next.numbers) && one(next.reference_numbers) && next.groups === 210 &&
    next.orders_per_ticket === 24 && next.theoretical_hit_rate === 0.0024 &&
    next.training_rounds === Math.min(250,b.last_round) &&
    (b.last_round >= 30 ? next.model === "positional_250_alpha5" :
      next.model === "uniform_distinct" && next.numbers[0] === next.reference_numbers[0]));
  cohort(b.all,b.last_round-1);
  cohort(b.after_5000,Math.max(0,b.last_round-5000));
  check(natural(b.excluded_rounds) && b.excluded_rounds+b.all.tickets === b.last_round-1 &&
    b.all.tickets === f.simulated_purchased_tickets && b.all.legacy.hits === f.historical_winning_tickets &&
    b.all.legacy.payout_yen === f.simulated_payout_yen && b.after_5000.tickets <= b.all.tickets &&
    b.all.tickets-b.after_5000.tickets <= 4999 && b.after_5000.distinct_outcomes <= b.all.distinct_outcomes);
  for (const key of ["legacy","uniform_distinct","positional_distinct"]) {
    check(b.after_5000[key].hits <= b.all[key].hits && b.after_5000[key].payout_yen <= b.all[key].payout_yen);
  }
  if (b.set_strategy !== undefined) validateSet(b.set_strategy,b);
}

function validateSet(t,b) {
  const ok = cond => { if(!cond) throw new Error("セットの候補または的中内訳が不正です"); };
  const next=t?.next, group=n=>[...n].sort().join("");
  ok(t?.version==="numbers4-distinct-set-v1" && next?.version===t.version &&
    [t,next].every(r=>r.actual_purchase===false && r.production_promotion_authorized===false &&
      r.prediction_skill_confirmed===false) && t.payout_yen===null &&
    ["scope","last_round","last_draw_date","excluded_rounds","officially_verified",
     "archive_git_blob_sha1","purchase_decision"].every(k=>t[k]===b[k]) &&
    ["target_round","training_rounds","model","groups","theoretical_hit_rate",
     "orders_per_ticket"].every(k=>next[k]===b.next[k]) &&
    one(next.numbers) && one(next.reference_numbers) &&
    next.reference_numbers[0]===b.next.reference_numbers[0] &&
    group(next.numbers[0])===group(b.next.numbers[0]) &&
    (next.model!=="uniform_distinct" || next.numbers[0]===next.reference_numbers[0]) &&
    next.theoretical_straight_rate===0.0001 && next.theoretical_box_only_rate===0.0023);
  for(const part of ["all","after_5000"]){
    ok(t[part]?.tickets===b[part].tickets);
    for(const k of ["uniform_distinct","positional_distinct"]){
      const r=t[part][k];
      ok(natural(r?.straight_hits) && natural(r.box_only_hits) &&
        r.straight_hits+r.box_only_hits===r.total_hits && r.total_hits===b[part][k].hits &&
        r.straight_hits<=t.all[k].straight_hits && r.box_only_hits<=t.all[k].box_only_hits);
    }
  }
}

export function validateAdditionalResearch(s) {
  const ok=cond=>{if(!cond) throw new Error("全期間学習または事前比較の集計が不正です");};
  const researchOnly=x=>x?.actual_purchase===false && x.production_promotion_authorized===false &&
    x.prediction_skill_confirmed===false;
  const a=s.auto_learning?.additional_research;
  if(a!==undefined){
    ok(researchOnly(a) && natural(a.evaluated_draws) &&
      a.evaluated_draws<=s.auto_learning.eligible_prospective_draws &&
      [a.expanding_hits,a.uniform_straight_hits].every(n=>natural(n) && n<=a.evaluated_draws) &&
      [a.mean_log_score_edge_vs_uniform,a.mean_brier_improvement_vs_uniform].every(
        x=>a.evaluated_draws ? Number.isFinite(x) : x===null) &&
      natural(a.set_evaluated_draws) && a.set_evaluated_draws<=a.evaluated_draws &&
      a.set_evaluated_draws<=s.auto_learning.box_research?.evaluated_draws);
    for(const [prefix,key] of [["","positional_hits"],["reference_","reference_hits"]]){
      const exact=a[prefix+"set_straight_hits"], other=a[prefix+"set_box_only_hits"];
      ok(natural(exact) && natural(other) && exact+other<=a.set_evaluated_draws &&
         exact+other<=s.auto_learning.box_research[key]);
    }
  }
  const e=s.expanding_straight;
  if(e==null) return;
  const pick=e.next, last=e.last_round;
  ok(researchOnly(e) && researchOnly(pick) && e.version==="numbers4-expanding-straight-v1" &&
    e.scope==="secondary_history_research_only" && e.officially_verified===false &&
    e.purchase_decision==="SKIP" && e.split_round===5000 && natural(last) && last>=2 &&
    last===s.historical_archive?.last_round && last===s.online_prequential_replay?.last_evaluated_round &&
    e.archive_git_blob_sha1===s.historical_archive.git_blob_sha1 &&
    /^[a-f0-9]{40}$/.test(e.archive_git_blob_sha1) &&
    pick.version===e.version && pick.mode==="straight" && pick.model==="positional_expanding_alpha1000" &&
    pick.target_round===last+1 && pick.data_cutoff_round===last && pick.training_rounds===last &&
    pick.alpha===1000 && Array.isArray(pick.numbers) && pick.numbers.length===1 &&
    typeof pick.numbers[0]==="string" && /^[0-9]{4}$/.test(pick.numbers[0]));
  ok(Array.isArray(pick.q) && pick.q.length===4 && pick.q.every((line,i)=>
    Array.isArray(line) && line.length===10 && line.every(x=>probability(x)&&x>0) &&
    close(line.reduce((a,b)=>a+b,0),1) && line.indexOf(Math.max(...line))===Number(pick.numbers[0][i])));
  const cohortOK=(c,n)=>c?.evaluated_draws===n && c.performance_advantage_confirmed===false &&
    [c.straight_hits,c.uniform_reference_hits].every(h=>natural(h)&&h<=n) &&
    Number.isFinite(c.mean_log_score_edge_vs_uniform) && Number.isFinite(c.mean_brier_improvement_vs_uniform);
  ok(cohortOK(e.all,last-1) && (last<=5000 ? e.late===null :
    cohortOK(e.late,last-5000) && e.late.straight_hits<=e.all.straight_hits &&
      e.late.uniform_reference_hits<=e.all.uniform_reference_hits));
}
