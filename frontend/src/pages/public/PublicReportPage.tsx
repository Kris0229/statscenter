import { Card } from "@astryxdesign/core/Card";
import { Link } from "@astryxdesign/core/Link";
import { Heading, Text } from "@astryxdesign/core/Text";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { useParams } from "react-router-dom";

import { PublicApiError, fetchPublicReportDetail, resolvePublicMediaUrl } from "@/api/public";
import type {
  PublicBoxscoreBattingNotes,
  PublicBoxscoreTeamSide,
  PublicLineScore,
} from "@/api/public";
import { EmptyState } from "@/components/EmptyState";
import { LoadingBlock } from "@/components/Loading";
import { RouterLink } from "@/components/RouterLink";
import "../BoxscorePage.css";
import { usePublicLeagueContext } from "./PublicLayout";

export function PublicReportPage() {
  const { slug } = usePublicLeagueContext();
  const { reportId: reportIdParam } = useParams<{ reportId: string }>();
  const reportId = Number(reportIdParam);

  const reportQuery = useQuery({
    queryKey: ["public", "report", slug, reportId],
    queryFn: () => fetchPublicReportDetail(slug, reportId),
    enabled: Number.isFinite(reportId),
    retry: false,
  });

  const backPath = `/p/${encodeURIComponent(slug)}/reports`;

  if (reportQuery.isLoading) {
    return <LoadingBlock rows={6} />;
  }

  if (reportQuery.isError || !reportQuery.data) {
    const isNotFound = reportQuery.error instanceof PublicApiError && reportQuery.error.status === 404;
    return (
      <div className="grid gap-4">
        <Link as={RouterLink} href={backPath} size="sm">
          <span className="inline-flex items-center gap-1">
            <ArrowLeft className="size-4" />
            回戰報清單
          </span>
        </Link>
        <EmptyState message={isNotFound ? "找不到此篇戰報。" : "無法載入戰報資料。"} />
      </div>
    );
  }

  const report = reportQuery.data;

  return (
    <article className="grid gap-6">
      <div>
        <Link as={RouterLink} href={backPath} size="sm">
          <span className="inline-flex items-center gap-1">
            <ArrowLeft className="size-4" />
            回戰報清單
          </span>
        </Link>
        <div className="mt-3">
          <Heading level={1}>{report.title}</Heading>
        </div>
        <Text as="p" type="supporting" className="mt-1">
          {report.away.team_name} @ {report.home.team_name} · {report.game_date}
          {report.venue && <> · {report.venue}</>}
        </Text>
      </div>

      {report.image_url && (
        <Card padding={3}>
          <img
            src={resolvePublicMediaUrl(report.image_url)}
            alt="戰報計分板"
            className="w-full rounded-lg border border-border"
          />
        </Card>
      )}

      {report.content && (
        <Card>
          <Text as="div" className="whitespace-pre-wrap leading-relaxed">
            {report.content}
          </Text>
        </Card>
      )}

      <section aria-label="逐局比分" className="boxscore-scroll">
        <PublicLineScoreTable
          lineScore={report.line_score}
          awayName={report.away.team_name}
          homeName={report.home.team_name}
        />
      </section>

      <section aria-label={`${report.away.team_name} Boxscore`}>
        <Heading level={2} className="boxscore-team-heading">
          {report.away.team_name}（客隊）
        </Heading>
        <div className="boxscore-scroll">
          <PublicBattingTable side={report.away} />
        </div>
        <PublicBattingNotesView notes={report.away.batting_notes} />
        <div className="boxscore-scroll">
          <PublicPitchingTable side={report.away} />
        </div>
      </section>

      <section aria-label={`${report.home.team_name} Boxscore`}>
        <Heading level={2} className="boxscore-team-heading">
          {report.home.team_name}（主隊）
        </Heading>
        <div className="boxscore-scroll">
          <PublicBattingTable side={report.home} />
        </div>
        <PublicBattingNotesView notes={report.home.batting_notes} />
        <div className="boxscore-scroll">
          <PublicPitchingTable side={report.home} />
        </div>
      </section>
    </article>
  );
}

function PublicLineScoreTable({
  lineScore,
  awayName,
  homeName,
}: {
  lineScore: PublicLineScore;
  awayName: string;
  homeName: string;
}) {
  const innings = Math.max(lineScore.home.length, lineScore.away.length);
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
        <tr>
          <td className="name-cell">{awayName}</td>
          {inningNumbers.map((_, i) => (
            <td key={i}>{lineScore.away[i] ?? ""}</td>
          ))}
          <td>
            <strong>{lineScore.away_totals.r}</strong>
          </td>
          <td>{lineScore.away_totals.h}</td>
          <td>{lineScore.away_totals.e}</td>
        </tr>
        <tr>
          <td className="name-cell">{homeName}</td>
          {inningNumbers.map((_, i) => (
            <td key={i}>{lineScore.home[i] ?? ""}</td>
          ))}
          <td>
            <strong>{lineScore.home_totals.r}</strong>
          </td>
          <td>{lineScore.home_totals.h}</td>
          <td>{lineScore.home_totals.e}</td>
        </tr>
      </tbody>
    </table>
  );
}

function PublicBattingTable({ side }: { side: PublicBoxscoreTeamSide }) {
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
        {side.batting.map((row, i) => (
          <tr key={`${row.name}-${row.order}-${row.sub}-${i}`}>
            <td className="col-secondary">
              {row.sub > 0 ? `${row.order ?? ""}-${row.sub}` : (row.order ?? "")}
            </td>
            <td className="name-cell">{row.name}</td>
            <td className="col-secondary">{row.pos ?? ""}</td>
            <td>{row.ab}</td>
            <td className="col-secondary">{row.r}</td>
            <td>{row.h}</td>
            <td>{row.rbi}</td>
            <td className="col-secondary">{row.bb}</td>
            <td className="col-secondary">{row.so}</td>
            <td>{row.avg ?? "—"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function PublicBattingNotesView({ notes }: { notes: PublicBoxscoreBattingNotes }) {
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

function PublicPitchingTable({ side }: { side: PublicBoxscoreTeamSide }) {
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
        {side.pitching.map((row, i) => (
          <tr key={`${row.name}-${i}`}>
            <td className="name-cell">{row.name}</td>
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
