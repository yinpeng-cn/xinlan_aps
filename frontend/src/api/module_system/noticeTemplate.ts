import request from "@/utils/request";

const API_PATH = "/system/notice_template";

const NoticeTemplateAPI = {
  list(query: NoticeTemplatePageQuery) {
    return request<ApiResponse<PageResult<NoticeTemplateTable[]>>>({
      url: `${API_PATH}/list`,
      method: "get",
      params: query,
    });
  },

  detail(id: number) {
    return request<ApiResponse<NoticeTemplateTable>>({
      url: `${API_PATH}/detail/${id}`,
      method: "get",
    });
  },

  create(body: NoticeTemplateForm) {
    return request<ApiResponse>({
      url: `${API_PATH}/create`,
      method: "post",
      data: body,
    });
  },

  update(id: number, body: NoticeTemplateForm) {
    return request<ApiResponse>({
      url: `${API_PATH}/update/${id}`,
      method: "put",
      data: body,
    });
  },

  delete(body: number[]) {
    return request<ApiResponse>({
      url: `${API_PATH}/delete`,
      method: "delete",
      data: body,
    });
  },

  batchSetAvailable(body: BatchType) {
    return request<ApiResponse>({
      url: `${API_PATH}/available/setting`,
      method: "patch",
      data: body,
    });
  },

  sendTest(id: number, body: SendTestEmailForm) {
    return request<ApiResponse>({
      url: `${API_PATH}/send_test/${id}`,
      method: "post",
      data: body,
    });
  },

  sendTestSms(id: number, body: SendTestSmsForm) {
    return request<ApiResponse>({
      url: `${API_PATH}/send_test_sms/${id}`,
      method: "post",
      data: body,
    });
  },
};

export default NoticeTemplateAPI;

export interface NoticeTemplatePageQuery extends PageQuery {
  name?: string;
  type?: string;
  status?: string;
  created_time?: string[];
}

export interface NoticeTemplateTable extends BaseType {
  name?: string;
  type?: string;
  title?: string;
  content?: string;
  status?: string;
  description?: string;
  smtp_host?: string;
  smtp_port?: number;
  smtp_sender?: string;
  smtp_passcode?: string;
  smtp_ssl?: boolean;
  sms_access_key_id?: string;
  sms_access_key_secret?: string;
  sms_sign_name?: string;
  sms_template_code?: string;
}

export interface NoticeTemplateForm extends BaseFormType {
  name?: string;
  type?: string;
  title?: string;
  content?: string;
  status?: string;
  description?: string;
  smtp_host?: string;
  smtp_port?: number;
  smtp_sender?: string;
  smtp_passcode?: string;
  smtp_ssl?: boolean;
  sms_access_key_id?: string;
  sms_access_key_secret?: string;
  sms_sign_name?: string;
  sms_template_code?: string;
}

export interface SendTestEmailForm {
  to_emails: string[];
  variables?: Record<string, string | number>;
}

export interface SendTestSmsForm {
  phone_numbers: string[];
  variables?: Record<string, string | number>;
}
