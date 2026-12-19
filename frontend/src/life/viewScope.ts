// 收藏室、成長歷程、徽章、賽後卡在「本季」與「歷季回顧」共用同一套元件（BL14b）。
// 這裡決定賽後卡連到哪條路由，以及挑戰相關是否只能看（已封存）。
import { createContext, useContext } from "react";

import { lifeCardPath } from "./paths";

export interface LifeViewScope {
  cardPath: (gameId: number) => string;
  /** 已封存：挑戰只能看，不顯示「再試一次」等選擇入口。 */
  archived: boolean;
}

export const LifeViewScopeContext = createContext<LifeViewScope>({ cardPath: lifeCardPath, archived: false });

export function useLifeViewScope(): LifeViewScope {
  return useContext(LifeViewScopeContext);
}
