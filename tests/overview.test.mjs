import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {normalizeStatus} from "../docs/dashboard.mjs";
import {candidateWindow, drawSummary, selectedReplay} from "../docs/overview.mjs";

const official={round:10,winning_number:"0007",status:"auto_verified_two_publishers"};
const reference={round:11,winning_number:"0135",status:"publisher_only_not_officially_verified"};
const both={latest_consistent_draw:official,latest_unverified_draw:reference};

test("newer secondary result has its own label and never inherits verification",()=>{
  const s=drawSummary(both);
  assert.equal(s.draw.winning_number,"0135");
  assert.equal(s.label,"未照合");
  assert.equal(s.tone,"warn");
  assert.equal(s.prior.round,10);
  assert.match(s.origin,/楽天公表・銀行未照合/);
  assert.equal(drawSummary({latest_unverified_draw:reference}).label,"未照合");
});

test("verified result wins ties and older references without dropping leading zeroes",()=>{
  for(const round of [9,10]){
    const s=drawSummary({...both,latest_unverified_draw:{...reference,round,winning_number:"0007"}});
    assert.equal(s.draw.winning_number,"0007");
    assert.equal(s.label,"照合済み");
    assert.equal(s.prior,null);
    assert.equal(s.origin,"銀行・楽天で照合");
  }
  assert.equal(drawSummary({latest_consistent_draw:{...official,status:"two_source_entered_consistent"}}).origin,"手入力2件が一致");
});

test("missing results and conflicts remain distinct",()=>{
  assert.equal(drawSummary({}).label,"未登録");
  assert.equal(drawSummary({}).draw,undefined);
  const s=drawSummary({...both,source_status:"conflict"});
  assert.equal(s.label,"不一致");
  assert.equal(s.tone,"block");
});

test("only future candidate rounds can appear under next draw",()=>{
  const data={...both,latest_research_forecast:{target_round:12}};
  assert.deepEqual(candidateWindow(data),{target:12,hold:""});
  for(const patch of [
    {latest_consistent_draw:{round:13}},
    {latest_unverified_draw:{round:12}},
    {recent_week:{research_replay:[{round:12}]}},
    {historical_archive:{last_round:12}},
    {box_strategy:{next:{target_round:13}}}
  ])assert.ok(candidateWindow({...data,...patch}).hold);
  assert.equal(candidateWindow({box_strategy:{next:{target_round:12}}}).target,12);
  assert.equal(candidateWindow({}).target,undefined);
});

test("weekly choice tracks a round across inserts, drops expired rounds and handles an empty week",()=>{
  const first={round:11}, selected={round:10};
  assert.equal(selectedReplay([first,selected],null),first);
  assert.equal(selectedReplay([{round:12},first,selected],10),selected);
  assert.equal(selectedReplay([first],10),first);
  assert.equal(selectedReplay([],10),null);
});

test("legacy input without per-mode comparisons and issuance monitoring is still validated",()=>{
  const s=JSON.parse(readFileSync(new URL("../docs/data/status.json",import.meta.url)));
  for(const key of ["box_strategy","expanding_straight","adaptive_straight","straight_ranks"])delete s[key];
  if(s.auto_learning)for(const key of ["box_research","additional_research","adaptive_research","rank_research"])delete s.auto_learning[key];
  if(s.operational_health)delete s.operational_health.issuance;
  const checked=normalizeStatus(s);
  assert.equal(checked.box_strategy,undefined);
  assert.equal(candidateWindow(checked).target,s.latest_research_forecast?.target_round);
  assert.equal(checked.graded_issued_draws,s.graded_issued_draws);
  s.latest_unverified_draw={...reference,winning_number:"42"};
  assert.throws(()=>normalizeStatus(s),/未照合/);
});

test("the newest agreed reference keeps leading zeroes without inheriting bank verification",()=>{
  const archive={last_round:12,last_draw_date:"2026-12-21",latest_number:"0985",
    status:"secondary_public_mirrors_agree_not_officially_verified"};
  const data={...both,historical_archive:archive};
  const summary=drawSummary(data);
  assert.equal(summary.draw.winning_number,"0985");
  assert.equal(summary.label,"未照合");
  assert.match(summary.origin,/二次資料2件一致・銀行未照合/);
  assert.equal(summary.prior.round,10);
  data.latest_consistent_draw={...official,round:12,winning_number:"0985"};
  assert.equal(drawSummary(data).label,"照合済み");
  data.latest_consistent_draw.winning_number="0000";
  assert.equal(drawSummary(data).label,"不一致");
  assert.ok(candidateWindow({...data,latest_research_forecast:{target_round:13}}).hold);
});

test("one publisher advancing hides all next picks until the common archive catches up",()=>{
  const data={latest_research_forecast:{target_round:12},historical_archive:{last_round:11},
    online_operations:{state:"secondary_publication_lag",pending_secondary_round:12}};
  assert.match(candidateWindow(data).hold,/第12回の結果を照合中/);
  delete data.online_operations.pending_secondary_round;
  assert.ok(candidateWindow(data).hold);
  data.online_operations={state:"source_unavailable",pending_secondary_round:12};
  assert.ok(candidateWindow(data).hold);
  delete data.online_operations;
  data.operational_health={issuance:{preflight:{latest_observed_round:12}}};
  assert.ok(candidateWindow(data).hold);
  data.historical_archive.last_round=12;
  data.latest_research_forecast.target_round=13;
  assert.equal(candidateWindow(data).hold,"");
  assert.ok(candidateWindow(data,{target_round:12}).hold);
});
