import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { Text } from "@astryxdesign/core/Text";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Archive, CircleAlert, RefreshCw } from "lucide-react";
import { useId, useRef, useState } from "react";

import { ApiError } from "@/api/client";
import {
  closeSeason,
  type CloseCheckItem,
  type CloseUnfinishedGame,
  type SeasonCloseCheck,
  type SeasonCloseResult,
} from "@/api/lifeAdmin";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { LoadingBlock } from "@/components/Loading";
import { RouterLink } from "@/components/RouterLink";
import {
  LIFE_ADMIN_KEY,
  adminErrorMessage,
  lifeAdminCloseCheckKey,
  useAdminSeasons,
  useSeasonCloseCheck,
} from "@/life/admin/adminQueries";
import { checkFromError, exceptionSig, idsText, newIdempotencyKey, shouldKeepKey } from "@/life/admin/closeSeason";
import { taipeiTime } from "@/life/challengeCodes";
import { lifeHistoryKey } from "@/life/seasonQueries";
import { LIFE_ME_QUERY_KEY } from "@/life/lifeCache";
import { SEASON_ERROR_MESSAGES, closeItemInfo, unfinishedGameStatus } from "@/life/seasonCodes";
import { gameDateText } from "@/life/cardCodes";

import { AdminSection, ErrorNotice } from "./AdminParts";

/** 封季（BL14b；設計 §12.1）：選賽季 → 封季前檢查 → 擋住時說明 → 例外逐項確認 → 必填原因 → 再次確認 → 送出。
 * M1 沒有取消封季。畫面只有識別碼與計數。 */
export function SeasonCloseSection() {
  const selectId = useId();
  const seasons = useAdminSeasons();
  const [picked, setPicked] = useState<number | null>(null);
  const list = seasons.data ?? [];
  const seasonId = picked ?? list.find((s) => s.is_current)?.id ?? list[0]?.id ?? null;

  return (
    <AdminSection id="life-admin-close" title="封季">
      <Text as="p">
        封季後該季的角色會封存，不能再建立角色，也不能再選挑戰；之後比賽仍可修訂，年度球探報告會跟著更新。M1
        沒有取消封季。
      </Text>
      {seasons.isPending ? (
        <LoadingBlock />
      ) : !seasons.data ? (
        <ErrorNotice message={adminErrorMessage(seasons.error)} />
      ) : list.length === 0 ? (
        <Text type="supporting">聯盟還沒有賽季。</Text>
      ) : (
        <>
          <label htmlFor={selectId} className="flex flex-wrap items-center gap-2">
            <span className="font-bold">賽季</span>
            <select
              id={selectId}
              className="life-admin-select"
              value={seasonId ?? ""}
              onChange={(e) => setPicked(Number(e.target.value))}
            >
              {list.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}（{s.year}）{s.is_current ? "・目前賽季" : ""}
                </option>
              ))}
            </select>
          </label>
          {seasonId !== null && <CloseFlow key={seasonId} seasonId={seasonId} />}
        </>
      )}
    </AdminSection>
  );
}

function CloseFlow({ seasonId }: { seasonId: number }) {
  const queryClient = useQueryClient();
  const reasonId = useId();
  const check = useSeasonCloseCheck(seasonId);
  const [accepted, setAccepted] = useState<Set<string>>(new Set());
  const [reason, setReason] = useState("");
  const [dialogOpen, setDialogOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<SeasonCloseResult | null>(null);
  // 同一次封季（同賽季、同原因、同一組例外）用同一個識別碼；網路中斷後再按，伺服器回首次結果，不會封兩次。
  const keyRef = useRef<{ fp: string; key: string } | null>(null);

  const mutation = useMutation({
    mutationFn: (data: SeasonCloseCheck) => {
      const body = {
        reason: reason.trim(),
        accepted_exceptions: data.exceptions.map((e) => ({ code: e.code, count: e.count })),
      };
      const fp = JSON.stringify([seasonId, body]);
      if (!keyRef.current || keyRef.current.fp !== fp) keyRef.current = { fp, key: newIdempotencyKey() };
      return closeSeason(seasonId, body, keyRef.current.key);
    },
    onSuccess: async (res) => {
      keyRef.current = null;
      setDialogOpen(false);
      setError(null);
      setResult(res);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: LIFE_ADMIN_KEY }),
        queryClient.invalidateQueries({ queryKey: LIFE_ME_QUERY_KEY }),
        queryClient.invalidateQueries({ queryKey: lifeHistoryKey }),
      ]);
    },
    onError: async (err) => {
      setDialogOpen(false);
      if (!shouldKeepKey(err)) keyRef.current = null;
      if (err instanceof ApiError && err.status === 401) return;
      const fresh = checkFromError(err);
      if (fresh) {
        // 擋住或檢查結果過期：用伺服器鎖定後的最新結果重畫，勾選清空，請管理員重新確認。
        queryClient.setQueryData(lifeAdminCloseCheckKey(seasonId), fresh);
        setAccepted(new Set());
      } else if (err instanceof ApiError && err.status === 409) {
        setAccepted(new Set());
        await queryClient.invalidateQueries({ queryKey: lifeAdminCloseCheckKey(seasonId) });
      } else if (!(err instanceof ApiError)) {
        await queryClient.invalidateQueries({ queryKey: lifeAdminCloseCheckKey(seasonId) });
      }
      const code = err instanceof ApiError ? err.code : undefined;
      setError(
        !(err instanceof ApiError)
          ? "連線中斷，無法確定封季是否完成，已重新讀取這一季的狀態。若仍顯示未封季，可以再按一次封季：會沿用同一個識別碼，不會重複封季。"
          : (code && SEASON_ERROR_MESSAGES[code]) || adminErrorMessage(err),
      );
    },
  });

  if (check.isPending) return <LoadingBlock />;
  const data = check.data;
  if (!data) {
    return (
      <div className="grid gap-2">
        <ErrorNotice message={adminErrorMessage(check.error)} />
        <div>
          <Button type="button" variant="secondary" label="重新檢查" onClick={() => void check.refetch()} />
        </div>
      </div>
    );
  }

  const counts = data.character_counts;
  const countsList = (
    <dl className="life-admin-facts" aria-label="這一季的角色數">
      <div>
        <dt>已確認的角色</dt>
        <dd>{counts.active} 個</dd>
      </div>
      <div>
        <dt>草稿角色</dt>
        <dd>{counts.draft} 個</dd>
      </div>
      <div>
        <dt>已封存的角色</dt>
        <dd>{counts.archived} 個</dd>
      </div>
    </dl>
  );

  if (data.already_closed) {
    return (
      <div className="grid gap-3" data-testid="season-closed">
        <Banner
          status="success"
          icon={<Archive aria-hidden className="size-4" />}
          title={`${data.season_name} 已封季`}
          description={`封季時間：${taipeiTime(data.closed_at)}`}
        />
        {data.closed_reason && (
          <dl className="life-admin-facts">
            <div>
              <dt>封季原因</dt>
              <dd data-testid="closed-reason">{data.closed_reason}</dd>
            </div>
          </dl>
        )}
        <ErrorNotice message={error} />
        {result && result.season_id === seasonId && (
          <>
            <CloseResult result={result} />
            <Text as="p" type="supporting" data-testid="close-worker-note">
              {REPORT_WORKER_NOTE}
            </Text>
          </>
        )}
        {countsList}
      </div>
    );
  }

  const blocked = data.blockers.length > 0;
  const allAccepted = data.exceptions.every((e) => accepted.has(exceptionSig(e)));
  const reasonText = reason.trim();
  const why = blocked
    ? "還有擋住封季的項目，處理完才可以封季。"
    : !allAccepted
      ? "請逐項勾選確認下列例外。"
      : !reasonText
        ? "請填寫封季原因。"
        : null;

  function toggle(item: CloseCheckItem, on: boolean) {
    setAccepted((prev) => {
      const next = new Set(prev);
      if (on) next.add(exceptionSig(item));
      else next.delete(exceptionSig(item));
      return next;
    });
  }

  return (
    <div className="grid gap-4" data-testid="close-flow">
      <div className="flex flex-wrap items-center gap-2">
        <Text type="supporting">檢查結果是剛剛向伺服器讀取的；處理完擋住的項目後請重新檢查。</Text>
        <Button
          type="button"
          variant="secondary"
          size="sm"
          label="重新檢查"
          icon={<RefreshCw aria-hidden className="size-4" />}
          isLoading={check.isFetching}
          onClick={() => {
            setError(null);
            void check.refetch();
          }}
        />
      </div>
      {countsList}

      <div className="grid gap-2">
        <h3 className="font-bold">擋住封季的項目</h3>
        {blocked ? (
          <>
            <Banner
              status="warning"
              icon={<CircleAlert aria-hidden className="size-4" />}
              title={`有 ${data.blockers.length} 項擋住封季，處理完才可以封季。`}
              description="重開的比賽請重新定稿或作廢；結算工作與角色進度由結算程序處理，可在下方「結算工作」查看。處理後按「重新檢查」。"
            />
            <ul className="life-admin-warnings" aria-label="擋住封季的項目">
              {data.blockers.map((b) => {
                const info = closeItemInfo(b.code, "blocker");
                return (
                  <li key={b.code}>
                    <CircleAlert aria-hidden className="size-4 shrink-0" />
                    <span>
                      {info.label}：{b.count} 項
                      {b.ids.length > 0 && <span className="life-admin-ids">（{idsText(b, info.idKind)}）</span>}
                    </span>
                  </li>
                );
              })}
            </ul>
          </>
        ) : (
          <Text type="supporting">沒有擋住封季的項目。</Text>
        )}
      </div>

      <fieldset className="grid gap-2">
        <legend className="font-bold">需要逐項確認的例外</legend>
        {data.exceptions.length === 0 ? (
          <Text type="supporting">沒有需要確認的例外。</Text>
        ) : (
          <>
            <Text type="supporting">這些項目不會擋住封季，但要逐項勾選，表示你知道並接受，會記進封季紀錄。</Text>
            {data.exceptions.map((e) => {
              const info = closeItemInfo(e.code, "exception");
              return (
                <div key={e.code} className="grid gap-1">
                  <label className="life-toggle life-admin-exception">
                    <input
                      type="checkbox"
                      checked={accepted.has(exceptionSig(e))}
                      onChange={(ev) => toggle(e, ev.target.checked)}
                    />
                    <span>
                      {info.label}：{e.count} 項
                      {e.ids.length > 0 && !(e.code === "unfinished_games" && data.unfinished_games.length > 0) && (
                        <span className="life-admin-ids">（{idsText(e, info.idKind)}）</span>
                      )}
                    </span>
                  </label>
                  {e.code === "unfinished_games" && data.unfinished_games.length > 0 && (
                    <UnfinishedGames games={data.unfinished_games} total={e.count} />
                  )}
                </div>
              );
            })}
          </>
        )}
      </fieldset>

      <div className="grid gap-1">
        <label htmlFor={reasonId} className="font-bold">
          封季原因（必填，會記在稽核紀錄）
        </label>
        <textarea
          id={reasonId}
          className="life-admin-textarea"
          value={reason}
          maxLength={500}
          rows={3}
          onChange={(e) => setReason(e.target.value)}
        />
      </div>

      <div role="status" aria-live="polite">
        <ErrorNotice message={error} />
      </div>

      <div className="grid gap-1">
        <div>
          <Button
            type="button"
            variant="destructive"
            label="封季"
            icon={<Archive aria-hidden className="size-4" />}
            isDisabled={why !== null || mutation.isPending}
            onClick={() => {
              if (why !== null) return;
              setError(null);
              setDialogOpen(true);
            }}
          />
        </div>
        {why && (
          <Text type="supporting" data-testid="close-why">
            {why}
          </Text>
        )}
      </div>

      <ConfirmDialog
        open={dialogOpen}
        onOpenChange={setDialogOpen}
        title={`確定封季：${data.season_name}？`}
        confirmLabel="確定封季"
        destructive
        busy={mutation.isPending}
        onConfirm={() => mutation.mutate(data)}
      >
        <ul className="life-admin-impact">
          <li>封季後不能取消。</li>
          <li>
            這一季 {counts.active} 個已確認的角色會封存
            {counts.draft > 0 ? `，${counts.draft} 個草稿角色也會一併封存` : ""}。
          </li>
          <li>這一季不能再建立角色，挑戰也不能再選。</li>
          <li>封季後比賽仍可修訂，修訂後年度報告會產生新版本。</li>
          <li>{REPORT_WORKER_NOTE}</li>
          {data.exceptions.length > 0 && <li>已確認的例外：{data.exceptions.map((e) => `${closeItemInfo(e.code, "exception").label}（${e.count} 項）`).join("；")}</li>}
        </ul>
      </ConfirmDialog>
    </div>
  );
}

const REPORT_WORKER_NOTE = "年度報告由背景結算程序產生，通常在下次排程執行後出現。";

/** 未完成比賽的公開賽程：日期、對戰（客隊 對 主隊）、狀態。伺服器最多回 50 筆。
 * 連到既有的計分頁（比賽列表給 admin 的同一個入口）處理比分或狀態；計分頁需要桌面版畫面。 */
function UnfinishedGames({ games, total }: { games: CloseUnfinishedGame[]; total: number }) {
  return (
    <ul className="life-admin-games" aria-label="未完成的比賽">
      {games.map((g) => (
        <li key={g.game_id}>
          <span className="stat-figure">{gameDateText(g.game_date)}</span> {g.away_team_name}（客）對 {g.home_team_name}
          （主）・{unfinishedGameStatus(g.status, g.data_version)}
          <span className="life-admin-ids">（比賽 #{g.game_id}）</span>{" "}
          <RouterLink href={`/games/${g.game_id}/score-entry`} className="life-admin-game-link">
            前往計分頁
          </RouterLink>
        </li>
      ))}
      {total > games.length && <li className="life-admin-ids">另有 {total - games.length} 場未列出。</li>}
    </ul>
  );
}

function CloseResult({ result }: { result: SeasonCloseResult }) {
  return (
    <dl className="life-admin-facts" aria-label="封季結果" data-testid="close-result">
      <div>
        <dt>封季時間</dt>
        <dd>{taipeiTime(result.closed_at)}</dd>
      </div>
      <div>
        <dt>封存的已確認角色</dt>
        <dd>{result.character_count} 個</dd>
      </div>
      <div>
        <dt>一併封存的草稿</dt>
        <dd>{result.archived_draft_count} 個</dd>
      </div>
      <div>
        <dt>確認的例外</dt>
        <dd>
          {result.accepted_exceptions.length === 0
            ? "無"
            : result.accepted_exceptions
                .map((e) => `${closeItemInfo(e.code, "exception").label}（${e.count} 項）`)
                .join("；")}
        </dd>
      </div>
    </dl>
  );
}
