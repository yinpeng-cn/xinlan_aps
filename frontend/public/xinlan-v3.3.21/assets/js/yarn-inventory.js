(function(){
  "use strict";
  const host=window.XinlanModuleRegistry&&window.XinlanModuleRegistry.getHost("yarn-purchase");
  if(!host)return;
  function openInventory(){
    const root=host.shadowRoot;
    const entry=root&&root.querySelector('[data-page-target="inventory"][data-inventory-tab="inventory"]');
    entry&&entry.click();
  }
  host.addEventListener("xinlan:set-mode",event=>{
    if(event.detail&&event.detail.mode==="purchase")return;
    openInventory();
  });
  if(host.dataset.initialMode!=="purchase")openInventory();
})();
