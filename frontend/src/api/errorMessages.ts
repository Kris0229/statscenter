import { ApiError, TemporaryAuthError } from "./client";

/** T35: every API error shown on screen goes through here, so users see
 * Chinese instead of the server's English `detail`. Order:
 *   1. the session check could not run (TemporaryAuthError) / server busy — already Chinese;
 *   2. a known English detail (one code, e.g. `conflict`, covers many cases);
 *   3. a detail the server already wrote in Chinese;
 *   4. a Chinese sentence for the code, then for the HTTP status;
 *   5. the caller's fallback, with a generic hint.
 * The English detail itself is never shown. Baseball Life keeps its own
 * conversion (src/life/errors.ts). */

const HAS_CJK = /[㐀-鿿]/;

/** Exact server messages → Chinese. */
const DETAIL_MESSAGES: Record<string, string> = {
  // auth / accounts
  "invalid email or password": "Email 或密碼不正確。",
  "current password is incorrect": "目前密碼不正確。",
  "new password is required": "請輸入新密碼。",
  "password cannot be blank": "密碼不可全為空白。",
  "password cannot contain NUL characters": "密碼不能包含無效字元。",
  "password must be at least 8 characters": "密碼至少需要 8 個字元。",
  "password must be at most 72 bytes": "密碼太長，請縮短（最多 72 個英數字，中文字約 24 個）。",
  "new password must differ from the current password": "新密碼不能與目前密碼相同。",
  "missing X-Requested-With header": "請求缺少必要的標頭，請重新整理頁面後再試。",
  "account has no active league membership": "這個帳號目前沒有有效的聯盟身分，請聯絡聯盟管理員。",
  "no active membership in the requested league": "你在這個聯盟沒有有效的身分。",
  "super_admin has no league scope": "系統管理員不屬於任何聯盟，請從「聯盟管理」選擇要查看的聯盟。",
  "super_admin has no league to switch": "系統管理員沒有可以切換的聯盟。",
  "user has no league scope": "這個帳號沒有所屬的聯盟。",
  "league_id query parameter is required for super_admin": "系統管理員請先從「聯盟管理」選擇要查看的聯盟。",
  "insufficient permissions": "你沒有權限進行這項操作。",
  "a user with that email already exists": "這個 Email 已經有帳號。",
  "a user with that email already exists; invite them by link instead":
    "這個 Email 已經有帳號，請改用邀請連結讓對方加入。",
  "a user with that email already exists; use POST .../admins/promote with their email instead":
    "這個 Email 已經有帳號，請改用「指派現有帳號」。",
  "super_admin cannot be a league admin": "系統管理員不能被指派為聯盟管理員。",
  "super_admin cannot join a league": "系統管理員不能加入聯盟。",
  "this account's membership in this league is inactive": "這個帳號在這個聯盟的身分已停用。",
  "user is already an admin": "這個帳號已經是聯盟管理員。",
  "give exactly one of user_id or email": "請選擇一個帳號，或填寫一個 Email。",
  "no account with that email": "找不到使用這個 Email 的帳號。",
  "user not found in this league": "這個聯盟找不到這個帳號。",
  "user_id not found in this league": "這個聯盟找不到這個帳號。",
  "captain_user_id not found in this league": "這個聯盟找不到這位球隊管理員的帳號。",
  // invitations
  "invitation not found": "找不到這個邀請連結，請確認網址是否正確。",
  "invitation has expired": "這個邀請連結已過期，請聯絡邀請你的人重新產生一個。",
  "invitation is no longer available": "這個邀請連結已經無法使用。",
  "invitation has already been used": "這個邀請已經被使用，無法撤銷。",
  "already a member of this league": "你已經是這個聯盟的成員。",
  "player already has an account": "這位球員已經有帳號。",
  "team already has a captain account": "這支球隊已經有球隊管理員帳號。",
  "must be this team's captain or the league admin": "只有這支球隊的球隊管理員或聯盟管理員可以進行這項操作。",
  // leagues / teams / players / positions
  "a league with that slug already exists": "這個 Slug 已經有聯盟使用，請換一個。",
  "public_enabled cannot be null": "請選擇是否開放公開頁面。",
  "a team with that name already exists in this league": "這個聯盟已經有同名的球隊。",
  "invalid or duplicate player data (number/bats/throws)": "球員資料不正確或背號重複，請檢查背號與打擊／投球習慣。",
  "player and target team must both be active": "球員與目標球隊都必須是在隊狀態。",
  "player is already on this team": "這位球員已經在這支球隊。",
  "not allowed to update this player's photo": "你沒有權限更新這位球員的照片。",
  "a position with that code already exists": "這個守位代碼已經存在。",
  "only custom positions can be deactivated": "只有自訂的守位可以停用。",
  "only custom positions can be edited": "只有自訂的守位可以修改。",
  "invalid season data": "賽季資料不正確，請檢查後再試。",
  "no current season set for this league; pass season_id explicitly": "聯盟目前沒有設定進行中的賽季。",
  // games / score entry
  "game is already final": "這場比賽已經完賽。",
  "game is void": "這場比賽已作廢。",
  "only a final game can be reopened": "只有已完賽的比賽可以重新開放修訂。",
  "reason is required": "請填寫原因。",
  "use POST /games/{id}/finalize to mark a game final": "請用「完賽」按鈕完成比賽。",
  "home_team_id and away_team_id must differ": "主隊與客隊不能是同一隊。",
  "team_id must be the game's home or away team": "球隊必須是這場比賽的主隊或客隊。",
  "mvp_roster_id must belong to one of this game's teams": "MVP 必須是這場比賽兩隊的球員。",
  "invalid game data": "比賽資料不正確，請檢查後再試。",
  "invalid innings data": "逐局比分的資料不正確，請檢查後再儲存。",
  "invalid team totals data": "球隊失誤或殘壘的資料不正確，請檢查後再儲存。",
  "invalid lineup data (duplicate bat_order/sub_index?)": "打序資料不正確，可能有重複的棒次。",
  "invalid batting line data (check constraints failed)": "打擊成績的數字不合理，請檢查後再儲存。",
  "invalid pitching line data (check constraints failed)": "投手成績的數字不合理，請檢查後再儲存。",
  "duplicate ghost_no in this team's lineup": "同一隊的打序中有重複的 Ghost 編號。",
  "each row needs exactly one of number or ghost_no": "每一列需要填背號或 Ghost 其中一項。",
  "report image is only available for a final game": "比賽完賽後才會產生戰報計分板。",
  // media
  "file is required for type=photo": "請選擇要上傳的照片。",
  "file too large": "檔案太大，請換一張較小的照片。",
  "game_id or player_id is required": "缺少比賽或球員資料，請重新整理後再試。",
  "game_id or player_id query param is required": "缺少比賽或球員資料，請重新整理後再試。",
  "only the uploader or an admin can delete this media": "只有上傳者或聯盟管理員可以刪除這則內容。",
  // not found
  "game not found": "找不到這場比賽。",
  "league not found": "找不到這個聯盟。",
  "media not found": "找不到這則照片或影片，可能已被刪除。",
  "player not found": "找不到這位球員。",
  "position not found": "找不到這個守位。",
  "report not found": "找不到這篇報導。",
  "season not found": "找不到這個賽季。",
  "target team not found": "找不到目標球隊。",
  "team not found": "找不到這支球隊。",
  "this league is not approved for the Baseball Life pilot": "這個聯盟沒有列入野球人生試辦。",
};

/** Server messages that carry values. */
const DETAIL_PATTERNS: [RegExp, (m: RegExpMatchArray) => string][] = [
  [
    /^game status '(\w+)' cannot be edited directly/,
    (m) =>
      m[1] === "final"
        ? "這場比賽已完賽，不能直接修改；要修改請先重新開放修訂。"
        : m[1] === "void"
          ? "這場比賽已作廢，不能修改。"
          : "這場比賽目前的狀態不能直接修改。",
  ],
  [/^stale data_version/, () => "資料已被其他人更新，請重新載入最新資料後再試。"],
  [/^no active player with number (\d+) on team/, (m) => `背號 ${m[1]} 在這隊名單上沒有在隊球員。`],
  [
    /^number (\d+) is already used on (?:team '(.+)'|target team)/,
    (m) => `背號 ${m[1]} 在${m[2] ? `「${m[2]}」` : "目標球隊"}已經有人使用，請指定新的背號。`,
  ],
  [/^ghost_no must be >= 1/, () => "Ghost 編號必須是 1 以上。"],
  [/^lineup_id\(s\) not in this game\/team/, () => "打序資料已變更，請重新載入後再試。"],
  [/^position_id \d+ not found/, () => "找不到這個守位，請重新選擇。"],
  [/^unsupported image type/, () => "不支援這種圖片格式，請上傳 JPEG、PNG、GIF 或 WebP。"],
  [/^type must be one of/, () => "內容類型不正確，請重新選擇。"],
  [/^url is required for type=/, () => "請填寫連結網址。"],
  [/^unsupported sort column/, () => "不支援這個排序欄位。"],
  [/^unsupported variant/, () => "不支援這種戰報版本。"],
  [/^unknown timezone/, () => "時區不正確。"],
  [/^\w+ not found$/, () => "找不到這筆資料，可能已被刪除。"],
];

/** One Chinese sentence per error code. */
const CODE_MESSAGES: Record<string, string> = {
  invalid_credentials: "Email 或密碼不正確。",
  invalid_current_password: "目前密碼不正確。",
  password_blank: "密碼不可全為空白。",
  password_invalid_char: "密碼不能包含無效字元。",
  password_too_short: "密碼至少需要 8 個字元。",
  password_too_long: "密碼太長，請縮短（最多 72 個英數字，中文字約 24 個）。",
  password_unchanged: "新密碼不能與目前密碼相同。",
  rate_limited: "嘗試次數太多，請稍後再試。",
  unauthenticated: "登入已過期，請重新登入。",
  invalid_token: "登入已過期，請重新登入。",
  no_active_membership: "這個帳號目前沒有有效的聯盟身分，請聯絡聯盟管理員。",
  already_member: "你已經是這個聯盟的成員。",
  forbidden: "你沒有權限進行這項操作。",
  not_found: "找不到這筆資料，可能已被刪除。",
  conflict: "資料狀態已經變更，請重新整理後再試。",
  invalid_input: "輸入的資料不正確，請檢查後再試。",
  invalid_characters: "輸入內容包含無效字元，請重新輸入。",
};

/** Last resort by HTTP status (e.g. FastAPI's own 422 list has no code). */
const STATUS_MESSAGES: Record<number, string> = {
  401: "登入已過期，請重新登入。",
  403: "你沒有權限進行這項操作。",
  404: "找不到這筆資料，可能已被刪除。",
  409: "資料狀態已經變更，請重新整理後再試。",
  422: "輸入的資料格式不正確，請檢查後再試。",
  429: "嘗試次數太多，請稍後再試。",
};

/** The Chinese message to show for `err`. `fallback` names what failed,
 * e.g. "建立球隊失敗". */
export function apiErrorMessage(err: unknown, fallback: string): string {
  if (!(err instanceof ApiError)) return `${fallback}，請檢查網路連線後再試。`;
  if (err instanceof TemporaryAuthError) return err.message;
  const detail = typeof err.message === "string" ? err.message : "";
  if (err.status === 503 && HAS_CJK.test(detail)) return detail; // server busy: already Chinese
  const known = DETAIL_MESSAGES[detail];
  if (known) return known;
  for (const [pattern, toChinese] of DETAIL_PATTERNS) {
    const m = detail.match(pattern);
    if (m) return toChinese(m);
  }
  if (HAS_CJK.test(detail)) return detail;
  if (err.code && CODE_MESSAGES[err.code]) return CODE_MESSAGES[err.code];
  if (STATUS_MESSAGES[err.status]) return STATUS_MESSAGES[err.status];
  return `${fallback}，請稍後再試。`;
}

/** Excel import error tables: the template's column name for a field key.
 * The roster template has Chinese headers; the schedule template's headers
 * are English, so both the header and its meaning are shown. */
const IMPORT_FIELD_LABELS: Record<string, string> = {
  number: "背號",
  name: "姓名",
  positions: "守位",
  bats_throws: "打投",
  title: "職稱",
  email: "電子郵件",
  phone: "電話",
  match_no: "match_no（場次）",
  date: "date（日期）",
  time: "time（時間）",
  venue: "venue（場地）",
  away_team: "away_team（客隊）",
  home_team: "home_team（主隊）",
};

export function importFieldLabel(field: string): string {
  return IMPORT_FIELD_LABELS[field] ?? field;
}
