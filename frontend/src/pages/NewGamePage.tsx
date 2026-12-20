import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { DateInput } from "@astryxdesign/core/DateInput";
import type { DateInputProps } from "@astryxdesign/core/DateInput";
import { Selector } from "@astryxdesign/core/Selector";
import { TextInput } from "@astryxdesign/core/TextInput";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { createGame, fetchSeasons, fetchTeams } from "@/api/client";
import { apiErrorMessage } from "@/api/errorMessages";
import { FormError } from "@/components/FormStatus";
import { LoadingBlock } from "@/components/Loading";
import { PageHeader } from "@/components/PageHeader";

export function NewGamePage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const seasonsQuery = useQuery({ queryKey: ["seasons"], queryFn: fetchSeasons });
  const teamsQuery = useQuery({ queryKey: ["teams"], queryFn: fetchTeams });

  const initialSeasonParam = Number(searchParams.get("season_id"));
  const [selectedSeasonId, setSelectedSeasonId] = useState<number | null>(
    Number.isInteger(initialSeasonParam) && initialSeasonParam > 0 ? initialSeasonParam : null,
  );
  const [gameDate, setGameDate] = useState<DateInputProps["value"]>(undefined);
  const [venue, setVenue] = useState("");
  const [code, setCode] = useState("");
  const [homeTeamId, setHomeTeamId] = useState<number | "">("");
  const [awayTeamId, setAwayTeamId] = useState<number | "">("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const seasons = seasonsQuery.data ?? [];
  const defaultSeason = seasons.find((s) => s.is_current) ?? seasons[0];
  const targetSeason = seasons.find((s) => s.id === selectedSeasonId) ?? defaultSeason;
  const teamOptions = (teamsQuery.data ?? []).map((t) => ({ value: String(t.id), label: t.name }));

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!targetSeason) return;
    if (!gameDate) {
      setError("請選擇比賽日期");
      return;
    }
    if (awayTeamId === "" || homeTeamId === "") {
      setError("請選擇客隊與主隊");
      return;
    }
    if (homeTeamId === awayTeamId) {
      setError("主隊與客隊不可相同");
      return;
    }
    setSubmitting(true);
    try {
      const game = await createGame({
        season_id: targetSeason.id,
        game_date: gameDate,
        venue: venue || undefined,
        code: code || undefined,
        home_team_id: homeTeamId,
        away_team_id: awayTeamId,
      });
      navigate(`/games/${game.id}/score-entry`);
    } catch (err) {
      setError(apiErrorMessage(err, "建立比賽失敗"));
    } finally {
      setSubmitting(false);
    }
  }

  if (seasonsQuery.isLoading || teamsQuery.isLoading) return <LoadingBlock />;

  return (
    <div className="max-w-lg">
      <PageHeader
        title="新增比賽"
        description={targetSeason ? `賽季：${targetSeason.name}（${targetSeason.year}）` : undefined}
      />
      <Card>
        <form onSubmit={handleSubmit} className="grid gap-4">
          {seasons.length > 0 && targetSeason && (
            <div className="grid gap-1.5">
              <label htmlFor="new-game-season" className="text-sm font-medium text-ink">
                賽季
              </label>
              <select
                id="new-game-season"
                aria-label="賽季"
                value={String(targetSeason.id)}
                onChange={(e) => setSelectedSeasonId(Number(e.target.value))}
                className="w-full rounded-md border border-border bg-surface px-3 py-2 text-sm text-ink"
              >
                {seasons.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}（{s.year}
                    {s.is_current ? "・目前賽季" : ""}）
                  </option>
                ))}
              </select>
            </div>
          )}
          <DateInput
            id="game-date"
            label="日期"
            format="system_date"
            value={gameDate}
            onChange={(value) => setGameDate(value)}
            isRequired
            width="100%"
          />
          <Selector
            id="away-team"
            label="客隊"
            isRequired
            placeholder="請選擇"
            value={awayTeamId ? String(awayTeamId) : undefined}
            onChange={(v) => setAwayTeamId(v ? Number(v) : "")}
            options={teamOptions}
            width="100%"
          />
          <Selector
            id="home-team"
            label="主隊"
            isRequired
            placeholder="請選擇"
            value={homeTeamId ? String(homeTeamId) : undefined}
            onChange={(v) => setHomeTeamId(v ? Number(v) : "")}
            options={teamOptions}
            width="100%"
          />
          <TextInput
            id="venue"
            label="場地"
            value={venue}
            onChange={(value) => setVenue(value)}
            width="100%"
          />
          <TextInput
            id="code"
            label="賽事代碼"
            value={code}
            onChange={(value) => setCode(value)}
            width="100%"
          />
          <FormError message={error} />
          <Button
            type="submit"
            variant="primary"
            label={submitting ? "建立中…" : "建立比賽並開始計分"}
            isLoading={submitting}
            isDisabled={!targetSeason}
          />
        </form>
      </Card>
    </div>
  );
}
