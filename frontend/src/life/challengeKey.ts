// 選擇挑戰的 Idempotency-Key（BL13b；生命週期照 BL07 的重擲鍵）：
// - 網路失敗或 5xx：保留同一個鍵，重試時重送同一個鍵，伺服器會回原筆而不是新增第二筆；
// - 成功或 4xx（已有結論）：丟掉鍵。
// 鍵綁定「送出的目標」：改成別的目標時，舊交易已經先重新讀取確認過，換一個新鍵，
// 避免同一個鍵送出不同內容（伺服器會回 409 idempotency_conflict）。
// 放在 sessionStorage，重整頁面後重試也是同一個鍵；登出、換帳號、切換聯盟時由 clearLifeData 清掉。
const PREFIX = "life.challengeKey.";

interface Stored {
  key: string;
  target: string | null;
}

function newKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") return crypto.randomUUID();
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
}

function read(characterId: number): Stored | null {
  try {
    const raw = sessionStorage.getItem(PREFIX + characterId);
    return raw ? (JSON.parse(raw) as Stored) : null;
  } catch {
    return null;
  }
}

export function challengeKeyFor(characterId: number, target: string | null): string {
  const existing = read(characterId);
  if (existing && existing.target === target) return existing.key;
  const key = newKey();
  sessionStorage.setItem(PREFIX + characterId, JSON.stringify({ key, target }));
  return key;
}

/** 有沒有一筆「送出後沒有得到結論」的選擇（網路失敗或 5xx 後保留的鍵）。 */
export function pendingChallengeTarget(characterId: number): { target: string | null } | null {
  const existing = read(characterId);
  return existing ? { target: existing.target } : null;
}

export function forgetChallengeKey(characterId: number): void {
  sessionStorage.removeItem(PREFIX + characterId);
}

export function clearChallengeKeys(): void {
  for (let i = sessionStorage.length - 1; i >= 0; i -= 1) {
    const name = sessionStorage.key(i);
    if (name?.startsWith(PREFIX)) sessionStorage.removeItem(name);
  }
}
