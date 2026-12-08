export const ROLE_LABELS: Record<string, string> = {
  super_admin: "系統管理員",
  admin: "管理員",
  power: "進階使用者",
  user: "一般使用者",
};

export function roleLabel(role: string): string {
  return ROLE_LABELS[role] ?? role;
}
