/** 野球人生的前端路由。 */
export const LIFE_HOME_PATH = "/life";

export function lifeCardPath(gameId: number): string {
  return `/life/games/${gameId}`;
}
