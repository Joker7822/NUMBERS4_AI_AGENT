import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {validateRanks} from "../docs/ranking.mjs";
import {rollingMeans,verifyLive} from "../docs/rank-tracking.mjs";

const load=id=>JSON.parse(readFileSync(new URL("../research/"+id+"_7139.json",import.meta.url)));
const original=load("straight_ranks"), adaptive=load("adaptive_straight"), extension=load("straight_tracking");
function input(){
  const r=structuredClone(original);
  r.tracking=structuredClone(extension.tracking);
  r.next.top_choice=structuredClone(extension.top_choice);
  return {straight_ranks:r,adaptive_straight:adaptive};
}

test("historical totals, bins, paired changes and trailing averages have the same denominator",()=>{
  const data=input();
  validateRanks(data);
  const t=data.straight_ranks.tracking, p=t.periods;
  assert.equal(t.complete_blocks,14);
  assert.equal(p.b7002.evaluated_draws,138);
  assert.equal(p.trained.evaluated_draws,6638);
  assert.equal(t.profiles.adaptive.above_expectation,14);
  assert.equal(p.all.changed_ticket,785);
  assert.equal(p.all.gained["100"]-p.all.lost["100"],-2);
  for(const name of Object.keys(p.all.models)){
    const points=rollingMeans(t.recent_rows,name);
    assert.equal(points.length,30);
    assert.equal(points.at(-1).mean,p.last100.models[name].mean_rank);
    assert.equal(points[0].round,7110);
  }
  assert.equal(rollingMeans(t.recent_rows.slice(-99),"lag").length,0);
});

test("inconsistent model choices, false rates, partial blocks, late outcomes and missing projection rejected",()=>{
  for(const mutate of [
    r=>delete r.tracking, r=>delete r.next.top_choice,
    r=>r.next.top_choice.number="1234", r=>r.next.top_choice.actual_purchase=true,
    r=>r.next.top_choice.recent_then_older_points[1].adjacent=1251,
    r=>r.next.top_choice.recent_then_older_points[0].uniform++,
    r=>r.next.recent_then_older_rank_sums[1].gap++,
    r=>r.next.top_choice.reason="top_in_both",
    r=>r.tracking.periods.b502.models.challenger.mean_rank+=1,
    r=>r.tracking.periods.all.models.selector.hit_percent[10]=99,
    r=>r.tracking.periods.last100.models.adjacent.mean_rank+=1,
    r=>r.tracking.periods.all.lost[5]++, r=>r.tracking.periods.trained.changed_ticket--,
    r=>r.tracking.periods.last250.last_round--, r=>r.tracking.complete_blocks=15,
    r=>r.tracking.profiles.expanding.best="b7002", r=>r.tracking.recent_rows[8].round++,
    r=>r.tracking.recent_rows[126].positions.challenger=0,
    r=>r.tracking.scope="official", r=>r.tracking.officially_verified=true,
    r=>r.tracking.prediction_skill_confirmed=true
  ]){
    const s=input();mutate(s.straight_ranks);
    assert.throws(()=>validateRanks(s),/順位推移/);
  }
});

test("challenges may only count explicitly witnessed dates, not the full archive",()=>{
  const {straight_ranks:r}=input();
  const live={...r.all,top_comparison:{...r.next.top_choice,scope:"witnessed_verified_ranks_only",
    period:r.tracking.periods.all}};
  verifyLive(live);
  live.evaluated_draws--;
  assert.throws(()=>verifyLive(live));
  live.top_comparison.period=null;
  verifyLive(live);
  live.top_comparison.scope="secondary_replay_only_not_issued";
  assert.throws(()=>verifyLive(live));
});
