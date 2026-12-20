// Keep native links, history, and bookmarks to sections inside collapsed groups.
export function mountViews() {
  const sections=[...document.querySelectorAll("[data-view]")];
  const links=[...document.querySelectorAll(".section-nav a")];
  const content=document.getElementById("dashboard-content");
  let mounted=false;

  function select({navigate=false}={}) {
    const id=location.hash.slice(1);
    const target=document.getElementById(id);
    const selected=target?.closest("[data-view]")||sections[0];
    for(const section of sections)section.hidden=section!==selected;
    for(const link of links) {
      if(link.hash==="#"+selected.id)link.setAttribute("aria-current","page");
      else link.removeAttribute("aria-current");
    }
    if(content.hidden)return;
    const deep=target&&selected.contains(target)&&target!==selected;
    if(deep){
      for(let n=target;n!==selected;n=n.parentElement)if(n.tagName==="DETAILS"&&!n.hidden)n.open=true;
    }
    if(navigate){
      const focus=deep&&target.getClientRects().length?target:selected;
      if(!focus.hasAttribute("tabindex")&&!focus.matches("a,button,select,input,textarea"))focus.tabIndex=-1;
      focus.focus({preventScroll:true});
      if(focus===selected)window.scrollTo(0,0);
      else focus.scrollIntoView({block:"start"});
    }
  }
  window.addEventListener("hashchange",()=>select({navigate:true}));
  document.addEventListener("click",event=>{
    if(event.defaultPrevented||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
    const link=event.target.closest('a[href^="#"]');
    if(link&&link.hash===location.hash){
      event.preventDefault();
      select({navigate:true});
    }
  });
  return ()=>{
    // A two-minute refresh must not steal focus, reopen a disclosure or scroll.
    if(!mounted)select({navigate:Boolean(location.hash)});
    mounted=true;
  };
}

// Short labels on narrow screens repeat the real column headings.
export function labelRows() {
  for(const table of document.querySelectorAll(".stack-table")){
    const titles=Array.from(table.tHead.rows[0].cells,c=>c.textContent.trim());
    for(const row of table.tBodies[0].rows){
      Array.from(row.cells).forEach((cell,i)=>{
        if(i>0&&titles[i])cell.dataset.label=titles[i];
      });
    }
  }
}
