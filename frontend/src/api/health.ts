/** Resolves when the backend answers its health check, rejects otherwise. */
export async function checkHealth(): Promise<void> {
  const response = await fetch('/health', { signal: AbortSignal.timeout(5000) })
  const body: unknown = response.ok ? await response.json() : null

  if (typeof body !== 'object' || body === null || !('status' in body) || body.status !== 'ok') {
    throw new Error('Backend health check failed')
  }
}
