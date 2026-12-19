import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {validateAdaptive} from "../docs/adaptive.mjs";

const report=JSON.parse(readFileSync(new URL("../research/adaptive_straight_7139.json",import.meta.url)));
function snapshot(){
  const r=structuredClone(report);
  const {last_round,last_draw_date,archive_git_blob_sha1:hash}=r;
  return {
    adaptive_straight:r,historical_archive:{last_round,last_draw_date,git_blob_sha1:hash},
    online_prequential_replay:{archive_git_blob_sha1:hash},
    expanding_straight:{last_round,next:{numbers:[r.next.numbers.expanding]},
      all:{straight_hits:r.all.models.expanding.straight_hits,uniform_reference_hits:r.all.models.uniform.straight_hits}}
  };
}

test("adaptive research supports legacy snapshots and the dated historical sample",()=>{
  validateAdaptive({});
  validateAdaptive(snapshot());
  assert.equal(report.all.evaluated_draws,7138);
  assert.equal(report.late.evaluated_draws,2139);
  assert.equal(report.late.models.adaptive.straight_hits,1);
  assert.equal(report.late.models.adaptive.bonferroni_hit_tail_exploratory,1);
  assert.equal(report.stability.both_scores_positive.adaptive,9);
});

test("stale history, forged probabilities, hindsight and promotion claims are rejected",()=>{
  for(const change of [
    r=>r.production_promotion_authorized=true, r=>r.independent_holdout=true,
    r=>r.archive_git_blob_sha1="a".repeat(40), r=>r.next.data_cutoff_round++,
    r=>r.next.numbers.guarded="0000", r=>r.next.numbers.lag="12",
    r=>r.next.weights.guarded.lag=.5, r=>r.next.weights.adaptive.expanding=-1,
    r=>r.next.protocol_sha256="b".repeat(64), r=>r.next.prediction_skill_confirmed=true,
    r=>r.early.models.guarded.straight_hits++,r=>r.late.models.adaptive.mean_log_edge=NaN,
    r=>r.late.models.adaptive.hit_tail_exploratory=.1,
    r=>r.late.models.adaptive.bonferroni_hit_tail_exploratory=.01,
    r=>r.early.last_round++,r=>r.all.guarded_uniform_only_draws++,
    r=>r.stability.both_scores_positive.adaptive++,r=>r.stability.adaptive_blocks[0].last_round++,
  ]){
    const s=snapshot();change(s.adaptive_straight);
    assert.throws(()=>validateAdaptive(s),/モデル比較/);
  }
});

test("a historical replay cannot become evidence for a witnessed future draw",()=>{
  const s=snapshot();
  s.auto_learning={eligible_prospective_draws:0,adaptive_research:structuredClone(report.all)};
  assert.throws(()=>validateAdaptive(s),/モデル比較/);
  s.auto_learning.eligible_prospective_draws=report.all.evaluated_draws;
  assert.throws(()=>validateAdaptive(s),/モデル比較/);
  Object.assign(s.auto_learning.adaptive_research,
    {scope:"witnessed_verified_straight_only",protocol_sha256:report.protocol_sha256});
  s.auto_learning.adaptive_research.actual_purchase=true;
  assert.throws(()=>validateAdaptive(s),/モデル比較/);
});
