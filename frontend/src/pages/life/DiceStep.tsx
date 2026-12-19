import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Heading, Text } from "@astryxdesign/core/Text";
import { Dices, Undo2 } from "lucide-react";
import { useState } from "react";

import type { AttributeCode, LifeDraft } from "@/api/life";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { ATTRIBUTE_LABELS, ATTRIBUTE_ORDER, MAX_DICE_PER_ATTRIBUTE, attributeName } from "@/life/catalog";

/** 擲骰與配點（規格 §13.1、§2.5）：伺服器給五顆，逐顆指定一項，可撤回再配。 */
export function DiceStep({
  draft,
  busy,
  offline,
  animating,
  onRoll,
  onReroll,
  onPlace,
  onUnplace,
  onClear,
  onSkipAnimation,
  onBack,
  onNext,
}: {
  draft: LifeDraft;
  busy: boolean;
  offline: boolean;
  animating: boolean;
  onRoll: () => void;
  onReroll: () => void;
  onPlace: (die: number, attribute: AttributeCode) => void;
  onUnplace: (die: number) => void;
  onClear: () => void;
  onSkipAnimation: () => void;
  onBack: () => void;
  onNext: () => void;
}) {
  const [selectedDie, setSelectedDie] = useState<number | null>(null);
  const [rerollOpen, setRerollOpen] = useState(false);
  const dice = draft.dice;
  const placedOn = new Map(draft.allocation.map((p) => [p.die, p.attribute]));
  const disabled = busy || offline || animating;

  if (!dice) {
    return (
      <Card padding={4}>
        <div className="grid gap-4">
          <Heading level={2}>擲骰</Heading>
          <Text as="p">
            由伺服器一次擲出五顆六面骰，你再把每顆骰子的點數放到一項屬性上。單一屬性靠骰子最多加 {MAX_DICE_PER_ATTRIBUTE} 點。
          </Text>
          <Text as="p" type="supporting">
            擲出第一組之後，出身與流派就會鎖定。之後有一次整組重擲的機會。
          </Text>
          <div className="flex flex-wrap gap-2">
            <Button type="button" variant="secondary" label="上一步：流派" onClick={onBack} isDisabled={busy} />
            <Button
              type="button"
              variant="primary"
              label="擲骰"
              icon={<Dices aria-hidden className="size-4" />}
              onClick={onRoll}
              isDisabled={busy || offline}
              isLoading={busy}
            />
          </div>
        </div>
      </Card>
    );
  }

  const selectedValue = selectedDie !== null ? dice[selectedDie - 1] : null;
  return (
    <Card padding={4}>
      <div className="grid gap-4">
        <Heading level={2}>配點</Heading>
        <Text as="p" type="supporting">
          先選一顆骰子，再按屬性旁的「放入」。每顆骰子只能放在一項、不能拆分；放錯可以撤回再配。
        </Text>

        <section aria-label="這組骰子" className="grid gap-2">
          <Heading level={3}>這組骰子</Heading>
          {animating && (
            <div className="flex flex-wrap items-center gap-2">
              <Text>擲骰中…</Text>
              <Button type="button" variant="ghost" size="sm" label="略過動畫" onClick={onSkipAnimation} />
            </div>
          )}
          <div className="flex flex-wrap gap-2">
            {dice.map((value, index) => {
              const die = index + 1;
              const placed = placedOn.get(die);
              const pressed = selectedDie === die;
              return (
                <button
                  key={die}
                  type="button"
                  className={`life-die ${animating ? "life-die-rolling" : ""}`}
                  aria-pressed={pressed}
                  aria-label={
                    placed
                      ? `第 ${die} 顆：${value} 點，已放在${ATTRIBUTE_LABELS[placed]}`
                      : `第 ${die} 顆：${value} 點${pressed ? "，已選取" : ""}`
                  }
                  disabled={disabled || placed !== undefined}
                  data-placed={placed !== undefined}
                  onClick={() => setSelectedDie(pressed ? null : die)}
                >
                  <span>{animating ? "?" : value}</span>
                  {!animating && placed && <span className="life-die-tag">{ATTRIBUTE_LABELS[placed]}</span>}
                  {!animating && pressed && <span className="life-die-tag">已選</span>}
                </button>
              );
            })}
          </div>
          <Text as="p" type="supporting" size="sm">
            {selectedDie !== null && selectedValue !== null
              ? `已選取第 ${selectedDie} 顆（${selectedValue} 點），請選擇要放入的屬性。`
              : `已放 ${draft.allocation.length} / ${dice.length} 顆。`}
          </Text>
        </section>

        <section aria-label="八項屬性" className="grid">
          <Heading level={3}>八項屬性</Heading>
          {ATTRIBUTE_ORDER.map((a) => {
            const fromDice = draft.dice_totals[a];
            const placed = draft.allocation.filter((p) => p.attribute === a);
            return (
              <div key={a} className="life-attr-row">
                <div className="grid gap-1">
                  <Text weight="medium">
                    {attributeName(a)} <span className="stat-figure">{draft.preview[a]}</span>
                  </Text>
                  <Text type="supporting" size="sm">
                    骰子 +{fromDice}／上限 {MAX_DICE_PER_ATTRIBUTE}
                  </Text>
                  {placed.length > 0 && (
                    <div className="flex flex-wrap gap-1">
                      {placed.map((p) => (
                        <Button
                          key={p.die}
                          type="button"
                          size="sm"
                          variant="secondary"
                          icon={<Undo2 aria-hidden className="size-3" />}
                          label={`撤回第 ${p.die} 顆（${dice[p.die - 1]} 點）`}
                          onClick={() => onUnplace(p.die)}
                          isDisabled={disabled}
                        />
                      ))}
                    </div>
                  )}
                </div>
                <Button
                  type="button"
                  size="sm"
                  variant="primary"
                  label="放入"
                  aria-label={
                    selectedDie !== null
                      ? `把第 ${selectedDie} 顆（${selectedValue} 點）放入${ATTRIBUTE_LABELS[a]}`
                      : `放入${ATTRIBUTE_LABELS[a]}（請先選骰子）`
                  }
                  isDisabled={disabled || selectedDie === null}
                  onClick={() => {
                    if (selectedDie === null) return;
                    onPlace(selectedDie, a);
                    setSelectedDie(null);
                  }}
                />
              </div>
            );
          })}
          <p className="mt-2">
            <Text weight="medium">
              目前合計 <span className="stat-figure">{draft.total}</span>
            </Text>
          </p>
        </section>

        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            variant="secondary"
            label="全部撤回"
            onClick={onClear}
            isDisabled={disabled || draft.allocation.length === 0}
          />
          {draft.rerolls_remaining > 0 ? (
            <Button
              type="button"
              variant="secondary"
              label={`整組重擲（剩 ${draft.rerolls_remaining} 次）`}
              icon={<Dices aria-hidden className="size-4" />}
              onClick={() => setRerollOpen(true)}
              isDisabled={disabled}
            />
          ) : (
            <Text type="supporting">整組重擲的機會已用完。</Text>
          )}
        </div>

        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="secondary" label="上一步：流派（已鎖定）" onClick={onBack} isDisabled={busy} />
          <Button
            type="button"
            variant="primary"
            label="下一步：確認"
            onClick={onNext}
            isDisabled={busy || animating || !draft.can_confirm}
          />
        </div>
        {!draft.can_confirm && (
          <Text as="p" type="supporting" size="sm">
            五顆骰子都放好才能進入確認。
          </Text>
        )}
      </div>

      <ConfirmDialog
        open={rerollOpen}
        onOpenChange={setRerollOpen}
        title="放棄這組骰子並整組重擲？"
        description="目前這組骰子和配點都會放棄，不能找回；每個角色只能重擲一次。按「取消」不會用掉重擲機會。"
        confirmLabel="放棄並重擲"
        cancelLabel="取消"
        busy={busy}
        onConfirm={() => {
          setRerollOpen(false);
          setSelectedDie(null);
          onReroll();
        }}
      />
    </Card>
  );
}
