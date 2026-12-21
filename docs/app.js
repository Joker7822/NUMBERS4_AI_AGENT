import {drawSummary,candidateWindow,mountWeekPreview} from "./overview.mjs?v=20261222-feed";
import {mountViews,labelRows} from "./views.mjs?v=20261222-feed";
import {normalizeStatus} from "./dashboard.mjs?v=20261222-feed";
import {renderAdaptive} from "./adaptive.mjs?v=20261222-feed";
import {renderRanks} from "./ranking.mjs?v=20261222-feed";
import {normalizeIntegratedResearch} from "./integrated-research.mjs?v=20261126";
import {loadPublicSnapshots,createRefreshGate,shouldAutoRefresh,recoveryPercent} from "./dashboard-refresh.mjs?v=20261126";
import {chartData,drawChart} from "./cashflow-chart.mjs?v=20261126";
const byId=id=>document.getElementById(id);
const set=(id,value)=>{const n=byId(id);if(n)n.textContent=value==null?"—":String(value)};
const create=(tag,cls,text)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text!=null)n.textContent=String(text);return n};
const timeFormatter=new Intl.DateTimeFormat("ja-JP",{timeZone:"Asia/Tokyo",year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hour12:false});
const japaneseTime=t=>timeFormatter.format(new Date(t))+" JST";
const yen=n=>typeof n==="number"?n.toLocaleString("ja-JP")+"円":"未算定";
const showView=mountViews();
const showWeek=mountWeekPreview();
function candidateCard(style,label,number,rule,odds){
  const card=create("div","ticket "+style);
  card.append(create("span","ticket-label",label),create("strong","",number),
    create("small","ticket-rule",rule+"　"+odds));
  return card;
}
function renderBoxComparison(data,grid) {
  const b=data.box_strategy;
  const evidence=data.auto_learning?.box_research;
  const pending=data.auto_learning?.integrity_blocker;
  set("box-prospective",pending?"証拠の不整合により保留":evidence?
    evidence.evaluated_draws+"回中、桁別 "+evidence.positional_hits+"回・一様 "+evidence.reference_hits+"回的中":"未集計");
  const notes=[];
  const health=data.operational_health;
  if(health?.official_ingestion.state==="access_denied") notes.push("公開元が取得を拒否しています。");
  if(health?.official_ingestion.state==="latest_unmatched") notes.push("最新回は2公開元の照合待ちです。");
  if(health?.schedule.reviewed_entries_today_or_later===0) notes.push("今後の承認済み日程は未登録です。");
  if(evidence?.warmup_draws) notes.push("学習準備中の"+evidence.warmup_draws+"回は比較から除外しました。");
  set("box-evidence-note",notes.join("")+" 事前記録の公開時刻を確認し、銀行・楽天の結果が一致した回だけを採点します。");
  const tbody=byId("box-strategy-rows");
  tbody.replaceChildren();
  byId("box-comparison").hidden=!b;
  if(!b){
    set("box-comparison-state","履歴・予測・配当の整合を確認できるまで、専用候補と過去比較を保留します。");
    return;
  }
  grid.append(candidateCard("box-pick","ボックス",b.next.numbers[0],"順不同","0.24%"));
  const all=b.all;
  set("box-comparison-state","第2〜"+b.last_round+"回の二次履歴。従来方式で申込不可の"+b.excluded_rounds+
    "回を全方式から除外し、各"+all.tickets.toLocaleString("ja-JP")+"口（"+yen(all.cost_yen)+"）で再計算。");
  const percent=(v,scale=100,decimals=4)=>v==null?"—":(v*scale).toFixed(decimals)+"%";
  for(const [name,score] of [["従来の再採点",all.legacy],["4種類・一様",all.uniform_distinct],["4種類・桁別",all.positional_distinct]]){
    const row=create("tr"), head=create("th","",name);
    head.scope="row";
    row.append(head);
    for(const txt of [percent(score.mean_theoretical_hit_rate),score.hits+"回",percent(score.hit_rate),
                      percent(score.recovery_percent,1,2),yen(score.net_yen)]) row.append(create("td","",txt));
    tbody.append(row);
  }
  const late=b.after_5000;
  set("box-comparison-late",late.tickets?
    "第5,001回以降の"+late.tickets.toLocaleString("ja-JP")+"口では、一様選択が"+late.uniform_distinct.hits+
    "回、桁別モデルが"+late.positional_distinct.hits+"回的中。将来の優位性は未確認です。":"後半の比較対象はまだありません。");
}
function renderAdditionalResearch(data,grid){
  const e=data.expanding_straight,s=data.box_strategy?.set_strategy;
  const sep=n=>n.toLocaleString("ja-JP");
  byId("expanding-panel").hidden=!e;
  if(e){
    set("expanding-pick",candidateWindow(data,e.next).hold?"表示保留":"第"+e.next.target_round+"回　"+e.next.numbers[0]+"（未発行）");
    const hits=c=>c?sep(c.evaluated_draws)+"回中、全期間学習 "+c.straight_hits+"回・一様 "+c.uniform_reference_hits+"回":"対象なし";
    set("expanding-all",hits(e.all));
    set("expanding-late",hits(e.late));
    const score=e.late||e.all;
    set("expanding-scores",(e.late?"第5,001回以降":"全評価期間")+"の平均対数スコア差 "+
      score.mean_log_score_edge_vs_uniform.toFixed(7)+" ／ Brier改善 "+
      score.mean_brier_improvement_vs_uniform.toExponential(3));
  }
  byId("set-comparison").hidden=!s;
  byId("set-selection-note").hidden=!s||s.next.model==="uniform_distinct";
  if(s){
    grid.append(candidateCard("set-pick","セット",s.next.numbers[0],"完全一致＋順不同","0.24%"));
    set("set-comparison-state","ボックスと同じ"+sep(s.all.tickets)+"口で集計。セットの回別配当は未取得のため、収支は算出していません。");
    const tiers=r=>"完全一致 "+r.straight_hits+"回・順不同のみ "+r.box_only_hits+"回（計"+r.total_hits+"回）";
    set("set-positional",tiers(s.all.positional_distinct));
    set("set-uniform",tiers(s.all.uniform_distinct));
    const late=s.after_5000;
    set("set-late",late.tickets?"第5,001回以降の"+sep(late.tickets)+"口での完全一致は、桁別 "+
      late.positional_distinct.straight_hits+"回・一様 "+late.uniform_distinct.straight_hits+"回です。":"");
  }
  const a=data.auto_learning?.additional_research;
  const block=data.auto_learning?.integrity_blocker?"証拠の不整合により保留":!a?"未集計":"";
  set("expanding-prospective",block||a.evaluated_draws+"回中、全期間学習 "+a.expanding_hits+"回・一様 "+a.uniform_straight_hits+"回的中");
  set("set-prospective",block||a.set_evaluated_draws+"回中、完全一致 "+a.set_straight_hits+
    "回・順不同のみ "+a.set_box_only_hits+"回（一様 "+a.reference_set_straight_hits+"回・"+a.reference_set_box_only_hits+"回）");
}
function renderChecks(data,labels){
  const health=data.operational_health, a=health?.issuance, c=a?.preflight;
  const panel=byId("issuance-checks");
  panel.hidden=!health;
  if(!health)return;
  const feed=health.official_ingestion, schedule=health.schedule;
  const round=x=>x?"第"+x.toLocaleString("ja-JP")+"回":"なし";
  const denied=feed.denied_publishers.map(x=>x==="mizuhobank"?"みずほ銀行":"楽天").join("・");
  const source=feed.state==="access_denied"&&denied?denied+"が取得を拒否":labels[feed.state];
  const pending=[];
  if(["no_reviewed_target","review_not_yet_effective","invalid_schedule"].includes(schedule.state))pending.push("日程");
  if(feed.state!=="matched")pending.push("公式取得");
  if(["missing","unavailable"].includes(c?.previous))pending.push("直前回");
  if(c?.outcome==="invalid_evidence"||health.training.state==="integrity_blocked")pending.push("記録");
  const summary=a?.publication_verified?"公開確認済み":c?.outcome==="observed"?"対象回以降の結果あり":
    pending.length?"要確認　"+pending.join("・"):c?"確認時点の内訳":"詳細未取得";
  set("checks-summary",summary);
  byId("checks-summary").classList.toggle("attention",!a?.publication_verified&&pending.length>0);
  set("checks-schedule",schedule.target_round?round(schedule.target_round)+"　"+labels[schedule.state]:labels[schedule.state]);
  set("checks-feed",source);
  const previous={no_target:"対象回未確定",missing:"未照合",unavailable:"日時の確認が必要",verified:"照合済み"};
  set("checks-previous",c?(c.required_round?round(c.required_round)+"　":"")+previous[c.previous]:"未確認");
  set("checks-verified",c?round(c.latest_verified_round):"未確認");
  set("checks-observed",c&&c.outcome!=="invalid_evidence"?round(c.latest_observed_round):"未確認");
  const outcomes={no_target:"対象回未確定",invalid_evidence:"記録に不整合",observed:"結果あり・新規発行停止",not_seen:"記録なし"};
  set("checks-outcome",outcomes[c?.outcome]??"未確認");
  const windows={before:"開始前",weekend:"土日・時間外",open:"時間内",closed:"締切後"};
  set("checks-window",windows[c?.window]??"未確認");
  set("checks-counts",feed.matched_rows==null?"未確認":[feed.bank_rows,feed.rakuten_rows,feed.matched_rows].join("／")+"件");
  set("checks-time","判定日時　"+japaneseTime(data.generated_at_jst));
  set("checks-feed-time","取得確認　"+(feed.checked_at_jst?japaneseTime(feed.checked_at_jst):"未確認"));
}

function render(data){
  set("draw-count",data.consistent_rounds);set("issue-count",data.issued_draws);set("graded-count",data.graded_issued_draws);
  const week=data.recent_week;
  showWeek(week);
  const prospective=byId("recent-week-prospective-rows");
  const retrospective=byId("recent-week-research-rows");
  prospective.replaceChildren();
  retrospective.replaceChildren();
  const addWeekRow=(holder,values)=>{
    const tr=create("tr");
    values.forEach((value,i)=>tr.append(create(i===0?"th":"td","",value)));
    holder.append(tr);
  };
  if(week){
    set("recent-week-window",week.start_date+"〜"+week.end_date+"（日本時間・当日を含む7暦日）");
    set("recent-week-issued-count",week.issued_forecasts.length+"件中 "+week.officially_graded_issued+"件が正式採点済み");
    set("recent-week-shadow-count",week.shadow_forecasts.length+"件中 "+week.officially_matched_shadow+"件が証拠付き照合済み");
    set("recent-week-research-count",week.research_replay.length+"件中 "+week.research_reference_matches+"件が参考一致");
    const published=[
      ...week.issued_forecasts.map(r=>({...r,kind:"issued"})),
      ...week.shadow_forecasts.map(r=>({...r,kind:"shadow"}))
    ].sort((a,b)=>b.round-a.round||a.kind.localeCompare(b.kind));
    for(const r of published){
      if(r.kind==="issued"){
        const graded=r.ticket_results!==null;
        addWeekRow(prospective,[
          "第"+r.round+"回 / "+r.draw_date+" / 事前発行（"+r.mode+"）",
          r.numbers.join(" / ")+" / 発行 "+japaneseTime(r.issued_at_jst),
          graded?r.winning_number:"未照合",
          graded?r.ticket_results.map(x=>x==="miss"?"不一致":x).join(" / "):"2系統一致待ち・正式採点不可"
        ]);
      }else{
        const qualified=r.publication_witnessed&&r.official_result_verified;
        addWeekRow(prospective,[
          "第"+r.round+"回 / "+r.draw_date+" / シャドー（"+(r.publication_witnessed?"GitHub公開証拠あり":"公開証拠未確認")+"）",
          r.number+"（"+r.model+"） / 記録 "+japaneseTime(r.issued_at_jst),
          r.official_result_verified?r.winning_number:"未照合",
          qualified?(r.straight_match?"ストレート一致":"不一致"):"証拠または2系統照合待ち・評価不可"
        ]);
      }
    }
    if(!published.length)addWeekRow(prospective,[
      "事前公開記録なし","—","—","正式採点0件"
    ]);
    for(const r of week.research_replay)
      addWeekRow(retrospective,[
        "第"+r.round+"回 / "+r.draw_date,
        r.number+"（"+r.model+" / 使用可能履歴：第"+r.data_cutoff_round+"回まで）",
        r.reference_result+"（二次公開資料・銀行未照合）",
        r.straight_match?"参考一致（正式的中ではない）":"参考不一致"
      ]);
    if(!week.research_replay.length)addWeekRow(retrospective,[
      "対象期間の研究照合なし","—","—","研究の再計算待ち"
    ]);
    set("recent-week-evidence-note",
      "正式採点 "+week.officially_graded_issued+"件・"+
      "シャドーの証拠付き照合 "+week.officially_matched_shadow+"件と、"+
      "二次資料による研究再現 "+week.research_replay.length+
      "件は別集計です。研究再現の一致を正式な予測精度へ加算しません。");
  }else{
    set("recent-week-window","公開JSONの更新待ち：7日間の監査結果は未掲載です。");
    set("recent-week-issued-count","未取得");
    set("recent-week-shadow-count","未取得");
    set("recent-week-research-count","未取得");
    set("recent-week-evidence-note","データ未反映のため実績は表示できません。");
    addWeekRow(prospective,["データ更新待ち","—","—","—"]);
    addWeekRow(retrospective,["データ更新待ち","—","—","—"]);
  }
  const {draw,label,origin,prior,tone}=drawSummary(data);
  const conflict=tone==="block";
  set("status-pill",label);
  byId("status-pill").className="pill"+(tone?" "+tone:"");
  set("refresh-time","データ生成 "+japaneseTime(data.generated_at_jst));
  const digits=byId("draw-number");
  digits.replaceChildren();
  for(const digit of draw?.winning_number||"————")digits.append(create("span","",digit));
  set("draw-details",draw?
    "第"+draw.round.toLocaleString("ja-JP")+"回　"+draw.draw_date.replaceAll("-","/")+"\n"+origin:
    "登録された結果はありません。");
  byId("previous-verified").hidden=!prior;
  set("previous-verified",prior?"直近の照合済みは第"+prior.round.toLocaleString("ja-JP")+"回":"");
  const issued=data.published_forecast,holder=byId("issued-numbers");holder.replaceChildren();
  const advice=data.operational_health?.issuance;
  const adviceLabels={
    outside_window:"自動発行の時間外です。",no_reviewed_schedule:"承認済みの抽せん日程がありません。",
    review_not_yet_effective:"日程の承認時刻前です。",missing_previous_verified_draw:"直前回の銀行・楽天の照合待ちです。",
    outcome_already_observed:"対象回以降の結果があるため発行を停止しました。",integrity_blocked:"記録に不整合があるため発行を停止しました。",
    ready_to_issue:"事前確認済みです。自動発行設定と台帳登録を確認してください。",existing_manual_advice:"手動で発行した記録があります。",
    awaiting_publication_witness:"台帳に登録済みです。締切前の公開を確認しています。",
    missed_deadline:"未発行のまま自動発行の締切を過ぎました。",
    unconfirmed_at_cutoff:"締切前の公開を確認できず、採点を保留しています。",
    publication_verified:"締切前のGitHub公開と台帳の一致を確認しました。"
  };
  const waiting=advice?.status==="awaiting_publication_witness"||advice?.status==="unconfirmed_at_cutoff";
  byId("issue-empty").hidden=Boolean(issued);
  set("issue-empty",waiting?"公開確認待ち":advice?.status==="integrity_blocked"?"発行保留":"記録なし");
  set("issue-status",advice?advice.draw_date.replaceAll("-","/")+(advice.target_round?"　第"+advice.target_round+"回":"")+
    "\n"+adviceLabels[advice.status]:issued?"":"データ生成時点で表示できる正式予測はありません。");
  byId("issued-meta").hidden=!issued;
  const mode={straight:"ストレート",box:"ボックス",set:"セット"};
  set("issued-meta",issued?"直近は第"+issued.target_round+"回（"+(mode[issued.mode]||issued.mode)+"）"+
    "　"+japaneseTime(issued.issued_at_jst)+"発行":"");
  if(issued)for(const num of issued.numbers){
    const card=create("div","ticket");
    card.append(create("strong","",num));
    holder.append(card);
  }
  const graded=data.latest_graded_issued_forecast,grades=byId("grades");grades.replaceChildren();
  set("grade-meta",graded?`第${graded.round}回 ・ 当せん番号 ${graded.winning_number} ・ ${graded.tickets.length}口中 ${graded.winning_tickets}口一致 ・ ${graded.verification==="bank_primary_rakuten_publication_match"?"銀行と楽天の自動照合":"手動2ソース記録の一致"}`:"2ソース入力一致と抽せん前発行の両方を確認できる成績はまだありません。");
  if(graded)for(const t of graded.tickets){const c=create("div","grade");
    c.append(create("b","",t.number),create("small","","照合結果"),create("strong","",({straight:"ストレート",box:"ボックス",set_straight:"セット（ストレート）",set_box:"セット（ボックス）",miss:"不一致"})[t.result]));grades.append(c);
  }
  const research=data.historical_research||{};
  const proof=data.historical_accuracy_proof;
  const archive=data.historical_archive;
  set("archive-count",archive?.status==="secondary_public_mirrors_agree_not_officially_verified"?
    archive.record_count.toLocaleString("ja-JP")+"回":"未登録");
  set("archive-scope",archive?.status==="secondary_public_mirrors_agree_not_officially_verified"?
    "第"+archive.first_round+"回（"+archive.first_draw_date+"）〜第"+archive.last_round+
    "回（"+archive.last_draw_date+"）・2公開リポジトリで数字一致。みずほ銀行公式との全件照合は未実施。"+
    " 予測の正式採点・精度実証には使用しません。":
    "第1回からの全回履歴はまだ登録されていません。");
  const live=data.online_prequential_replay;
  const oneReady=live?.status==='historical_walk_forward_reconstruction_only'&&live?.tickets_per_draw===1;
  set("online-replay-count",oneReady?
      live.evaluated_draws.toLocaleString('ja-JP')+'回':'未検証');
  const box=live?.retrospective_box_finance;
  const straight=live?.retrospective_finance;
  const financeReady=oneReady&&
    box?.status==='historical_simulation_only_not_actual_purchase';
  const straightReady=oneReady&&
    straight?.status==='historical_simulation_only_not_actual_purchase';
  const displayRecovery=(id,value,ready)=>{
    const pct=recoveryPercent(value,ready);
    set("overview-"+id,pct===null?"未算定":pct.toFixed(2)+"%");
    byId("overview-"+id).classList.toggle("loss",pct!==null&&pct<100);
    set("overview-"+id+"-net",pct===null?"二次履歴・実購入なし":"仮想収支 "+yen(value.simulated_net_yen)+" / 実購入なし");
  };
  displayRecovery("straight",straight,straightReady);
  displayRecovery("box",box,financeReady);
  set("overview-history",archive?"二次履歴：第"+archive.first_round+"〜"+archive.last_round+"回（"+archive.first_draw_date+"〜"+archive.last_draw_date+"）":"履歴未登録");
  set("online-replay-hits",financeReady&&straightReady?
      'ストレート '+straight.historical_winning_draws+'回 / ボックス '+
      box.historical_winning_draws+'回（'+box.historical_winning_tickets+'口）':
      '未検証');
  set("online-replay-edge",oneReady?
      '平均log-score差 '+live.selected_mean_log_score_edge_vs_uniform+
      ' / Brier改善 '+live.selected_mean_brier_improvement_vs_uniform:'未検証');
  const chance=live?.research_statistical_audit;
  set("online-replay-chance",oneReady&&chance?.scope==='descriptive_historical_reconstruction_not_preregistered'?
      '公平・独立な抽せんで同数以上当たる確率 '+(chance.selected_hit_tail_probability_given_uniform_null*100).toFixed(2)+
      '% / 統計モデル採用 '+chance.nonuniform_model_selected_rounds+'回（事前登録なし・予測力未実証）':
      '未集計（将来予測力は未実証）');
  const next=live?.next_research_candidate;
  const nextHold=next&&candidateWindow(data,next).hold;
  set("online-next-candidate",nextHold?"最新回の確認待ち":next&&oneReady?
      '第'+next.target_round+'回研究候補 '+next.numbers.join(' / ')+
      ' （'+next.model+'、第'+next.data_cutoff_round+'回まで使用、未発行・銀行未照合）':
      '正式な事前発行予測ではありません。');
  // Always display the *latest valid* research candidate, not the old replay
  // when a newer, checksum-verified self-evolution generation has succeeded.
  const {target,hold}=candidateWindow(data);
  const current=hold?null:data.latest_research_forecast;
  const forecastSource=current?.source==='validated_research_evolution'?
      '自己進化研究モデル（最新検証世代）':
      current?.source==='validated_single_ticket_replay'?
      '最新履歴からの逐次リプレイ（自己進化再計算待ち）':'未確認';
  set("latest-candidate-meta",current?
      '第'+current.target_round+'回向け / '+current.number+
      ' / 第'+current.data_cutoff_round+'回までの二次履歴で計算 / '+
      current.model+' / '+forecastSource+' / 研究専用・未発行・未購入':
      '現在の履歴と整合する研究予測がありません。予測結果が更新されるまで表示を保留します。');
  set("latest-candidate-source",current?
      forecastSource+(current.research_generation!==null?
      '・第'+current.research_generation+'世代':''):"予測を確認できません");
  set("latest-candidate-computed",current?
      japaneseTime(current.computed_at_jst):"—");
  set("latest-candidate-last-change",current?
      japaneseTime(current.last_changed_at_jst):"—");
  set("latest-candidate-change",current?
      (current.changed_since_previous_snapshot?
      '予測候補に変更あり（対象回・数字・モデル・情報源のいずれか）':
      '前回公開分から予測候補に変更なし'):"予測の生成待ち");
  const forecastGrid=byId("latest-candidate-numbers");forecastGrid.replaceChildren();
  const source=data.box_strategy?.next;
  set("research-round",target&&!hold?"第"+target.toLocaleString("ja-JP")+"回":"");
  const shared=current&&data.box_strategy===undefined;
  byId("candidate-source").hidden=Boolean(hold)||(!current&&!source);
  const sharedNote=shared?(new Set(current.number).size===1?
    "4桁が同じため、ボックスの対象外です。":"ストレートとボックスで同じ番号を使う研究です。"):"";
  byId("research-note").hidden=Boolean(hold);
  set("research-note",sharedNote+"二次履歴に基づく試算です。当せん率の向上は未確認です。");
  const methodology=[];
  if(current){
    forecastGrid.append(candidateCard("straight-pick","ストレート",current.number,"完全一致","0.01%"));
    methodology.push("ストレートは"+(current.model==="uniform"?"一様選択":current.model)+"です。");
  }
  if(source)methodology.push("ボックスは"+(source.model==="uniform_distinct"?"準備期間中の一様選択":"直近"+source.training_rounds+"回の桁別集計")+"で、順不同の24通りが対象です。");
  if(data.box_strategy?.set_strategy)methodology.push("セットは完全一致1通り（0.01%）と、それ以外の順不同23通り（0.23%）です。");
  set("ticket-methods",methodology.join(""));
  renderBoxComparison(data,forecastGrid);
  renderAdditionalResearch(data,forecastGrid);
  renderAdaptive(data,Boolean(candidateWindow(data,data.adaptive_straight?.next).hold));
  renderRanks(data);
  if(hold||!forecastGrid.children.length){
    forecastGrid.replaceChildren(create("p","subtle",hold||"最新履歴での再計算を待っています。"));
  }
  byId("box-detail").hidden=data.box_strategy===undefined;
  byId("comparisons").hidden=!byId("comparisons").querySelector("details:not([hidden])");
  byId("rank-link").hidden=!data.straight_ranks;
  const liveEvidence=data.auto_learning;
  byId("witnessed-research").hidden=!(liveEvidence?.box_research||liveEvidence?.additional_research||
    liveEvidence?.adaptive_research||liveEvidence?.rank_research);
  const f=box;
  set("simulation-scope",financeReady?
    "第"+f.first_evaluated_round+"〜"+f.last_evaluated_round+"回 / "+
    f.evaluated_rounds.toLocaleString("ja-JP")+
    "回。過去の1番号をボックス1口申込と仮定（購入不可の4桁同一は除外・代替候補なし）。1口200円、実購入なし。":
    "ボックス配当と過去予測の照合が未完了のため、仮想収支を表示できません。");
  set("simulation-box-tickets",financeReady?
    f.simulated_purchased_tickets.toLocaleString("ja-JP")+"口":"未算定");
  set("simulation-ineligible",financeReady?
    f.excluded_ineligible_tickets.toLocaleString("ja-JP")+"口":"未算定");
  set("simulation-box-wins",financeReady?
    f.historical_winning_draws+"回 / "+f.historical_winning_tickets+"口":"未算定");
  set("simulation-spend",financeReady?yen(f.simulated_ticket_cost_yen):"未算定");
  set("simulation-income",financeReady?yen(f.simulated_payout_yen):"未算定");
  set("simulation-net",financeReady?(f.simulated_net_yen>0?"+":"")+yen(f.simulated_net_yen):"未算定");
  set("simulation-roi",financeReady&&f.simulated_roi_percent!=null?
    f.simulated_roi_percent.toLocaleString("ja-JP")+"%":"未算定");
  set("simulation-baseline",financeReady?yen(f.baseline_simulated_net_yen):"未算定");
  set("actual-profit","購入記録なし・実収支は確認できません");
  const hitList=byId("historical-wins");hitList.replaceChildren();
  set("historical-wins-meta",financeReady?
    "第2回からの後付けボックス再現：一致"+f.historical_winning_draws+
    "回 / "+f.historical_winning_tickets+"口。各回最大1口だけを計上。実購入・当せん実績ではありません。":
    "ボックス配当と予測履歴を照合中です。");
  if(financeReady){
    if(!f.winning_rounds.length)hitList.append(create("p","subtle","ボックス一致した予測はありません。"));
    for(const entry of f.winning_rounds.slice().reverse()){
      const row=create("div","historical-hit");
      row.append(
        create("span","hit-round","第"+entry.round+"回 ・ "+entry.draw_date+" ・ 当せん番号 "+entry.winning_number),
        create("b","hit-number",entry.matched_tickets.map(t=>t.predicted_number).join(" / ")),
        create("span","hit-payout",entry.winning_ticket_count+"口 × "+yen(entry.box_payout_yen_per_ticket)+
          " = "+yen(entry.hypothetical_box_payout_yen))
      );
      hitList.append(row);
    }
  }
  set("simulation-straight-scope",straightReady?
    "第"+straight.first_evaluated_round+"〜"+straight.last_evaluated_round+"回 / "+
    straight.evaluated_rounds.toLocaleString("ja-JP")+
    "回。毎回ストレート1口を買ったと仮定した別シナリオ。ボックスの支出は含めません。":
    "ストレート配当と過去予測の照合が未完了です。");
  set("simulation-straight-wins",straightReady?
    straight.historical_winning_draws+"回 / "+straight.historical_winning_draws+"口":"未算定");
  set("simulation-straight-spend",straightReady?yen(straight.simulated_ticket_cost_yen):"未算定");
  set("simulation-straight-income",straightReady?yen(straight.simulated_payout_yen):"未算定");
  set("simulation-straight-net",straightReady?
    (straight.simulated_net_yen>0?"+":"")+yen(straight.simulated_net_yen):"未算定");
  set("simulation-straight-roi",straightReady?
    straight.simulated_roi_percent.toLocaleString("ja-JP")+"%":"未算定");
  set("simulation-straight-baseline",straightReady?
    yen(straight.baseline_simulated_net_yen):"未算定");
  set("actual-straight-profit","購入記録なし・実収支は確認できません");
  const straightList=byId("historical-straight-wins");straightList.replaceChildren();
  set("historical-straight-wins-meta",straightReady?
    "第2回からの後付けストレート再現：一致"+straight.historical_winning_draws+
    "回。順序までの完全一致のみ。実購入・当せん実績ではありません。":
    "ストレート配当と予測履歴を照合中です。");
  if(straightReady){
    if(!straight.winning_rounds.length)straightList.append(create("p","subtle","ストレート一致した予測はありません。"));
    for(const entry of straight.winning_rounds.slice().reverse()){
      const row=create("div","historical-hit");
      row.append(
        create("span","hit-round","第"+entry.round+"回 ・ "+entry.draw_date),
        create("b","hit-number",entry.matched_prediction),
        create("span","hit-payout",yen(entry.straight_payout_yen))
      );
      straightList.append(row);
    }
  }
  set("backtest-count",proof.evaluated_draws+"回");
  set("backtest-hits",proof.status==="historical_exploratory_only"?proof.top5_model_hits+"回":"未検証");
  set("backtest-scope",proof.status==="historical_exploratory_only"?
    "楽天公開履歴（銀行未照合）での過去研究。log-score差: "+String(proof.mean_log_likelihood_edge_vs_uniform)+
    "。将来予測力は未実証。":"真の結果履歴が不足しているため、予測精度の実証はできません。");
  const ev=data.research_evolution;
  const evStates={
    not_yet_run:'未実行（研究モデルの自動探索待ち）',
    recursive_research_exploration_not_prospective_evidence:'研究自己進化サイクル完了・過去再計算',
    stale_history_reanalysis:'過去再計算が古いため再学習待ち'
  };
  set("evolution-status",ev?evStates[ev.status]:"研究履歴の生成待ち");
  set("evolution-generation",ev?ev.generation+"世代":"—");
  set("evolution-draws",ev&&ev.status==='recursive_research_exploration_not_prospective_evidence'?
      ev.evaluated_draws.toLocaleString('ja-JP')+"回（第2回から）":"未再計算／履歴更新待ち");
  set("evolution-models",ev?ev.candidate_models+"候補":"—");
  set("evolution-sources",ev?
      "今回 "+ev.research_sources_found+"件 / 新規 "+(ev.new_unique_sources??"—")+
      "件 / 累計 "+(ev.lifetime_unique_sources??"—")+"件（"+
      (ev.web_search_enabled?"公開Web検索あり":"Crossref文献検索／Brave検索キー未設定")+"）":"—");
  set("evolution-next",hold?"表示保留":ev?.next_number?
      "研究1口 "+ev.next_number+" / "+ev.next_model+"（未発行・未購入）":"未更新");
  set("evolution-time",ev?.generated_at_jst?
      japaneseTime(ev.generated_at_jst):"未実行");
  const validated=ev?.status==='recursive_research_exploration_not_prospective_evidence'?
      ev.latest_verification:null;
  const fmtCount=n=>n.toLocaleString('ja-JP');
  const fmtScore=n=>(n>0?'+':'')+n.toFixed(9);
  const displayModel=name=>({
    uniform:'一様基準1口',
    adaptive:'逐次選択（過去の評価による）'
  })[name]||name;
  set("replay-audit-generation",validated?
      "第"+validated.generation+"世代 / "+japaneseTime(validated.generated_at_jst):"未検証");
  set("replay-audit-scope",validated?
      "第"+validated.first_round+"〜"+validated.last_round+"回 / "+
      fmtCount(validated.evaluated_draws)+"回・各1口":"研究履歴の再計算待ち");
  set("replay-audit-hits",validated?
      fmtCount(validated.selected_straight_hits)+"回 / "+fmtCount(validated.evaluated_draws)+"回":"—");
  set("replay-audit-uniform",validated?
      fmtCount(validated.uniform_reference_straight_hits)+"回 / "+fmtCount(validated.evaluated_draws)+"回":"—");
  set("replay-audit-difference",validated?
      (validated.selected_straight_hits-validated.uniform_reference_straight_hits>0?'+':'')+
      (validated.selected_straight_hits-validated.uniform_reference_straight_hits)+"回":"—");
  set("replay-audit-logscore",validated?
      fmtScore(validated.selected_mean_log_score_edge_vs_uniform)+"（正値が一様より良い）":"—");
  set("replay-audit-expected",validated?
      validated.full_expected_uniform_hits.toLocaleString('ja-JP')+"回":"—");
  set("replay-audit-state",validated?
      "全"+fmtCount(validated.evaluated_draws)+"行を元の二次履歴と回号・日付・番号で再照合済み。"+
      "銀行公式との全件照合や抽せん前の予測発行は確認されていません。"+
      "予測優位性は未実証です。":
      (ev?.status==='stale_history_reanalysis'?
       "現在の履歴と最新世代の再予測が一致しないため、古い検証値は表示しません。":
       "研究世代の回別検証データがまだ生成されていません。"));
  const modelsTable=byId("replay-audit-models");
  const recentTable=byId("replay-audit-recent");
  modelsTable.replaceChildren();
  recentTable.replaceChildren();
  set("replay-audit-late-meta",validated?
      "第"+validated.late_cohort.first_round+"〜"+
      validated.late_cohort.last_round+"回 / "+
      fmtCount(validated.late_cohort.evaluated_draws)+
      "回。平均log-score差は一様1口との差（正値は改善、負値は悪化）。同じ後期区間を繰り返し参照しており独立ホールドアウトではありません。":
      "最新世代の検証結果がないためモデル比較を保留します。");
  const addTableRow=(target,columns)=>{
    const tr=create("tr");
    columns.forEach((value,i)=>tr.append(create(i===0?"th":"td","",value)));
    target.append(tr);
  };
  if(validated){
    for(const model of validated.late_cohort.model_metrics)
      addTableRow(modelsTable,[
        displayModel(model.model),model.straight_hits+"回",fmtScore(model.mean_log_score_edge_vs_uniform)
      ]);
    for(const round of validated.recent_rounds)
      addTableRow(recentTable,[
        "第"+round.round+"回 / "+round.draw_date,
        round.selected_number+"（"+displayModel(round.selected_model)+"）"+
          " / 学習最終回 "+round.data_cutoff_round,
        round.actual,
        round.selected_hit?"一致":"不一致"
      ]);
  }else{
    addTableRow(modelsTable,["検証待ち","—","—"]);
    addTableRow(recentTable,["検証待ち","—","—","—"]);
  }
  const automated=data.auto_learning;
  const modelLabels={
    uniform:'一様基準（未昇格）',
    positional_60_alpha10:'桁別Dirichlet（直近60回）',
    positional_250_alpha5:'桁別Dirichlet（直近250回）',
    positional_1000_alpha20:'桁別Dirichlet（直近1,000回）'
  };
  const learningStatuses={
    no_shadow_forecasts:'待機：抽せん前の比較予測なし',
    evidence_integrity_blocked:'停止：証拠の不整合',
    insufficient_true_prospective_draws:'将来検証を蓄積中',
    eligible_under_preregistered_uniform_null:'昇格条件の統計判定に適合',
    no_confirmed_advantage:'優位性が確認できません'
  };
  set("auto-learning-status",automated?learningStatuses[automated.status]:"未登録");
  set("auto-learning-champion",automated?modelLabels[automated.active_champion]:"未登録");
  set("auto-learning-bank-count",automated?automated.officially_verified_training_rounds+"回":"未確認");
  set("auto-learning-witnesses",automated?automated.pre_draw_github_witnesses+"件":"未確認");
  set("auto-learning-prospective",automated?
      automated.eligible_prospective_draws+" / "+automated.required_prospective_draws+"回":"未確認");
  set("auto-learning-promotion",automated?
      (data.automatic_model_promotion?"検証条件付きの自動昇格が有効":
       "未昇格・一様基準維持"+(automated.integrity_blocker?"（証拠不足で停止）":"")):"未登録");
  const ops=data.online_operations;
  const states={
    online_monitoring_active_secondary_research_only:"公式ルール監視正常・二次履歴研究運用中",
    manual_review_required:"公式ルール要確認（変更の疑い）",
    source_unavailable:"公開元取得不能・確認保留",
    secondary_publication_lag:"二次公開元の更新差を確認・共通履歴で研究継続",
    stale:"定期監査の更新が遅延",
    not_verified:"初回監査待ち"
  };
  set("ops-state",ops?states[ops.state]:"監査データ未登録");
  set("ops-rules",ops?ops.rule_sources_consistent+"/"+ops.rule_sources_required+"件一致（必須文言）":"未検査");
  set("ops-last-rules",ops?.rule_checked_at_jst?japaneseTime(ops.rule_checked_at_jst):"確認できません");
  const statusMap={
    not_checked:"未検査",
    validated_no_new_draws:"二次公開元一致・新規なし",
    appended_secondary_history_not_officially_verified:"二次公開元一致・履歴追記",
    network_unavailable_old_archive_preserved:"取得失敗・旧履歴維持",
    secondary_mirror_lag_old_archive_preserved:"1回分の更新差・未照合データを保留"
  };
  set("ops-source-status",ops?statusMap[ops.secondary_feed_status]:"確認できません");
  set("ops-last-feed",ops?.secondary_checked_at_jst?japaneseTime(ops.secondary_checked_at_jst):"確認できません");
  const health=data.operational_health;
  const labels={not_checked:"診断未登録",invalid_evidence:"診断不一致・保留",stale:"取得診断更新遅延",
    publisher_disagreement:"公開元不一致",access_denied:"公開元アクセス拒否",no_matches:"照合0件",latest_unmatched:"最新回の照合待ち",matched:"一致あり（予測力とは別）",
    no_reviewed_target:"当日の承認済み日程なし",review_not_yet_effective:"承認時刻前",freeze_window_closed:"固定期限経過",reviewed_target:"当日の日程承認済み",invalid_schedule:"日程不正・保留",
    integrity_blocked:"証拠不整合",no_verified_draws:"公式学習データなし",verified_history_available:"公式履歴あり",no_forecasts:"事前予測なし",witnesses_pending:"公開証跡不足",witnesses_recorded:"公開証跡あり",insufficient_draws:"将来検証不足",minimum_count_met_not_proof:"最低件数到達・予測力未証明"};
  renderChecks(data,labels);
  const h=health?.official_ingestion;
  set("health-ingestion",labels[h?.state]??"未確認");
  set("overview-ingestion",labels[h?.state]??"取得診断未確認");
  set("overview-official",automated?automated.officially_verified_training_rounds+"回":"未確認");
  set("overview-prospective",automated?automated.eligible_prospective_draws+" / "+automated.required_prospective_draws:"未確認");
  const progress=byId("overview-progress");
  progress.max=automated?.required_prospective_draws||1;
  progress.value=automated?.eligible_prospective_draws||0;
  progress.hidden=!automated;
  const alerts=[];
  if(data.stale)alerts.push(data.ageMinutes<0?"生成時刻が未来の日付です。端末の時計とデータをご確認ください。":
    "データ生成から"+Math.floor(data.ageMinutes/60)+"時間"+Math.floor(data.ageMinutes%60)+"分経過。表示は生成時点の内容です。");
  if(conflict)alerts.push("公開元の情報が一致していません。正式な採点は保留です。");
  if(automated?.integrity_blocker||advice?.status==="integrity_blocked")alerts.push("記録の不整合を検出しました。運用状況を確認してください。");
  byId("overview-alert").hidden=!alerts.length;
  set("overview-alert",alerts.join(" "));
  set("health-ingestion-time",h?.checked_at_jst?japaneseTime(h.checked_at_jst):"未確認");
  set("health-counts",h?.bank_rows==null?"未確認":[h.bank_rows,h.rakuten_rows,h.matched_rows].join("／")+"件");
  set("health-schedule",labels[health?.schedule.state]??"未確認");
  set("health-training",health?labels[health.training.state]+"（"+health.training.verified_draws+"件）":"未確認");
  set("health-publication",health?labels[health.publication.state]+"（"+health.publication.witnesses+"/"+health.publication.forecasts+"件）":"未確認");
  set("health-prospective",health?labels[health.prospective.state]+"（"+health.prospective.eligible+"/"+health.prospective.required+"件）":"未確認");
  set("health-freshness",data.stale?"公開更新遅延または時刻不正":"150分以内の生成時刻");
  const warnings=byId("warning-list");warnings.replaceChildren();
  for(const warning of data.warnings)warnings.append(create("p","",warning));
  if(!data.warnings.length)warnings.append(create("p","ok","重大な入力不一致はありません。ただし予測精度は実証されていません。"));
}
function renderIntegrated(status,result){
  const values=byId("integrated-values");
  values.hidden=true;
  byId("cashflow-chart-values").hidden=true;
  set("cashflow-chart-state","グラフの証拠を検証中");
  set("integrated-prospective",status.auto_learning?
    "銀行照合 "+status.auto_learning.officially_verified_training_rounds+"件／将来検証 "+
    status.auto_learning.eligible_prospective_draws+"/"+status.auto_learning.required_prospective_draws+"件":"未確認");
  set("integrated-state","統合監査データを確認中");
  try{
    if(result.status!=="fulfilled")throw result.reason;
    const r=normalizeIntegratedResearch(result.value,status);
    const pct=x=>x.toFixed(2)+"%";
    const edge=x=>x.mean_log_edge===null?"未評価":x.mean_log_edge.toFixed(6);
    set("integrated-state","第"+r.last_round+"回（"+r.last_draw_date+"）までの二次履歴・来歴一致");
    set("integrated-reference",pct(r.straight_reference.expected_gross_recovery_percent)+"／"+pct(r.box_reference.expected_gross_recovery_percent));
    set("integrated-loss",pct(100*r.straight_reference.simulated_loss_fraction)+"／"+pct(100*r.box_reference.simulated_loss_fraction));
    set("integrated-drawdown",yen(r.straight_risk.maximum_settled_drawdown_yen)+"／"+yen(r.box_risk.maximum_settled_drawdown_yen));
    set("integrated-streak",r.straight_risk.longest_consecutive_losing_purchased_tickets+"回／"+r.box_risk.longest_consecutive_losing_purchased_tickets+"回");
    set("integrated-payout",["expanding_mean","rolling_30","rolling_100"].map(n=>yen(r.payout_mae_yen[n])).join("／")+"（"+r.payout_late_count+"件）");
    set("integrated-box",["dirichlet_100","dirichlet_1000","dirichlet_10000"].map(n=>n+": "+edge(r.box_models[n])).join("／"));
    set("integrated-ensemble",["equal_experts","uniform50","uniform90"].map(n=>n+": "+edge(r.ensemble_models[n])).join("／"));
    values.hidden=false;
    try{
      const data=chartData(r,status);
      drawChart(byId("cashflow-balance-chart"),data,"balance","累積仮想収支：ストレートとBOX、別々のシナリオ");
      drawChart(byId("cashflow-drawdown-chart"),data,"drawdown","最大累積収支からの下落額（円）");
      set("cashflow-chart-state","第2〜"+data.last+"回・全回の仮想収支を再構成し、配当・最大下落額と一致");
      byId("cashflow-chart-values").hidden=false;
    }catch(e){set("cashflow-chart-state","グラフ用データ未生成、または検証不一致のため表示保留");}
  }catch(e){
    set("cashflow-chart-state","統合監査の来歴不一致・取得待ち");
    set("integrated-state","未生成・履歴更新待ち、または来歴不一致のため表示保留");
  }
}
let lastAttempt=0;
const gate=createRefreshGate(async()=>{
  lastAttempt=Date.now();
  const button=byId("refresh"),error=byId("error"),content=byId("dashboard-content");
  button.disabled=true;error.hidden=true;content.setAttribute("aria-busy","true");
  try{
    const result=await loadPublicSnapshots();
    const data=normalizeStatus(result.status);
    render(data);
    renderIntegrated(data,result.integrated);
    labelRows();
    content.hidden=false;
    showView();
  }catch(e){
    // All evidence-bearing values are hidden, not left behind an error banner.
    content.hidden=true;
    byId("integrated-values").hidden=true;
    error.textContent="公開データを取得・検証できません: "+String(e?.message||e);
    error.hidden=false;
    set("status-pill","データ検証不可");byId("status-pill").className="pill block";
    set("refresh-time","最新の検証に失敗・表示保留");
  }finally{
    content.setAttribute("aria-busy","false");button.disabled=false;
  }
});
export async function refresh(){return gate.run()}
byId("refresh").addEventListener("click",refresh);
refresh();
// Keep the existing 120-second cadence; avoid duplicate requests on tab return.
const FORECAST_REFRESH_INTERVAL_MS=120_000;
function autoRefresh(){
  if(shouldAutoRefresh({hidden:document.hidden,busy:gate.busy,lastAttempt,now:Date.now(),interval:FORECAST_REFRESH_INTERVAL_MS}))refresh();
}
setInterval(autoRefresh,FORECAST_REFRESH_INTERVAL_MS);
document.addEventListener("visibilitychange",autoRefresh);
