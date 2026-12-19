import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {validateRanks} from "../docs/ranking.mjs";

const read=name=>JSON.parse(readFileSync(new URL("../research/"+name+"_7139.json",import.meta.url)));
const ranks=read("straight_ranks"),base=read("adaptive_straight");
const snapshot=()=>({straight_ranks:structuredClone(ranks),adaptive_straight:structuredClone(base)});

test("rank audit keeps legacy snapshots and the partial last interval",()=>{
  validateRanks({});
  validateRanks(snapshot());
  assert.equal(ranks.blocks.length,15);
  assert.equal(ranks.blocks.at(-1).evaluated_draws,138);
  assert.equal(ranks.all.choice_hits.uniform,1);
  assert.equal(ranks.all.choice_hits.expanding,1);
  assert.equal(ranks.late.models.selector.hits[1],0);
});

test("invalid ranks, cross-period conflicts, modified choices and retrospective claims are rejected",()=>{
  for(const change of [
    r=>r.actual_purchase=true,r=>r.officially_verified=true,r=>r.independent_holdout=true,
    r=>r.protocol_sha256="b".repeat(64),r=>r.archive_git_blob_sha1="f".repeat(40),
    r=>r.all.models.selector.hits[1]++,r=>r.late.models.adaptive.mean_rank=10001,
    r=>r.late.models.selector.hits[5]=0,r=>r.blocks[3].models.adaptive.hits[100]++,
    r=>r.blocks[10].first_round--,r=>r.early.models.uniform.mean_rank+=1,
    r=>r.all.choices.lag--,r=>r.late.choice_hits.uniform++,r=>r.all.models.gap.bonferroni_p[50]=1.1,
    r=>r.next.window_sizes[0]--,r=>r.next.production_promotion_authorized=true,
    r=>r.next.data_cutoff_round++,r=>r.next.number="0000",
    r=>r.next.recent_then_older_rank_sums[0].adjacent=2500000,
    r=>{r.next.selected_model="uniform";r.next.number=base.next.numbers.uniform;r.next.reason="no_eligible_model";},
  ]) {
    const s=snapshot();change(s.straight_ranks);
    assert.throws(()=>validateRanks(s),/順位比較/);
  }
});

test("rank scores cannot exceed witnessed forecasts or reuse the historical report",()=>{
  const s=snapshot();
  const p=structuredClone(ranks.all);
  s.auto_learning={adaptive_research:structuredClone(base.all),rank_research:p};
  assert.throws(()=>validateRanks(s),/順位比較/);
  Object.assign(p,{protocol_sha256:ranks.protocol_sha256,scope:"witnessed_verified_ranks_only",
    production_promotion_authorized:false,prediction_skill_confirmed:false,actual_purchase:false,tickets_per_model:1});
  validateRanks(s);
  s.auto_learning.adaptive_research.evaluated_draws--;
  assert.throws(()=>validateRanks(s),/順位比較/);
});
