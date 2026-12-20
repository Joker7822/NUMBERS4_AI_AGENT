import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {validateRanks} from "../docs/ranking.mjs";
import {extendTracking,validateProspective} from "../docs/consensus.mjs";
import {rollingMeans} from "../docs/rank-tracking.mjs";

const read=part=>JSON.parse(readFileSync(new URL("../research/"+part+"_7139.json",import.meta.url)));
const data={adaptive_straight:read("adaptive_straight"),straight_ranks:read("straight_ranks")};
const r=data.straight_ranks, old=read("straight_tracking");
r.tracking=old.tracking;
r.next.top_choice=old.top_choice;
r.consensus=read("straight_consensus");

test("top-100 reranking is reproducible and an older snapshot stays usable",()=>{
  validateRanks(data);
  const view=extendTracking(r);
  assert.equal(view.periods.all.models.consensus.hits[100],view.periods.all.models.adaptive.hits[100]);
  assert.equal(view.periods.all.models.consensus.paired.selector.changed,6140);
  assert.equal(view.periods.all.models.consensus.paired.selector.lost,2);
  assert.equal(rollingMeans(view.recent_rows,"consensus").at(-1).mean,view.periods.last100.models.consensus.mean_rank);
  assert.ok(view.profiles.consensus.best!=="b7002");
  assert.equal(r.tracking.periods.all.models.consensus,undefined);
  const legacy=structuredClone(data);
  delete legacy.straight_ranks.consensus;
  validateRanks(legacy);
  assert.equal(extendTracking(legacy.straight_ranks),legacy.straight_ranks.tracking);
});

test("modified head, future inputs, changed tails and fictitious first-place gains fail validation",()=>{
  for(const change of [
    c=>c.next.adaptive[50]=c.next.adaptive[1],c=>c.next.adjacent[0]="0000",
    c=>c.next.overlap++,c=>c.next.data_cutoff_round++,c=>c.next.number=c.next.adaptive[50],
    c=>c.next.production_promotion_authorized=true,c=>c.actual_purchase=true,c=>c.officially_verified=true,
    c=>c.recent_ranks[0]=9999,c=>c.periods.last250.hits[100]++,c=>c.periods.all.paired.selector.gained++,
    c=>c.periods.b2.paired.adaptive.changed++,c=>c.periods.b7002.mean_rank+=1,
    c=>c.periods.last100.mean_rank+=1,c=>delete c.periods.trained
  ]){
    const copy=structuredClone(data);
    change(copy.straight_ranks.consensus);
    assert.throws(()=>validateRanks(copy),/再順位付け/);
  }
});

test("prospective reranking must be limited to a witnessed comparison cohort",()=>{
  const live={top_comparison:{period:r.tracking.periods.all},consensus:{
    ...r.consensus.next,scope:"witnessed_verified_ranks_only",period:r.consensus.periods.all}};
  validateProspective(live);
  live.top_comparison.period=null;
  assert.throws(()=>validateProspective(live));
  live.consensus.period=null;
  validateProspective(live);
});
