// Current value of a theme colour variable (src/index.css) as rgb(); the
// fallback is used outside the browser. Lets canvas and framer-motion code
// follow the colour-safe palette.
export function themeColor(name, fallback) {
  if (typeof document === 'undefined') return fallback
  const value = getComputedStyle(document.documentElement).getPropertyValue(`--hco-${name}`).trim()
  return value ? `rgb(${value.split(/\s+/).join(', ')})` : fallback
}
