import { Button } from "@astryxdesign/core/Button";
import { Dialog, DialogHeader } from "@astryxdesign/core/Dialog";
import { NumberInput } from "@astryxdesign/core/NumberInput";
import { Selector } from "@astryxdesign/core/Selector";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import type { FormEvent } from "react";

import { ApiError, fetchTeams, transferPlayer } from "@/api/client";
import { apiErrorMessage } from "@/api/errorMessages";
import type { Player } from "@/api/types";
import { FormError } from "@/components/FormStatus";

interface TransferPlayerDialogProps {
  /** The player to transfer; null keeps the dialog closed. */
  player: Player | null;
  onClose: () => void;
}

/** SPEC §5.5: transfer a player to another active team in the same league. */
export function TransferPlayerDialog({ player, onClose }: TransferPlayerDialogProps) {
  return (
    <Dialog
      isOpen={player !== null}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      width={440}
      padding={4}
      purpose="form"
    >
      {/* Keyed by player so every opening starts from a fresh form. */}
      {player && <TransferForm key={player.id} player={player} onDone={onClose} />}
    </Dialog>
  );
}

function TransferForm({ player, onDone }: { player: Player; onDone: () => void }) {
  const queryClient = useQueryClient();
  const teamsQuery = useQuery({ queryKey: ["teams"], queryFn: fetchTeams });
  const targets = (teamsQuery.data ?? []).filter((t) => t.id !== player.team_id && t.status === "active");

  const [toTeamId, setToTeamId] = useState<string | null>(null);
  const [number, setNumber] = useState<number | null>(player.number);
  const [numberError, setNumberError] = useState<string | null>(null);
  // NumberInput keeps rejected text ("abc", "12.5") in the field without
  // calling onChange, so `number` can still hold the prefilled value.
  const [numberEntryError, setNumberEntryError] = useState(false);
  const numberInputRef = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (toTeamId === null || number === null || numberEntryError) return;
    // Submit what the field shows, never a stale committed value.
    const raw = numberInputRef.current?.value.trim() ?? String(number);
    if (!/^\d{1,2}$/.test(raw)) {
      setNumberError("背號請輸入 0–99 的整數");
      return;
    }
    const submitted = Number(raw);
    setNumberError(null);
    setError(null);
    setSubmitting(true);
    const target = Number(toTeamId);
    try {
      await transferPlayer(player.id, { to_team_id: target, number: submitted });
      // Both rosters changed (and their team pages).
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["team", player.team_id] }),
        queryClient.invalidateQueries({ queryKey: ["team", target] }),
      ]);
      onDone();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setNumberError(`背號 ${submitted} 在目標球隊已有人使用，請換一個背號`);
      } else {
        setError(apiErrorMessage(err, "轉隊失敗"));
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="grid gap-4">
      <DialogHeader
        title={`轉隊：${player.name}`}
        subtitle="過去比賽的成績仍算在原球隊；轉隊後的出賽記在新球隊。"
        onOpenChange={(open) => {
          if (!open) onDone();
        }}
      />
      <Selector
        label="目標球隊"
        isRequired
        value={toTeamId ?? undefined}
        onChange={(value) => setToTeamId(value)}
        placeholder={targets.length ? "選擇球隊" : "沒有其他可轉入的球隊"}
        options={targets.map((t) => ({ value: String(t.id), label: t.name }))}
      />
      <NumberInput
        ref={numberInputRef}
        label="背號"
        isRequired
        isIntegerOnly
        min={0}
        max={99}
        value={number}
        onChange={(value) => {
          setNumber(value);
          setNumberError(null);
        }}
        onEntryErrorChange={(entryError) => setNumberEntryError(entryError !== null)}
        status={numberError ? { type: "error", message: numberError } : undefined}
        statusVariant="detached"
      />
      <FormError message={error} />
      <Button
        type="submit"
        variant="primary"
        label={submitting ? "轉隊中…" : "確認轉隊"}
        isLoading={submitting}
        isDisabled={toTeamId === null || number === null || numberEntryError}
      />
    </form>
  );
}
