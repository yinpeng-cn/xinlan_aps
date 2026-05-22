import { store } from "@/store";
import ProductizationAdminAPI, { type ProductModuleItem } from "@/api/admin/productization";

export const useProductModuleStore = defineStore("productModule", {
  state: () => ({
    modules: [] as ProductModuleItem[],
    loaded: false,
  }),
  getters: {
    enabledCodes: (state) =>
      state.modules
        .filter((item) => item.module_status === "enabled" || item.status === "0")
        .map((item) => item.module_code),
  },
  actions: {
    async loadModules() {
      const response = await ProductizationAdminAPI.listProductModules({ page_no: 1, page_size: 100 });
      this.modules = response.data.data.items;
      this.loaded = true;
    },
    hasModule(moduleCode: string) {
      return this.enabledCodes.includes(moduleCode);
    },
  },
});

export function useProductModuleStoreHook() {
  return useProductModuleStore(store);
}
