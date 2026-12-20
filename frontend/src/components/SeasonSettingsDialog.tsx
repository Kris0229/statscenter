import { Button } from "@astryxdesign/core/Button";
import { Dialog, DialogHeader } from "@astryxdesign/core/Dialog";
import { NumberInput } from "@astryxdesign/core/NumberInput";
import { Text } from "@astryxdesign/core/Text";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { FormEvent } from "react";

import { updateSeason } from "@/api/client";
import type { SeasonUpdateInput } from "@/api/client";
import { apiErrorMessage } from "@/api/errorMessages";
import type { Season } from "@/api/types";
import { FormError } from "@/components/FormStatus";

interface SeasonSettingsDialogProps {
  /** The season to edit; null keeps the dialog closed. */
  season: Season | null;
  onClose: () => void;
  onSaved: (season: Season) => void;
}

/** The server stores factors as NUMERIC(4,2); more decimals would be a 422. */
function hasMoreThanTwoDecimals(value: number): boolean {
  return Math.abs(value * 100 - Math.round(value * 100)) > 1e-9;
}

/** T41: edit innings per game and the leaderboard qualifier factors after creation. */
export function SeasonSettingsDialog({ season, onClose, onSaved }: SeasonSettingsDialogProps) {
  return (
    <Dialog
      isOpen={season !== null}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      width={480}
      padding={4}
      purpose="form"
    >
      {/* Keyed by season so every opening starts from the saved values. */}
      {season && <SeasonSettingsForm key={season.id} season={season} onDone={onClose} onSaved={onSaved} />}
    </Dialog>
  );
}

function SeasonSettingsForm({
  season,
  onDone,
  onSaved,
}: {
  season: Season;
  onDone: () => void;
  onSaved: (season: Season) => void;
}) {
  const queryClient = useQueryClient();
  const [innings, setInnings] = useState<number | null>(season.innings_per_game);
  const [inningsEntryError, setInningsEntryError] = useState(false);
  const [paFactor, setPaFactor] = useState<number | null>(Number(season.pa_qualifier_factor));
  const [paEntryError, setPaEntryError] = useState(false);
  const [ipFactor, setIpFactor] = useState<number | null>(Number(season.ip_qualifier_factor));
  const [ipEntryError, setIpEntryError] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (innings === null || inningsEntryError || innings < 1 || innings > 20) {
      setError("每場局數須介於 1 至 20 局之間。");
      return;
    }
    if (paFactor === null || paEntryError || paFactor < 0 || paFactor > 99.99) {
      setError("打擊門檻係數須介於 0 至 99.99 之間。");
      return;
    }
    if (ipFactor === null || ipEntryError || ipFactor < 0 || ipFactor > 99.99) {
      setError("投手門檻係數須介於 0 至 99.99 之間。");
      return;
    }
    if (hasMoreThanTwoDecimals(paFactor)) {
      setError("打擊門檻係數最多兩位小數。");
      return;
    }
    if (hasMoreThanTwoDecimals(ipFactor)) {
      setError("投手門檻係數最多兩位小數。");
      return;
    }
    // Send only what changed, so an unchanged innings value never trips the
    // server's "games already have data" guard.
    const payload: SeasonUpdateInput = {};
    if (innings !== season.innings_per_game) payload.innings_per_game = innings;
    if (paFactor !== Number(season.pa_qualifier_factor)) payload.pa_qualifier_factor = paFactor;
    if (ipFactor !== Number(season.ip_qualifier_factor)) payload.ip_qualifier_factor = ipFactor;
    if (Object.keys(payload).length === 0) {
      onDone();
      return;
    }

    setError(null);
    setSubmitting(true);
    try {
      const updated = await updateSeason(season.id, payload);
      // Qualifier factors feed every leaderboard and export of this season.
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["seasons"] }),
        queryClient.invalidateQueries({ queryKey: ["leaderboard"] }),
      ]);
      onSaved(updated);
      onDone();
    } catch (err) {
      setError(apiErrorMessage(err, "修改賽季設定失敗"));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="grid gap-4">
      <DialogHeader
        title={`編輯賽季設定：${season.name}`}
        subtitle="門檻係數隨時可以修改，排行榜會立即依新門檻重新計算。"
        onOpenChange={(open) => {
          if (!open) onDone();
        }}
      />
      <NumberInput
        id="season-edit-innings"
        label="每場局數"
        isRequired
        isIntegerOnly
        value={innings}
        onChange={(value) => setInnings(value)}
        onEntryErrorChange={(entryError) => setInningsEntryError(entryError !== null)}
        width="100%"
      />
      <Text type="supporting" size="sm">
        每場局數只能在這個賽季還沒有任何比賽輸入比分或投手成績時修改；已有資料後再改，會讓計分表的局數格與已存的逐局比分對不起來，防禦率也會跟著變動。
      </Text>
      <NumberInput
        id="season-edit-pa-factor"
        label="打擊門檻係數（每場打席）"
        isRequired
        step={0.1}
        value={paFactor}
        onChange={(value) => setPaFactor(value)}
        onEntryErrorChange={(entryError) => setPaEntryError(entryError !== null)}
        width="100%"
      />
      <NumberInput
        id="season-edit-ip-factor"
        label="投手門檻係數（每場局數）"
        isRequired
        step={0.1}
        value={ipFactor}
        onChange={(value) => setIpFactor(value)}
        onEntryErrorChange={(entryError) => setIpEntryError(entryError !== null)}
        width="100%"
      />
      <FormError message={error} />
      <div className="flex flex-wrap justify-end gap-3">
        <Button type="button" variant="secondary" label="取消" onClick={onDone} />
        <Button
          type="submit"
          variant="primary"
          label={submitting ? "儲存中…" : "儲存"}
          isLoading={submitting}
        />
      </div>
    </form>
  );
}
