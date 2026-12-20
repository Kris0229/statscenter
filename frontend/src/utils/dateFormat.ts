/** T42: Unified YYYY-MM-DD and YYYY-MM-DD HH:MM date formatting across the app. */

const DATE_ONLY_RE = /^(\d{4})-(\d{1,2})-(\d{1,2})$/;

function partsMap(
  date: Date,
  options: Intl.DateTimeFormatOptions,
): Record<string, string> {
  const parts = new Intl.DateTimeFormat("en-US", options).formatToParts(date);
  const out: Record<string, string> = {};
  for (const part of parts) {
    if (part.type !== "literal") out[part.type] = part.value;
  }
  return out;
}

/** Format a YYYY-MM-DD string, ISO timestamp, epoch ms, or Date as YYYY-MM-DD.
 * Pure date strings are validated against the Gregorian calendar and formatted
 * directly so they are never shifted by timezone. Invalid inputs return "—",
 * matching formatDateTime. */
export function formatDate(
  value: string | Date | number | null | undefined,
  timeZone?: string,
): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "string") {
    const trimmed = value.trim();
    const m = DATE_ONLY_RE.exec(trimmed);
    if (m) {
      const year = Number(m[1]);
      const month = Number(m[2]);
      const day = Number(m[3]);
      if (month < 1 || month > 12 || day < 1 || day > 31) return "—";
      const check = new Date(Date.UTC(year, month - 1, day));
      if (
        check.getUTCFullYear() !== year ||
        check.getUTCMonth() !== month - 1 ||
        check.getUTCDate() !== day
      ) {
        return "—";
      }
      return `${m[1]}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
    }
  }
  const d = value instanceof Date ? value : new Date(value);
  if (!Number.isFinite(d.getTime())) return "—";
  const p = partsMap(d, {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
  return `${p.year}-${p.month}-${p.day}`;
}

/** Format an ISO timestamp, epoch ms, or Date as YYYY-MM-DD HH:MM (24h). */
export function formatDateTime(
  value: string | Date | number | null | undefined,
  timeZone?: string,
): string {
  if (value === null || value === undefined || value === "") return "—";
  const d = value instanceof Date ? value : new Date(value);
  if (!Number.isFinite(d.getTime())) return "—";
  const p = partsMap(d, {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
  const hour = p.hour === "24" ? "00" : p.hour;
  return `${p.year}-${p.month}-${p.day} ${hour}:${p.minute}`;
}

export function formatTaipeiDate(value: string | Date | number | null | undefined): string {
  return formatDate(value, "Asia/Taipei");
}

export function formatTaipeiDateTime(value: string | Date | number | null | undefined): string {
  return formatDateTime(value, "Asia/Taipei");
}
