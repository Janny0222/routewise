/** Every failed API call surfaces as an ApiError mirroring the backend envelope:
 *  {"error": {"code", "message", "details", "request_id"}}. */
export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details: Record<string, unknown>
  readonly requestId: string | null

  constructor(
    status: number,
    code: string,
    message: string,
    details: Record<string, unknown> = {},
    requestId: string | null = null,
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
    this.requestId = requestId
  }
}

export function isApiError(value: unknown): value is ApiError {
  return value instanceof ApiError
}

type ValidationItem = { loc?: unknown[]; msg?: string }

/** Map a 422 VALIDATION_ERROR to `{ field: message }` using the last `loc` segment. */
export function toFieldErrors(error: ApiError): Record<string, string> {
  const items = (error.details.errors as ValidationItem[] | undefined) ?? []
  const out: Record<string, string> = {}
  for (const item of items) {
    const field = item.loc?.at(-1)
    if (typeof field === 'string' && item.msg && !(field in out)) {
      out[field] = item.msg.replace(/^Value error, /, '')
    }
  }
  return out
}

/** A user-facing message for any thrown value. */
export function errorMessage(error: unknown): string {
  if (isApiError(error)) return error.message
  return 'Something went wrong. Try again.'
}
