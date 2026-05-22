import request from "@/utils/request";

export interface PackageItem extends BaseType {
  package_code: string;
  package_name: string;
  module_code: string;
  version: string;
  package_status: string;
  file_name?: string;
  deployed_version?: string;
  rollback_version?: string;
}

export const PackageProductizationAPI = {
  listPackages(params?: Partial<PageQuery>) {
    return request<ApiResponse<PageResult<PackageItem[]>>>({
      url: "/package/registry/list",
      method: "get",
      params,
    });
  },
  listExtensionPoints(params?: Partial<PageQuery>) {
    return request<ApiResponse<PageResult<any[]>>>({
      url: "/package/extension/points",
      method: "get",
      params,
    });
  },
  listExtensionImpls(params?: Partial<PageQuery>) {
    return request<ApiResponse<PageResult<any[]>>>({
      url: "/package/extension/implementations",
      method: "get",
      params,
    });
  },
};

export default PackageProductizationAPI;
