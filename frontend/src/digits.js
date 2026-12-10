// Persian (۰-۹) and Arabic-Indic (٠-٩) digits to ASCII, and the Persian
// minus/decimal signs, so answers typed on a Persian keyboard verify.
export function toAsciiDigits(text) {
  return String(text ?? '')
    .replace(/[۰-۹]/g, (d) => String(d.charCodeAt(0) - 0x06f0))
    .replace(/[٠-٩]/g, (d) => String(d.charCodeAt(0) - 0x0660))
    .replace(/[−‐–]/g, '-')
    .replace(/٫/g, '.')
}
