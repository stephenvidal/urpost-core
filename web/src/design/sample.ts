/** A stand-in photo for the template gallery: warm dusk light behind a smooth, well-proportioned head-and-shoulders
 *  silhouette. It is only ever drawn in the gallery, never saved into a design. */
import type { Images } from './doc'

export const SAMPLE_ID = -1

/** The figure as one closed outline in head units: x is across (0 = the middle), y is down (0 = the eye line).
 *  A narrow oval head, a short neck that flares into sloping shoulders, and a body that runs off the bottom. */
function figure(x: CanvasRenderingContext2D) {
  x.beginPath()
  // head, from the crown anticlockwise (same winding as the shoulders, so the two merge instead of cancelling): a slightly narrower jaw than cranium
  x.moveTo(0, -1.32)
  x.bezierCurveTo(-0.58, -1.32, -0.86, -0.92, -0.84, -0.4)
  x.bezierCurveTo(-0.83, -0.12, -0.8, 0.12, -0.7, 0.34)
  x.bezierCurveTo(-0.58, 0.62, -0.34, 0.88, 0, 0.88)
  x.bezierCurveTo(0.34, 0.88, 0.58, 0.62, 0.7, 0.34)
  x.bezierCurveTo(0.8, 0.12, 0.83, -0.12, 0.84, -0.4)
  x.bezierCurveTo(0.86, -0.92, 0.58, -1.32, 0, -1.32)
  x.closePath()
  // neck and shoulders, joined to the head
  x.moveTo(-0.3, 0.6)
  x.lineTo(-0.34, 1.12)
  x.bezierCurveTo(-0.34, 1.32, -0.9, 1.34, -1.55, 1.58)
  x.bezierCurveTo(-2.15, 1.8, -2.5, 2.3, -2.62, 3.3)
  x.lineTo(-2.62, 6)
  x.lineTo(2.62, 6)
  x.lineTo(2.62, 3.3)
  x.bezierCurveTo(2.5, 2.3, 2.15, 1.8, 1.55, 1.58)
  x.bezierCurveTo(0.9, 1.34, 0.34, 1.32, 0.34, 1.12)
  x.lineTo(0.3, 0.6)
  x.closePath()
}

/** Draws the figure with its eye line at (cx, cy); `unit` is the head's half-width in pixels. */
export function drawFigure(x: CanvasRenderingContext2D, cx: number, cy: number, unit: number) {
  x.save()
  x.translate(cx, cy); x.scale(unit, unit)
  figure(x)
  const body = x.createLinearGradient(0, -1.3, 0, 4)
  body.addColorStop(0, '#2c211d'); body.addColorStop(1, '#171210')
  x.fillStyle = body; x.fill()
  // warm light from the right, fading across the figure (a fill, so the head and shoulders read as one shape)
  x.clip()
  const rim = x.createLinearGradient(-1.2, 0, 2.4, 0)
  rim.addColorStop(0, 'rgba(255, 214, 160, 0)'); rim.addColorStop(0.7, 'rgba(255, 214, 160, 0.06)'); rim.addColorStop(1, 'rgba(255, 214, 160, 0.22)')
  x.fillStyle = rim; x.fillRect(-3, -2, 6, 9)
  x.restore()
}

let sample: Images | null = null
export function sampleImages(): Images {
  if (sample) return sample
  const c = document.createElement('canvas'); c.width = c.height = 800
  const x = c.getContext('2d')!
  const g = x.createLinearGradient(0, 0, 800, 800)
  g.addColorStop(0, '#c99a62'); g.addColorStop(0.5, '#6d8ca8'); g.addColorStop(1, '#2d4b3c')
  x.fillStyle = g; x.fillRect(0, 0, 800, 800)
  const glow = x.createRadialGradient(560, 330, 20, 560, 330, 380)
  glow.addColorStop(0, 'rgba(255, 226, 180, 0.55)'); glow.addColorStop(1, 'rgba(255, 226, 180, 0)')
  x.fillStyle = glow; x.fillRect(0, 0, 800, 800)
  drawFigure(x, 560, 360, 72)
  const img = new Image(); img.src = c.toDataURL()
  return (sample = new Map([[SAMPLE_ID, img]]))
}
