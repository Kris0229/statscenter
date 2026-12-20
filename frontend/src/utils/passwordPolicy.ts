/** T37: client-side new-password check matching backend `validate_new_password`.
 * Never trims leading/trailing whitespace — passwords are sent and stored as entered. */
export const PASSWORD_MIN_LENGTH = 8;
export const PASSWORD_MAX_BYTES = 72;
export const PASSWORD_HINT = "至少 8 個字元、最多 72 個英數字（中文字約 24 個），不可全為空白。";
export const PASSWORD_TOO_SHORT_MESSAGE = "密碼至少需要 8 個字元。";
export const PASSWORD_TOO_LONG_MESSAGE = "密碼太長，請縮短（最多 72 個英數字，中文字約 24 個）。";
export const PASSWORD_BLANK_MESSAGE = "密碼不可全為空白。";
export const PASSWORD_INVALID_CHAR_MESSAGE = "密碼不能包含無效字元。";

const utf8Encoder = new TextEncoder();

/** Matches Python 3 `str.isspace()` (29 Unicode whitespace code points, excluding U+FEFF)
 * so client-side blank checks agree with backend `not password.strip()`. */
const PYTHON_WHITESPACE = new Set([
  0x0009, 0x000a, 0x000b, 0x000c, 0x000d,
  0x001c, 0x001d, 0x001e, 0x001f, 0x0020,
  0x0085, 0x00a0, 0x1680,
  0x2000, 0x2001, 0x2002, 0x2003, 0x2004, 0x2005, 0x2006, 0x2007, 0x2008, 0x2009, 0x200a,
  0x2028, 0x2029, 0x202f, 0x205f, 0x3000,
]);

export function utf8ByteLength(value: string): number {
  return utf8Encoder.encode(value).length;
}

function isBlank(value: string): boolean {
  for (const ch of value) {
    if (!PYTHON_WHITESPACE.has(ch.codePointAt(0) ?? -1)) return false;
  }
  return true;
}

export function validateNewPassword(password: string): string | null {
  if (!password || isBlank(password)) return PASSWORD_BLANK_MESSAGE;
  if (password.includes("\u0000")) return PASSWORD_INVALID_CHAR_MESSAGE;
  if (Array.from(password).length < PASSWORD_MIN_LENGTH) return PASSWORD_TOO_SHORT_MESSAGE;
  if (utf8ByteLength(password) > PASSWORD_MAX_BYTES) return PASSWORD_TOO_LONG_MESSAGE;
  return null;
}
