/* 共用翻页控件，样式与「纱线库存预警」页的翻页条保持一致。
   页面用法：const pager=window.XinlanPager.create({...}); const pageRows=pager.slice(全部行)。 */
(function(){
  "use strict";

  const MARK="data-xinlan-pager";
  const BOUND_FLAG="data-xinlan-pager-bound";
  const CSS=[
    ".pagination-bar{min-height:50px;padding:10px 14px;border-top:1px solid #ebeef5;display:flex;align-items:center;justify-content:flex-end;gap:10px;flex-wrap:wrap;background:#fff}",
    ".pagination-total{margin-right:auto;color:#606266;font-size:12px}",
    ".pagination-total b{color:#e6a23c;font-weight:650}",
    ".page-btn{min-width:30px;height:30px;padding:0 8px;border:0;background:transparent;border-radius:15px;color:#303133;display:inline-flex;align-items:center;justify-content:center}",
    ".page-btn:hover{background:#f5f7fa;color:#2f7bff}",
    ".page-btn.active{border:1px solid #2f7bff;color:#2f7bff;background:#fff}",
    ".page-btn:disabled{color:#c0c4cc;cursor:not-allowed;background:transparent}",
    ".page-ellipsis{height:30px;display:inline-flex;align-items:center;color:#909399;padding:0 4px}",
    ".page-size-select{height:30px;border:1px solid #dcdfe6;border-radius:4px;padding:0 8px;background:#fff;color:#606266;outline:none}",
    ".page-jump{display:inline-flex;align-items:center;gap:6px;color:#606266;font-size:12px}",
    ".page-jump input{width:54px;height:30px;border:1px solid #dcdfe6;border-radius:2px;padding:0 6px;text-align:center;outline:none}",
    ".page-jump input:focus,.page-size-select:focus{border-color:#2f7bff}"
  ].join("");

  function pageNumbers(current,total){
    const pages=[];
    if(total<=7){for(let i=1;i<=total;i++)pages.push(i);return pages}
    pages.push(1);
    if(current>4)pages.push("...");
    const start=Math.max(2,current-1),end=Math.min(total-1,current+1);
    for(let i=start;i<=end;i++)pages.push(i);
    if(current<total-3)pages.push("...");
    pages.push(total);
    return pages;
  }

  // 元素既可以直接传，也可以传取值函数——页面切换模块时容器可能被重建。
  function resolve(value){
    try{return typeof value==="function"?value():(value||null)}catch(_){return null}
  }

  function ensureStyle(node){
    const root=node.getRootNode?node.getRootNode():document;
    const holder=root===document?document.head:(root&&root.host?root:null);
    if(!holder||holder.querySelector("style["+MARK+"]"))return;
    const style=document.createElement("style");
    style.setAttribute(MARK,"");
    style.textContent=CSS;
    holder.appendChild(style);
  }

  // 锚点后面若有本控件创建过的翻页条（脚本被重复执行时会出现），复用它并删掉多余的那几条，
  // 避免同一块列表下方叠出两三条一模一样的翻页条；只认自己打的标记，不碰页面写死的静态翻页条。
  function claimBar(anchor){
    const owned=[];
    for(let node=anchor.nextSibling;node&&node.nodeType===1&&node.classList.contains("pagination-bar")&&node.getAttribute(MARK)==="1";node=node.nextSibling){
      owned.push(node);
    }
    owned.slice(1).forEach(node=>node.remove());
    if(owned.length)return owned[0];
    const bar=document.createElement("div");
    bar.className="pagination-bar";
    bar.setAttribute(MARK,"1");
    anchor.parentNode.insertBefore(bar,anchor.nextSibling);
    return bar;
  }

  function create(options){
    const opt=options||{};
    const unit=opt.unit||"条";
    const sizeOptions=Array.isArray(opt.pageSizeOptions)&&opt.pageSizeOptions.length?opt.pageSizeOptions:[10,20,50,100];
    let page=1,pageSize=Number(opt.pageSize)||20,total=0,totalPages=1;

    let bar=resolve(opt.bar);
    if(!bar){
      const anchor=resolve(opt.after);
      if(anchor&&anchor.parentNode){
        bar=claimBar(anchor);
      }
    }
    if(!bar)return {slice:rows=>Array.isArray(rows)?rows:[],reset(){page=1}};
    bar.classList.add("pagination-bar");
    ensureStyle(bar);

    function startIndex(){return total?(page-1)*pageSize+1:0}
    function paint(){
      const numbers=pageNumbers(page,totalPages).map(p=>p==="..."?'<span class="page-ellipsis">•••</span>':`<button class="page-btn ${p===page?"active":""}" data-page="${p}" type="button">${p}</button>`).join("");
      bar.innerHTML=`<span class="pagination-total">${typeof opt.totalText==="function"?opt.totalText(total):`共 <b>${total}</b> ${unit}`}</span>`
        +`<button class="page-btn" data-page="${page-1}" ${page<=1?"disabled":""} type="button">‹</button>`
        +numbers
        +`<button class="page-btn" data-page="${page+1}" ${page>=totalPages?"disabled":""} type="button">›</button>`
        +`<select class="page-size-select" data-page-size>${sizeOptions.map(n=>`<option value="${n}" ${n===pageSize?"selected":""}>${n} 条/页</option>`).join("")}</select>`
        +`<label class="page-jump">跳至 <input data-page-jump type="number" min="1" max="${totalPages}" value=""/> 页</label>`;
      const counter=resolve(opt.counter);
      if(!counter)return;
      const start=startIndex(),end=Math.min(page*pageSize,total);
      counter.textContent=typeof opt.counterText==="function"
        ?opt.counterText(total,start,end)
        :(total?`当前 ${start}-${end} ${unit} / 共 ${total} ${unit}`:`当前 0 ${unit}`);
    }
    function refresh(){if(typeof opt.onChange==="function")opt.onChange();else paint()}
    function go(next){
      const target=Math.min(Math.max(1,Number(next)||1),totalPages);
      if(target===page)return;
      page=target;
      refresh();
    }

    // 同一条翻页条只绑一次：脚本重复执行时第二条实例复用同一个 DOM，
    // 再绑一遍会让一次点击翻两页、列表被渲染两次。
    if(!bar.getAttribute(BOUND_FLAG)){
      bar.setAttribute(BOUND_FLAG,"1");
      bar.addEventListener("click",event=>{
        const btn=event.target.closest("[data-page]");
        if(!btn||btn.disabled)return;
        go(btn.dataset.page);
      });
      bar.addEventListener("change",event=>{
        if(!event.target.matches("[data-page-size]"))return;
        pageSize=Number(event.target.value)||20;
        page=1;
        totalPages=Math.max(1,Math.ceil(total/pageSize));
        refresh();
      });
      bar.addEventListener("keydown",event=>{
        if(!event.target.matches("[data-page-jump]")||event.key!=="Enter")return;
        go(event.target.value);
      });
    }

    function slice(rows){
      const list=Array.isArray(rows)?rows:[];
      total=list.length;
      totalPages=Math.max(1,Math.ceil(total/pageSize));
      page=Math.min(Math.max(1,page),totalPages);
      paint();
      return list.slice((page-1)*pageSize,page*pageSize);
    }

    return {slice,reset(){page=1}};
  }

  window.XinlanPager={create,pageNumbers};
})();
