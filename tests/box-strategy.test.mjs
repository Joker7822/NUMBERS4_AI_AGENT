import test from "node:test";
import assert from "node:assert/strict";
import {validateBoxStrategy} from "../docs/box-strategy.mjs";

const flags={version:"numbers4-distinct-box-v1",prediction_skill_confirmed:false,
  production_promotion_authorized:false,actual_purchase:false};
function fixture() {
  const candidate={...flags,model:"uniform_distinct",target_round:3,training_rounds:2,
    numbers:["0314"],reference_numbers:["0314"],groups:210,orders_per_ticket:24,theoretical_hit_rate:0.0024};
  function summary(tickets) {
    const m=(n)=>({hits:0,hit_rate:tickets?0:null,payout_yen:0,net_yen:-200*tickets,
      recovery_percent:tickets?0:null,covered_orders:n*tickets,expected_hits:n*tickets/10000,
      mean_theoretical_hit_rate:tickets?n/10000:null});
    return {tickets,cost_yen:200*tickets,distinct_outcomes:0,descriptive_random_tail:null,
      legacy:m(6),uniform_distinct:m(24),positional_distinct:m(24)};
  }
  return {
    historical_archive:{last_round:2,last_draw_date:"2026-01-05",git_blob_sha1:"a".repeat(40)},
    online_prequential_replay:{tickets_per_draw:1,last_evaluated_round:2,
      retrospective_box_finance:{payout_git_blob_sha1:"b".repeat(40),simulated_purchased_tickets:1,
        historical_winning_tickets:0,simulated_payout_yen:0}},
    auto_learning:{eligible_prospective_draws:0,box_research:{...flags,evaluated_draws:0,
      warmup_draws:0,reference_hits:0,positional_hits:0}},
    box_strategy:{...flags,scope:"secondary_history_research_only",officially_verified:false,
      purchase_decision:"SKIP",last_round:2,last_draw_date:"2026-01-05",archive_git_blob_sha1:"a".repeat(40),
      payout_git_blob_sha1:"b".repeat(40),excluded_rounds:0,next:candidate,all:summary(1),after_5000:summary(0)}
  };
}
test("a distinct one-ticket BOX comparison preserves zeros and accepts old snapshots",()=>{
  assert.doesNotThrow(()=>validateBoxStrategy(fixture()));
  assert.doesNotThrow(()=>validateBoxStrategy({}));
});
test("BOX display rejects forged scope, denominators, payout and stale/prohibited picks",()=>{
  for(const mutate of [b=>b.next.numbers=["0042"],b=>b.next.reference_numbers=[314],
    b=>b.next.target_round++,b=>b.next.actual_purchase=true,b=>b.next.groups=715,
    b=>b.officially_verified=true,b=>b.purchase_decision="BUY",b=>b.production_promotion_authorized=true,
    b=>b.archive_git_blob_sha1="c".repeat(40),b=>b.payout_git_blob_sha1="c".repeat(40),
    b=>b.excluded_rounds++,b=>b.all.legacy.net_yen++,b=>b.all.uniform_distinct.covered_orders=12,
    b=>b.all.positional_distinct.hit_rate=0.1,b=>b.after_5000.tickets++]){
    const s=fixture();
    mutate(s.box_strategy);
    assert.throws(()=>validateBoxStrategy(s),/BOX/);
  }
});
test("a historical BOX hit cannot enter the witnessed counter",()=>{
  const s=fixture();
  s.auto_learning.box_research.evaluated_draws=1;
  assert.throws(()=>validateBoxStrategy(s),/BOX/);
  s.auto_learning.eligible_prospective_draws=1;
  s.auto_learning.box_research.reference_hits=2;
  assert.throws(()=>validateBoxStrategy(s),/BOX/);
});
