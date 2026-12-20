import { Avatar } from "@astryxdesign/core/Avatar";
import { Button } from "@astryxdesign/core/Button";
import { ClickableCard } from "@astryxdesign/core/ClickableCard";
import { Text } from "@astryxdesign/core/Text";
import { TextInput } from "@astryxdesign/core/TextInput";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { FormEvent } from "react";

import { createTeam, fetchTeams } from "@/api/client";
import { apiErrorMessage } from "@/api/errorMessages";
import { EmptyState } from "@/components/EmptyState";
import { FormError } from "@/components/FormStatus";
import { LoadingBlock } from "@/components/Loading";
import { PageHeader } from "@/components/PageHeader";
import { useMe } from "@/hooks/useMe";

export function TeamsPage() {
  const queryClient = useQueryClient();
  const teamsQuery = useQuery({ queryKey: ["teams"], queryFn: fetchTeams });
  // Only league admins create teams; super_admin's league view is read-only.
  const isAdmin = useMe().data?.role === "admin";

  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) {
      setError("請輸入球隊名稱");
      return;
    }
    setError(null);
    setSubmitting(true);
    try {
      await createTeam({ name: name.trim() });
      setName("");
      queryClient.invalidateQueries({ queryKey: ["teams"] });
    } catch (err) {
      setError(apiErrorMessage(err, "建立球隊失敗"));
    } finally {
      setSubmitting(false);
    }
  }

  if (teamsQuery.isLoading) return <LoadingBlock />;

  return (
    <div className="max-w-3xl">
      <PageHeader title="球隊" />

      {isAdmin && (
        <div className="mb-6 grid gap-2">
          <form onSubmit={handleSubmit} className="flex items-start gap-2">
            <div className="min-w-0 flex-1">
              <TextInput
                label="新增球隊名稱"
                isLabelHidden
                placeholder="新增球隊名稱"
                value={name}
                onChange={(value) => setName(value)}
                isRequired
                width="100%"
              />
            </div>
            <Button
              type="submit"
              variant="primary"
              label={submitting ? "建立中…" : "新增球隊"}
              isLoading={submitting}
            />
          </form>
          <FormError message={error} />
        </div>
      )}

      {teamsQuery.data?.length === 0 ? (
        <EmptyState message="尚無球隊。" />
      ) : (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 md:grid-cols-3">
          {teamsQuery.data?.map((team) => (
            <ClickableCard key={team.id} label={team.name} href={`/teams/${team.id}`}>
              <div className="flex items-center gap-3">
                <Avatar src={team.logo_url ?? undefined} name={team.name} size="md" tooltip={false} />
                <Text weight="medium">{team.name}</Text>
              </div>
            </ClickableCard>
          ))}
        </div>
      )}
    </div>
  );
}
