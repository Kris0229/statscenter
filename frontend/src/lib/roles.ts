export const ROLE_LABELS: Record<string, string> = {
  super_admin: "系統管理員",
  admin: "聯盟管理員",
  power: "球隊管理員",
  user: "球員",
};

export function roleLabel(role: string): string {
  return ROLE_LABELS[role] ?? role;
}
