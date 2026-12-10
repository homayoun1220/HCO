import { cardFamilies, cardLines } from './results'

const W = 1080
const H = 1080

// Draws the shareable results card (1080x1080 PNG) and returns a Blob.
export async function renderCard(results, t) {
  const canvas = document.createElement('canvas')
  canvas.width = W
  canvas.height = H
  const ctx = canvas.getContext('2d')
  ctx.fillStyle = '#0f0f13'
  ctx.fillRect(0, 0, W, H)
  ctx.fillStyle = '#00d4aa'
  ctx.fillRect(0, 0, W, 14)

  const [title, score, ...rest] = cardLines(results, t)
  ctx.fillStyle = '#ffffff'
  ctx.font = 'bold 64px Inter, system-ui, sans-serif'
  ctx.fillText(title, 72, 150, W - 144)
  ctx.font = '600 44px Inter, system-ui, sans-serif'
  ctx.fillStyle = '#00d4aa'
  ctx.fillText(score, 72, 240, W - 144)
  ctx.font = '36px Inter, system-ui, sans-serif'
  ctx.fillStyle = '#c8c8d4'
  rest.forEach((line, i) => ctx.fillText(line, 72, 310 + i * 52, W - 144))

  const fams = cardFamilies(results, t).slice(0, 6)
  const top = 450
  const rowH = 86
  const maxTau = Math.max(1, ...fams.flatMap((f) => [f.you ?? 0, f.ai ?? 0]))
  fams.forEach((f, i) => {
    const y = top + i * rowH
    ctx.fillStyle = '#ffffff'
    ctx.font = '32px Inter, system-ui, sans-serif'
    ctx.fillText(f.name, 72, y + 30, 380)
    const x0 = 470
    const span = W - x0 - 300
    ctx.fillStyle = '#00d4aa'
    ctx.fillRect(x0, y + 6, ((f.you ?? 0) / maxTau) * span, 26)
    if (f.ai != null) {
      ctx.fillStyle = '#ff8a65'
      ctx.fillRect(x0, y + 40, (f.ai / maxTau) * span, 18)
    }
    ctx.fillStyle = '#c8c8d4'
    ctx.font = '28px Inter, system-ui, sans-serif'
    ctx.textAlign = 'right'
    ctx.fillText(`τh ${f.you ?? '–'}${f.ai != null ? ` · AI ${f.ai}` : ''}`, W - 72, y + 30)
    ctx.textAlign = 'left'
  })

  ctx.font = '28px Inter, system-ui, sans-serif'
  ctx.fillStyle = '#00d4aa'
  ctx.fillText('■ ' + t('selftest.results.you').replace(' τh', ''), 72, H - 70)
  ctx.fillStyle = '#ff8a65'
  ctx.fillText('■ AI', 260, H - 70)
  ctx.fillStyle = '#8a8a99'
  ctx.textAlign = 'right'
  ctx.fillText(`${t('selftest.results.cardFooter')} · ${window.location.host}/test`, W - 72, H - 70)

  return new Promise((resolve) => canvas.toBlob(resolve, 'image/png'))
}

export async function shareCard(results, t) {
  const blob = await renderCard(results, t)
  const file = new File([blob], 'human-vs-ai.png', { type: 'image/png' })
  if (navigator.canShare?.({ files: [file] })) {
    try {
      await navigator.share({ files: [file], title: t('selftest.results.cardTitle') })
      return 'shared'
    } catch {
      // user cancelled: fall back to download
    }
  }
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = 'human-vs-ai.png'
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 2000)
  return 'downloaded'
}
