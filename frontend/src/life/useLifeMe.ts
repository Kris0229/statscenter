import { useQuery } from "@tanstack/react-query";

import { fetchLifeMe } from "@/api/life";
import { useMe } from "@/hooks/useMe";

import { LIFE_ME_QUERY_KEY } from "./lifeCache";

/** GET /life/me。super_admin 不呼叫（伺服器會回 403，也不需要入口）。
 * 404 已在 fetchLifeMe 轉成 { enabled: false }。失敗不重試，入口安靜地不顯示。 */
export function useLifeMe() {
  const meQuery = useMe();
  const role = meQuery.data?.role;
  const allowed = role !== undefined && role !== "super_admin";
  const query = useQuery({
    queryKey: LIFE_ME_QUERY_KEY,
    queryFn: fetchLifeMe,
    enabled: allowed,
    retry: false,
    staleTime: 0,
  });
  return { ...query, allowed };
}
