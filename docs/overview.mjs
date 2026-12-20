// Inputs have already passed normalizeStatus. A newer reference number does
// not make the previous verified draw eligible for a different round.
export function drawSummary(data) {
  const verified=data.latest_consistent_draw;
  const reference=data.latest_unverified_draw;
  const useReference=reference&&(!verified||reference.round>verified.round);
  const draw=useReference?reference:verified;
  const conflict=data.source_status==="conflict";
  const label=conflict?"不一致":!draw?"未登録":useReference?"未照合":"照合済み";
  const origin=!draw?"":useReference?"楽天公表・銀行未照合":
    draw.status==="auto_verified_two_publishers"?"銀行・楽天で照合":"手入力2件が一致";
  return {draw,label,origin,prior:useReference?verified:null,
    tone:conflict?"block":(!draw||useReference)?"warn":""};
}

// Avoid advertising a past round as the next one when feeds advance separately.
export function candidateWindow(data) {
  const primary=data.latest_research_forecast?.target_round;
  const box=data.box_strategy?.next.target_round;
  const target=primary??box;
  const observed=Math.max(data.latest_consistent_draw?.round??0,
    data.latest_unverified_draw?.round??0, data.historical_archive?.last_round??0,
    data.recent_week?.research_replay[0]?.round??0);
  const hold=primary&&box&&primary!==box?"券種ごとの対象回が異なるため、再計算を待っています。":
    target&&target<=observed?"対象回の結果があるため、次の研究候補を待っています。":"";
  return {target,hold};
}

// Preserve explicit selection by round across refreshes, never by list index.
export function selectedReplay(rows,round) {
  return rows.find(row=>row.round===round)??rows[0]??null;
}

export function mountWeekPreview() {
  const panel=document.getElementById("week-preview");
  const list=document.getElementById("week-days");
  const detail=document.getElementById("week-detail");
  const selectedNumber=document.getElementById("week-number");
  const resultNumber=document.getElementById("week-result");
  const verdict=document.getElementById("week-verdict");
  let selected=null;
  let rows=[];

  function show(row) {
    for(const button of list.children) {
      button.setAttribute("aria-pressed",String(button.value===String(row.round)));
    }
    document.getElementById("week-round").textContent="第"+row.round.toLocaleString("ja-JP")+"回";
    selectedNumber.textContent=row.number;
    resultNumber.textContent=row.reference_result;
    verdict.textContent=row.straight_match?"参考一致":"不一致";
    verdict.classList.toggle("matched",row.straight_match);
  }
  list.addEventListener("click",event=>{
    const button=event.target.closest("button");
    if(!button)return;
    const row=rows.find(r=>String(r.round)===button.value);
    if(row){
      selected=row.round;
      show(row);
    }
  });

  return week=>{
    rows=week?.research_replay??[];
    const current=selectedReplay(rows,selected);
    if(selected!==current?.round)selected=null;
    panel.hidden=!current;
    detail.hidden=!current;
    if(!current){
      list.replaceChildren();
      return;
    }
    // Keep the same controls in place on a normal two-minute refresh.
    const buttons=new Map([...list.children].map(b=>[b.value,b]));
    for(const [i,row] of rows.entries()){
      const key=String(row.round);
      let button=buttons.get(key);
      if(!button){
        button=document.createElement("button");
        button.type="button";
        button.value=key;
        button.setAttribute("aria-controls","week-detail");
        button.append(document.createElement("time"),document.createElement("strong"));
      }
      const time=button.firstElementChild;
      time.dateTime=row.draw_date;
      time.textContent=row.draw_date.slice(5).replace("-","/");
      button.lastElementChild.textContent=row.reference_result;
      button.setAttribute("aria-label",row.draw_date+" 第"+row.round+"回 参考番号 "+row.reference_result+" の照合を見る");
      if(list.children[i]!==button)list.insertBefore(button,list.children[i]??null);
      buttons.delete(key);
    }
    for(const old of buttons.values())old.remove();
    show(current);
  };
}
