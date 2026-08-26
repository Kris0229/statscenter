import { useQueryClient, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Download, Printer } from "lucide-react";

import {
  ApiError,
  createReport,
  downloadBoxscoreExport,
  fetchBoxscore,
  fetchLineup,
  fetchPitchingLines,
  fetchReportImage,
  fetchReportsForGame,
  patchGame,
  reopenGame,
  resolveMediaUrl,
  voidGame,
} from "@/api/client";
import type { Boxscore, BoxscoreBattingNotes, BoxscoreTeamSide } from "@/api/types";
import { MediaWall } from "@/components/MediaWall";
import { useMe } from "@/hooks/useMe";
import { GameStatusBadge, ReportStatusBadge } from "@/components/StatusBadge";
import { FormError } from "@/components/FormStatus";
import { LoadingBlock } from "@/components/Loading";
import { EmptyState } from "@/components/EmptyState";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import "./BoxscorePage.css";

export function BoxscorePage() {
  const params = useParams<{ gameId: string }>();
  const gameId = Number(params.gameId);

  const { data, isLoading, isError } = useQuery({
    queryKey: ["boxscore", gameId],
    queryFn: () => fetchBoxscore(gameId),
    enabled: Number.isFinite(gameId),
  });

  if (isLoading) return <LoadingBlock />;
  if (isError || !data) return <FormError message="無法載入比賽紀錄表" />;

  return <BoxscoreView boxscore={data} />;
}

function BoxscoreView({ boxscore }: { boxscore: Boxscore }) {
  return (
    <div>
      <div className="no-print mb-4 flex flex-wrap gap-2">
        <Button type="button" variant="outline" onClick={() => window.print()}>
          <Printer />
          列印
        </Button>
        <Button type="button" variant="outline" onClick={() => downloadBoxscoreExport(boxscore.game.id)}>
          <Download />
          匯出 Excel
        </Button>
      </div>

      <h1 className="text-2xl font-bold tracking-tight text-foreground">
        {boxscore.away.team.name} @ {boxscore.home.team.name}
      </h1>
      <p className="mt-1 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
        <span>
          {boxscore.game.date}
          {boxscore.game.venue && <> · {boxscore.game.venue}</>}
          {boxscore.game.code && <> · {boxscore.game.code}</>}
        </span>
        <GameStatusBadge status={boxscore.game.status} />
      </p>

      <div className="mt-4 boxscore-scroll">
        <LineScoreTable boxscore={boxscore} />
      </div>

      <h2 className="boxscore-team-heading text-lg font-semibold text-foreground">
        {boxscore.away.team.name}（客隊）
      </h2>
      <div className="boxscore-scroll">
        <BattingTable side={boxscore.away} />
      </div>
      <BattingNotesView notes={boxscore.away.batting_notes} />
      <div className="boxscore-scroll">
        <PitchingTable side={boxscore.away} />
      </div>

      <h2 className="boxscore-team-heading text-lg font-semibold text-foreground">
        {boxscore.home.team.name}（主隊）
      </h2>
      <div className="boxscore-scroll">
        <BattingTable side={boxscore.home} />
      </div>
      <BattingNotesView notes={boxscore.home.batting_notes} />
      <div className="boxscore-scroll">
        <PitchingTable side={boxscore.home} />
      </div>

      <MvpSection game={boxscore.game} home={boxscore.home} away={boxscore.away} />
      <GameLifecycleActions game={boxscore.game} />
      <ReportImageSection game={boxscore.game} />
      <ReportSection gameId={boxscore.game.id} />
      <MediaWall gameId={boxscore.game.id} />
    </div>
  );
}

function MvpSection({
  game, home, away,
}: { game: Boxscore["game"]; home: BoxscoreTeamSide; away: BoxscoreTeamSide }) {
  const meQuery = useMe();
  const queryClient = useQueryClient();
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const candidatesQuery = useQuery({
    queryKey: ["mvp-candidates", game.id],
    queryFn: async () => {
      const [homeLineup, awayLineup, homePitching, awayPitching] = await Promise.all([
        fetchLineup(game.id, home.team.id),
        fetchLineup(game.id, away.team.id),
        fetchPitchingLines(game.id, home.team.id),
        fetchPitchingLines(game.id, away.team.id),
      ]);
      const byRosterId = new Map<number, string>();
      for (const row of [...homeLineup, ...awayLineup]) byRosterId.set(row.roster_id, row.name);
      for (const row of [...homePitching, ...awayPitching]) byRosterId.set(row.roster_id, row.name);
      return Array.from(byRosterId, ([roster_id, name]) => ({ roster_id, name }));
    },
    enabled: game.status === "final" || game.status === "reopened",
  });

  if (game.status !== "final" && game.status !== "reopened") return null;

  const isAdmin = meQuery.data?.role === "admin";
  const candidates = candidatesQuery.data ?? [];
  const mvpName = candidates.find((c) => c.roster_id === game.mvp_roster_id)?.name;

  async function handleChange(value: string) {
    setSaving(true);
    setError(null);
    try {
      await patchGame(game.id, { mvp_roster_id: value === "none" ? null : Number(value) });
      queryClient.invalidateQueries({ queryKey: ["boxscore", game.id] });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "設定 MVP 失敗");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="no-print mt-6 flex flex-wrap items-center gap-3">
      <span className="highlight-pill">MVP</span>
      {isAdmin ? (
        <Select
          value={game.mvp_roster_id ? String(game.mvp_roster_id) : "none"}
          onValueChange={handleChange}
          disabled={saving || candidatesQuery.isLoading}
        >
          <SelectTrigger className="w-48">
            <SelectValue placeholder="選擇 MVP" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="none">未設定</SelectItem>
            {candidates.map((c) => (
              <SelectItem key={c.roster_id} value={String(c.roster_id)}>
                {c.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      ) : (
        <span className="font-semibold text-foreground">{mvpName ?? "尚未設定"}</span>
      )}
      <FormError message={error} />
    </div>
  );
}

function GameLifecycleActions({ game }: { game: Boxscore["game"] }) {
  const meQuery = useMe();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (meQuery.data?.role !== "admin") return null;
  if (game.status !== "final") return null;

  async function handleReopen() {
    const reason = window.prompt("重開修訂原因（必填）：");
    if (!reason || !reason.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await reopenGame(game.id, reason.trim(), game.data_version);
      navigate(`/games/${game.id}/score-entry`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "重新開放失敗");
    } finally {
      setBusy(false);
    }
  }

  async function handleVoid() {
    const reason = window.prompt("作廢原因（必填，資料仍會保留但不列入排行榜）：");
    if (!reason || !reason.trim()) return;
    if (!window.confirm("確定要將這場比賽作廢嗎？")) return;
    setBusy(true);
    setError(null);
    try {
      await voidGame(game.id, reason.trim(), game.data_version);
      queryClient.invalidateQueries({ queryKey: ["boxscore", game.id] });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "作廢失敗");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="no-print mb-6 flex flex-wrap items-center gap-3 border-t border-border pt-4">
      <Button type="button" variant="outline" onClick={handleReopen} disabled={busy}>
        重新開放修訂
      </Button>
      <Button type="button" variant="destructive" onClick={handleVoid} disabled={busy}>
        作廢比賽
      </Button>
      <FormError message={error} />
    </div>
  );
}

function ReportImageSection({ game }: { game: Boxscore["game"] }) {
  const imageQuery = useQuery({
    queryKey: ["report-image", game.id, game.data_version],
    queryFn: () => fetchReportImage(game.id),
    enabled: game.status === "final",
    retry: false,
  });

  if (game.status !== "final") return null;

  return (
    <div className="no-print mt-8">
      <h2 className="mb-3 text-lg font-semibold text-foreground">戰報計分板</h2>
      <Card>
        <CardContent>
          {imageQuery.isLoading ? (
            <div className="flex flex-col items-center gap-2 py-8">
              <LoadingBlock rows={1} />
              <p className="text-sm text-muted-foreground">
                首次產生戰報圖需要幾秒鐘，請稍候…
              </p>
            </div>
          ) : imageQuery.isError || !imageQuery.data ? (
            <FormError message="戰報圖產生失敗，請稍後再試。" />
          ) : (
            <div className="grid gap-3">
              <img
                src={resolveMediaUrl(imageQuery.data.url)}
                alt="戰報計分板"
                className="w-full rounded-lg border border-border"
              />
              <a
                href={resolveMediaUrl(imageQuery.data.url)}
                target="_blank"
                rel="noreferrer"
                className="inline-flex w-fit items-center gap-1 text-sm text-primary hover:underline"
              >
                <Download className="size-4" />
                在新分頁開啟／下載
              </a>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function ReportSection({ gameId }: { gameId: number }) {
  const navigate = useNavigate();
  const reportsQuery = useQuery({
    queryKey: ["reports", "game", gameId],
    queryFn: () => fetchReportsForGame(gameId),
  });
  const meQuery = useMe();

  async function handleCreate() {
    const report = await createReport({ game_id: gameId });
    navigate(`/reports/${report.id}`);
  }

  const reports = reportsQuery.data ?? [];
  const isAdmin = meQuery.data?.role === "admin";

  return (
    <div className="no-print mt-8">
      <h2 className="mb-3 text-lg font-semibold text-foreground">賽後報導</h2>
      <Card>
        <CardContent>
          {reports.length === 0 ? (
            <EmptyState
              message="尚無報導。"
              action={
                isAdmin ? (
                  <Button type="button" variant="outline" size="sm" onClick={handleCreate}>
                    撰寫賽後報導
                  </Button>
                ) : undefined
              }
            />
          ) : (
            <ul className="grid gap-2">
              {reports.map((r) => (
                <li key={r.id} className="flex items-center gap-2">
                  <Link to={`/reports/${r.id}`} className="text-primary hover:underline">
                    {r.title}
                  </Link>
                  <ReportStatusBadge publishedAt={r.published_at} />
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function LineScoreTable({ boxscore }: { boxscore: Boxscore }) {
  const innings = Math.max(boxscore.line_score.home.length, boxscore.line_score.away.length);
  const inningNumbers = Array.from({ length: innings }, (_, i) => i + 1);

  return (
    <table className="boxscore-table">
      <thead>
        <tr>
          <th className="name-cell">隊伍</th>
          {inningNumbers.map((n) => (
            <th key={n}>{n}</th>
          ))}
          <th>得分</th>
          <th>安打</th>
          <th>失誤</th>
        </tr>
      </thead>
      <tbody>
        <LineScoreRow
          name={boxscore.away.team.name}
          innings={boxscore.line_score.away}
          totals={boxscore.line_score.away_totals}
          totalInnings={innings}
        />
        <LineScoreRow
          name={boxscore.home.team.name}
          innings={boxscore.line_score.home}
          totals={boxscore.line_score.home_totals}
          totalInnings={innings}
        />
      </tbody>
    </table>
  );
}

function LineScoreRow({
  name,
  innings,
  totals,
  totalInnings,
}: {
  name: string;
  innings: number[];
  totals: { r: number; h: number; e: number };
  totalInnings: number;
}) {
  return (
    <tr>
      <td className="name-cell">{name}</td>
      {Array.from({ length: totalInnings }, (_, i) => (
        <td key={i}>{innings[i] ?? ""}</td>
      ))}
      <td>
        <strong>{totals.r}</strong>
      </td>
      <td>{totals.h}</td>
      <td>{totals.e}</td>
    </tr>
  );
}

function BattingTable({ side }: { side: BoxscoreTeamSide }) {
  return (
    <table className="boxscore-table">
      <thead>
        <tr>
          <th className="col-secondary">打序</th>
          <th className="name-cell">姓名</th>
          <th className="col-secondary">守位</th>
          <th>打數</th>
          <th className="col-secondary">得分</th>
          <th>安打</th>
          <th>打點</th>
          <th className="col-secondary">保送</th>
          <th className="col-secondary">三振</th>
          <th>打擊率</th>
        </tr>
      </thead>
      <tbody>
        {side.batting.map((row) => (
          <tr key={`${row.player_id}-${row.sub}`}>
            <td className="col-secondary">{row.sub > 0 ? `${row.order ?? ""}-${row.sub}` : row.order ?? ""}</td>
            <td className="name-cell">
              <Link to={`/players/${row.player_id}`} className="hover:underline">
                {row.name}
              </Link>
            </td>
            <td className="col-secondary">{row.pos ?? ""}</td>
            <td>{row.ab}</td>
            <td className="col-secondary">{row.r}</td>
            <td>{row.h}</td>
            <td>{row.rbi}</td>
            <td className="col-secondary">{row.bb}</td>
            <td className="col-secondary">{row.so}</td>
            <td>{row.avg}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function BattingNotesView({ notes }: { notes: BoxscoreBattingNotes }) {
  const lines: string[] = [];
  if (notes["2B"].length > 0) lines.push(`二壘打:${notes["2B"].join(", ")}`);
  if (notes["3B"].length > 0) lines.push(`三壘打:${notes["3B"].join(", ")}`);
  if (notes.HR.length > 0) lines.push(`全壘打:${notes.HR.join(", ")}`);
  if (notes.SB.length > 0) lines.push(`盜壘:${notes.SB.join(", ")}`);
  if (notes.LOB !== null) lines.push(`殘壘:${notes.LOB}`);

  if (lines.length === 0) return null;
  return (
    <div className="boxscore-notes">
      {lines.map((line) => (
        <div key={line}>{line}</div>
      ))}
    </div>
  );
}

function PitchingTable({ side }: { side: BoxscoreTeamSide }) {
  if (side.pitching.length === 0) return null;
  return (
    <table className="boxscore-table">
      <thead>
        <tr>
          <th className="name-cell">投手</th>
          <th>投球局數</th>
          <th className="col-secondary">被安打</th>
          <th className="col-secondary">失分</th>
          <th>自責分</th>
          <th className="col-secondary">保送</th>
          <th>三振</th>
          <th className="col-secondary">被全壘打</th>
          <th>防禦率</th>
          <th>勝敗</th>
        </tr>
      </thead>
      <tbody>
        {side.pitching.map((row) => (
          <tr key={row.player_id}>
            <td className="name-cell">
              <Link to={`/players/${row.player_id}`} className="hover:underline">
                {row.name}
              </Link>
            </td>
            <td>{row.ip}</td>
            <td className="col-secondary">{row.h}</td>
            <td className="col-secondary">{row.r}</td>
            <td>{row.er}</td>
            <td className="col-secondary">{row.bb}</td>
            <td>{row.so}</td>
            <td className="col-secondary">{row.hr}</td>
            <td>{row.era}</td>
            <td>{row.decision ?? ""}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
