import { Skeleton } from "@astryxdesign/core/Skeleton";

export function LoadingBlock({ rows = 3 }: { rows?: number }) {
  return (
    <div className="grid gap-2" aria-busy="true" aria-label="載入中">
      {Array.from({ length: rows }).map((_, i) => (
        <Skeleton key={i} height={36} index={i} />
      ))}
    </div>
  );
}
