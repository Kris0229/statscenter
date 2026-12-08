import { useState } from "react";
import { BookOpen } from "lucide-react";

import { Button } from "@astryxdesign/core/Button";
import { Dialog, DialogHeader } from "@astryxdesign/core/Dialog";
import { Table, pixel } from "@astryxdesign/core/Table";
import type { TableColumn } from "@astryxdesign/core/Table";
import { Heading } from "@astryxdesign/core/Text";

interface Term extends Record<string, unknown> {
  term: string;
  desc: string;
}

const BATTING_TERMS: Term[] = [
  { term: "打序", desc: "打擊順序" },
  { term: "背號", desc: "球衣號碼" },
  { term: "守位", desc: "從聯盟守位清單選擇（下拉選單），非自由輸入文字" },
  { term: "PA", desc: "打席（AB+BB+HP+SH+SF，系統自動計算，不可手動輸入）" },
  { term: "AB", desc: "打數" },
  { term: "SH", desc: "犧牲觸擊" },
  { term: "SF", desc: "高飛犧牲打" },
  { term: "BB", desc: "四壞球保送" },
  { term: "HP", desc: "觸身球" },
  { term: "R", desc: "得分" },
  { term: "H", desc: "安打" },
  { term: "2B", desc: "二壘打" },
  { term: "3B", desc: "三壘打" },
  { term: "HR", desc: "全壘打" },
  { term: "RBI", desc: "打點" },
  { term: "SO", desc: "三振" },
  { term: "SB", desc: "盜壘成功" },
  { term: "CS", desc: "盜壘失敗" },
  { term: "GIDP", desc: "雙殺打" },
  { term: "E", desc: "失誤" },
];

const PITCHING_TERMS: Term[] = [
  { term: "背號", desc: "球衣號碼" },
  { term: "局數(outs)", desc: "投球局數，以出局數輸入（3 出局 = 1 局）" },
  { term: "NP", desc: "投球數" },
  { term: "BF", desc: "面對打者數" },
  { term: "AB", desc: "對方打數" },
  { term: "H", desc: "被安打" },
  { term: "HR", desc: "被全壘打" },
  { term: "BB", desc: "保送" },
  { term: "HP", desc: "觸身球" },
  { term: "SO", desc: "三振" },
  { term: "R", desc: "失分" },
  { term: "ER", desc: "自責分" },
  { term: "WP", desc: "暴投" },
  { term: "GS", desc: "先發" },
  { term: "CG", desc: "完投" },
  { term: "SHO", desc: "完封" },
  { term: "勝", desc: "勝投——與其他決定標記各自獨立勾選，非單一下拉選單" },
  { term: "敗", desc: "敗投" },
  { term: "救援成功", desc: "SV" },
  { term: "中繼成功", desc: "HLD" },
  { term: "救援失敗", desc: "BS——同一次出賽仍可能之後再拿到勝投，兩者不互斥" },
  { term: "救援機會", desc: "SVO" },
];

const LINE_SCORE_TERMS: Term[] = [
  { term: "E", desc: "失誤" },
];

const TERM_COLUMNS: TableColumn<Term>[] = [
  { key: "term", header: "縮寫", width: pixel(112) },
  { key: "desc", header: "說明" },
];

const SECTIONS: { title: string; terms: Term[] }[] = [
  { title: "局數表", terms: LINE_SCORE_TERMS },
  { title: "打擊", terms: BATTING_TERMS },
  { title: "投手", terms: PITCHING_TERMS },
];

function TermTable({ terms }: { terms: Term[] }) {
  return <Table data={terms} columns={TERM_COLUMNS} idKey="term" density="compact" />;
}

export function TerminologyDialog() {
  const [open, setOpen] = useState(false);

  return (
    <>
      <Button
        label="術語對照表"
        variant="secondary"
        icon={<BookOpen className="size-4" />}
        onClick={() => setOpen(true)}
      />
      <Dialog isOpen={open} onOpenChange={setOpen} width={672} padding={4}>
        <div className="grid gap-6">
          <DialogHeader title="術語縮寫對照表" onOpenChange={setOpen} />
          {SECTIONS.map(({ title, terms }) => (
            <section key={title} className="grid gap-2">
              <Heading level={3}>{title}</Heading>
              <TermTable terms={terms} />
            </section>
          ))}
        </div>
      </Dialog>
    </>
  );
}
