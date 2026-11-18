(function(){
  "use strict";
  const host=window.XinlanModuleRegistry&&window.XinlanModuleRegistry.getHost("yarn-purchase");
  if(!host)return;
  function openPurchase(){
    const root=host.shadowRoot;
    const entry=root&&root.querySelector('.menu-item[data-page-target="purchase"]');
    entry&&entry.click();
  }
  host.addEventListener("xinlan:set-mode",event=>{
    if(!event.detail||event.detail.mode!=="purchase")return;
    openPurchase();
  });
  host.addEventListener("xinlan:purchase-refresh",openPurchase);
  if(host.dataset.initialMode==="purchase")openPurchase();
})();
