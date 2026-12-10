export type Lang = "vi" | "en";

const dict = {
  vi: {
    chat: "AI Chat",
    api: "API Dashboard",
    settings: "Cài đặt",
    admin: "Quản trị",
    logout: "Đăng xuất",
    newChat: "Cuộc trò chuyện mới",
    send: "Gửi",
    stop: "Dừng tạo",
    regenerate: "Tạo lại",
    copy: "Sao chép",
    copied: "Đã chép",
    workerStatus: "Trạng thái Worker",
    model: "Model",
    baseUrl: "API Base URL",
    createKey: "Tạo API Key mới",
    uploadImage: "Đính kèm ảnh",
    placeholder: "Nhập nội dung hoặc đính kèm ảnh để Qwen2.5-VL-3B phân tích...",
    noWorkerWarning: "Kaggle GPU Worker đang OFFLINE — hệ thống sẽ từ chối suy luận thật.",
  },
  en: {
    chat: "AI Chat",
    api: "API Dashboard",
    settings: "Settings",
    admin: "Admin",
    logout: "Sign out",
    newChat: "New Chat",
    send: "Send",
    stop: "Stop",
    regenerate: "Regenerate",
    copy: "Copy",
    copied: "Copied",
    workerStatus: "Worker Status",
    model: "Model",
    baseUrl: "API Base URL",
    createKey: "Generate API Key",
    uploadImage: "Attach Image",
    placeholder: "Type a message or attach images for Qwen2.5-VL-3B...",
    noWorkerWarning: "Kaggle GPU Worker is OFFLINE — live inference is unavailable.",
  },
} as const;

export function t(lang: Lang, key: keyof typeof dict.vi): string {
  return dict[lang]?.[key] || dict.vi[key];
}
