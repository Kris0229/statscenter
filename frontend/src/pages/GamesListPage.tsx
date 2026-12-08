import { Button } from "@astryxdesign/core/Button";
import { Link } from "@astryxdesign/core/Link";
import {
  Table,
  TableBody,
  TableCell,
  TableHeader,
  TableHeaderCell,
  TableRow,
} from "@astryxdesign/core/Table";
import { useQuery } from "@tanstack/react-query";

import { fetchGames } from "@/api/client";
import { EmptyState } from "@/components/EmptyState";
import { FormError } from "@/components/FormStatus";
import { LoadingBlock } from "@/components/Loading";
import { PageHeader } from "@/components/PageHeader";
import { RouterLink } from "@/components/RouterLink";
import { GameStatusBadge } from "@/components/StatusBadge";
import { useMe } from "@/hooks/useMe";

export function GamesListPage() {
  const { data, isLoading, isError } = useQuery({ queryKey: ["games"], queryFn: fetchGames });
  // Only league admins write games; super_admin's league view is read-only.
  const isAdmin = useMe().data?.role === "admin";

  return (
    <div>
      <PageHeader
        title="賽程"
        action={
          isAdmin && (
            <Button as={RouterLink} href="/games/new" variant="primary" label="+ 新增比賽" />
          )
        }
      />
      {isLoading && <LoadingBlock />}
      {isError && <FormError message="無法載入賽程" />}
      {data && data.length === 0 && <EmptyState message="目前沒有比賽。" />}
      {data && data.length > 0 && (
        <Table hasHover>
          <TableHeader>
            <TableRow isHeaderRow>
              <TableHeaderCell>日期</TableHeaderCell>
              <TableHeaderCell>賽事代碼</TableHeaderCell>
              <TableHeaderCell>狀態</TableHeaderCell>
              <TableHeaderCell></TableHeaderCell>
              <TableHeaderCell></TableHeaderCell>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data.map((game) => (
              <TableRow key={game.id}>
                <TableCell>{game.game_date}</TableCell>
                <TableCell>{game.code ?? "—"}</TableCell>
                <TableCell>
                  <GameStatusBadge status={game.status} />
                </TableCell>
                <TableCell>
                  {isAdmin && (
                    <Link as={RouterLink} href={`/games/${game.id}/score-entry`}>
                      計分
                    </Link>
                  )}
                </TableCell>
                <TableCell>
                  <Link as={RouterLink} href={`/games/${game.id}/boxscore`}>
                    比賽紀錄表
                  </Link>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </div>
  );
}
