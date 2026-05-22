import { store } from "@/store";
import ProductizationAdminAPI, { type AsyncTaskItem } from "@/api/admin/productization";

export const useTaskCenterStore = defineStore("taskCenter", {
  state: () => ({
    tasks: [] as AsyncTaskItem[],
    total: 0,
  }),
  actions: {
    async loadTasks() {
      const response = await ProductizationAdminAPI.listTasks({ page_no: 1, page_size: 50 });
      this.tasks = response.data.data.items;
      this.total = response.data.data.total;
    },
  },
});

export function useTaskCenterStoreHook() {
  return useTaskCenterStore(store);
}
