export const ROLE_LABELS: Record<string, string> = {
  super_admin: "系統管理員",
  admin: "聯盟管理員",
  power: "球隊管理員",
  user: "球員",
};

export function roleLabel(role: string): string {
  return ROLE_LABELS[role] ?? role;
}

/** Landing route for an authenticated user: super_admin belongs to no league, so
 * without an active viewed league its home is always /admin/leagues. */
export function homePathFor(role: string | null | undefined, hasViewLeague: boolean): string {
  return role === "super_admin" && !hasViewLeague ? "/admin/leagues" : "/games";
}
