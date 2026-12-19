import {
  DropdownMenuDivider,
  DropdownMenuGroup,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
} from "@astryxdesign/core/DropdownMenu";
import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";

import { switchLeague } from "@/api/client";
import { clearLifeData } from "@/life/lifeCache";
import type { Membership } from "@/api/types";
import { roleLabel } from "@/lib/roles";

interface LeagueSwitcherProps {
  memberships: Membership[];
  activeLeagueId: number | null;
  /** Called after the switch succeeded and the query cache was cleared; the
   * parent remounts the app shell so mounted queries refetch (`clear()`
   * alone doesn't notify existing observers). */
  onSwitched: () => void;
}

/** SPEC §3.7: the 「切換聯盟」 section of the user menu. Renders nothing for a
 * single-league account. Must be placed inside an Astryx DropdownMenu
 * (compound mode). */
export function LeagueSwitcher({ memberships, activeLeagueId, onSwitched }: LeagueSwitcherProps) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();

  if (memberships.length <= 1) return null;

  // The menu closes (its popover is hidden) as soon as an item is selected,
  // so failures are reported with a toast rather than text inside the menu.
  async function handleSelect(leagueId: number) {
    if (leagueId === activeLeagueId) return;
    try {
      await switchLeague(leagueId);
    } catch {
      toast.error("切換聯盟失敗，請重試");
      return;
    }
    // Every cached query belongs to the old league (and /me's role), including
    // the private 野球人生 data and its saved reroll keys.
    queryClient.clear();
    clearLifeData(queryClient);
    onSwitched();
    navigate("/games");
  }

  return (
    <>
      <DropdownMenuGroup title="切換聯盟">
        <DropdownMenuRadioGroup
          label="切換聯盟"
          value={activeLeagueId === null ? undefined : String(activeLeagueId)}
          onChange={(value) => void handleSelect(Number(value))}
        >
          {memberships.map((m) => (
            <DropdownMenuRadioItem
              key={m.league_id}
              value={String(m.league_id)}
              label={m.league_id === activeLeagueId ? `${m.league_name}（目前）` : m.league_name}
              description={roleLabel(m.role)}
            />
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuGroup>
      <DropdownMenuDivider />
    </>
  );
}
