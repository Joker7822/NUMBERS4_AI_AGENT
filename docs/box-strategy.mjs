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
}
