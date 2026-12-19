import type { LifeCharacter } from "@/api/life";

export type Step = "intro" | "origin" | "lineage" | "dice" | "confirm" | "report";

/** 伺服器狀態決定重整或換裝置後回到哪一步（設計 §6.2：草稿存在伺服器，不靠瀏覽器記憶）。
 * - 沒有角色：先確認身分。
 * - 草稿、還沒擲骰（出身與流派已選）：擲骰。
 * - 已擲骰、五顆沒配完：配點；配完：確認。
 * - 已確認：新人球探報告。 */
export function stepFor(character: LifeCharacter | null): Step {
  if (!character) return "intro";
  if (character.status === "active") return "report";
  const draft = character.draft;
  if (!draft) return "intro";
  if (!draft.locked) return "dice";
  return draft.can_confirm ? "confirm" : "dice";
}
