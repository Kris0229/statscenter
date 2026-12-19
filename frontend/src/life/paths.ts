/** 野球人生的前端路由。 */
export const LIFE_HOME_PATH = "/life";
export const LIFE_CHALLENGE_PATH = "/life/challenge";
export const LIFE_COLLECTION_PATH = "/life/collection";
export const LIFE_SEASONS_PATH = "/life/seasons";

export function lifeCardPath(gameId: number): string {
  return `/life/games/${gameId}`;
}

/** 歷季回顧（BL14b）：路由帶角色識別碼。本季角色也可以用，同一套畫面。 */
export function lifeSeasonPath(characterId: number): string {
  return `/life/seasons/${characterId}`;
}

export function lifeSeasonCardPath(characterId: number, gameId: number): string {
  return `/life/seasons/${characterId}/games/${gameId}`;
}

export function lifeSeasonReportPath(characterId: number): string {
  return `/life/seasons/${characterId}/report`;
}
