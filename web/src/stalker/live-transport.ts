// Owner credentials are browser-managed HTTP auth. No gateway URL/key is client configuration.
const errors: Record<string, string> = {
  unauthorized: 'Sign in again to send messages.',
  forbidden: 'Open Stalker from its configured address.',
  tools_enabled: 'Connect a text-only Hermes instance before sending.',
  upstream_auth: 'Hermes rejected its server credentials.',
  incompatible: 'Hermes is missing authenticated session chat or model locking.',
  timeout: 'Hermes timed out. The message may have been received.',
  disconnected: 'Disconnected from Hermes. Check the server and try again.',
  upstream_failed: 'Hermes could not complete this request.',
  bad_response: 'Hermes did not return a verified reply.',
  delivery_unknown: 'Delivery is uncertain. This message was not sent again.',
  busy: 'A message is already being handled. Try again shortly.',
  invalid_request: 'Use a text message of 1–8,192 characters.',
}
async function request(path: string, data?: object) {
  let response: Response
  try {
    response = await fetch('/api/stalker/' + path, {
      method: data ? 'POST' : 'GET', credentials: 'same-origin', cache: 'no-store',
      redirect: 'error', signal: AbortSignal.timeout(305_000),
      ...(data ? {headers: {'Content-Type':'application/json'}, body: JSON.stringify(data)} : {})
    })
  } catch { throw Error(data ? 'Connection lost. Delivery is uncertain.' : errors.disconnected) }
  const body = await response.json().catch(() => null)
  if (!response.ok) throw Error(errors[body?.error] ?? 'Stalker could not complete the request.')
  return body
}
export async function checkBridge() {
  if ((await request('status'))?.ready !== true) throw Error(errors.bad_response)
}
export async function sendText(text: string, requestId: string) {
  const body = await request('messages', {text, requestId})
  if (body?.requestId !== requestId || typeof body.text !== 'string' || !body.text.trim()) throw Error(errors.bad_response)
  return body.text as string
}
