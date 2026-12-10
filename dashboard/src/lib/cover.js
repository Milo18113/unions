// Draws the Unions cover (the union's color + white Venn circles, same geometry as Cover.vue)
// and returns it as base64 JPEG, the format Spotify's cover upload expects (max 256 KB).
export function renderCoverJpeg(color, sourceCount, size = 640) {
  const canvas = document.createElement('canvas')
  canvas.width = size
  canvas.height = size
  const ctx = canvas.getContext('2d')
  ctx.fillStyle = color
  ctx.fillRect(0, 0, size, size)

  const glyph = size * 0.45 // the glyph spans 45% of the tile, as in the dashboard
  const offset = (size - glyph) / 2
  const k = glyph / 48 // the glyph is drawn on a 48-unit grid
  const circles = sourceCount >= 3
    ? [[18, 19, 10], [30, 19, 10], [24, 30, 10]]
    : [[18, 24, 11], [30, 24, 11]]
  ctx.strokeStyle = '#ffffff'
  ctx.lineWidth = 2.5 * k
  for (const [x, y, r] of circles) {
    ctx.beginPath()
    ctx.arc(offset + x * k, offset + y * k, r * k, 0, Math.PI * 2)
    ctx.stroke()
  }

  for (const quality of [0.92, 0.85, 0.75, 0.6]) {
    const b64 = canvas.toDataURL('image/jpeg', quality).split(',')[1]
    if (b64.length <= 250_000) return b64
  }
  return canvas.toDataURL('image/jpeg', 0.5).split(',')[1]
}
