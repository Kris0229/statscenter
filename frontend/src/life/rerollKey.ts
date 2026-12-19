// 重擲的 Idempotency-Key（BL06 README）：同一次重擲在網路失敗後重試、甚至重整頁面後重試，
// 都要送同一個鍵，伺服器才會回同一組骰子而不是 409。成功或確定不需要時才丟掉。
const PREFIX = "life.rerollKey.";

function newKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") return crypto.randomUUID();
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
}

export function rerollKeyFor(characterId: number): string {
  const name = PREFIX + characterId;
  const existing = sessionStorage.getItem(name);
  if (existing) return existing;
  const key = newKey();
  sessionStorage.setItem(name, key);
  return key;
}

export function forgetRerollKey(characterId: number): void {
  sessionStorage.removeItem(PREFIX + characterId);
}

export function clearRerollKeys(): void {
  for (let i = sessionStorage.length - 1; i >= 0; i -= 1) {
    const name = sessionStorage.key(i);
    if (name?.startsWith(PREFIX)) sessionStorage.removeItem(name);
  }
}
