import { store } from "@/store";
import PackageProductizationAPI, { type PackageItem } from "@/api/package/productization";

export const usePackageRegistryStore = defineStore("packageRegistry", {
  state: () => ({
    packages: [] as PackageItem[],
    extensionPoints: [] as any[],
    implementations: [] as any[],
  }),
  actions: {
    async loadRegistry() {
      const [packages, points, impls] = await Promise.all([
        PackageProductizationAPI.listPackages({ page_no: 1, page_size: 100 }),
        PackageProductizationAPI.listExtensionPoints({ page_no: 1, page_size: 100 }),
        PackageProductizationAPI.listExtensionImpls({ page_no: 1, page_size: 100 }),
      ]);
      this.packages = packages.data.data.items;
      this.extensionPoints = points.data.data.items;
      this.implementations = impls.data.data.items;
    },
  },
});

export function usePackageRegistryStoreHook() {
  return usePackageRegistryStore(store);
}
