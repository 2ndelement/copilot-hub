/**
 * Clipboard utility — works on HTTP (internal network) and HTTPS.
 * Tries modern navigator.clipboard first, falls back to execCommand.
 */
export async function copyText(text) {
  // Modern API (requires HTTPS or localhost)
  if (navigator.clipboard && window.isSecureContext) {
    await navigator.clipboard.writeText(text)
    return
  }
  // Fallback: hidden textarea + execCommand (works over HTTP)
  const el = document.createElement('textarea')
  el.value = text
  el.style.cssText = 'position:fixed;top:-9999px;left:-9999px;opacity:0'
  document.body.appendChild(el)
  el.focus()
  el.select()
  try {
    const ok = document.execCommand('copy')
    if (!ok) throw new Error('execCommand failed')
  } finally {
    document.body.removeChild(el)
  }
}
