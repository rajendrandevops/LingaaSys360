export type ParsedApiError = {
  code?: string;
  message?: string;
  details?: unknown;
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

/** Read the supported envelope plus FastAPI's standard HTTPException detail shape. */
export function parseApiError(body: unknown): ParsedApiError | null {
  if (!isRecord(body)) return null;
  const candidate = isRecord(body.error)
    ? body.error
    : isRecord(body.detail)
      ? body.detail
      : null;
  if (candidate) {
    return {
      code: typeof candidate.code === 'string' ? candidate.code : undefined,
      message:
        typeof candidate.message === 'string' ? candidate.message : undefined,
      details: candidate.details,
    };
  }
  if (typeof body.detail === 'string')
    return { code: 'http_error', message: body.detail };
  return null;
}

/** Safe, actionable fallback when a proxy or server omits the API error envelope. */
export function fallbackApiErrorMessage(status: number, code?: string) {
  if (code === 'fresh_mfa_required')
    return 'Recent MFA verification has expired. Sign in and complete MFA again before repeating this security action.';
  if (code === 'fresh_authentication_required')
    return 'Recent authentication has expired. Sign in again before repeating this security action.';
  if (code === 'super_admin_required')
    return 'A Super Admin account is required for this endpoint action.';
  if (code === 'agent_credential_unavailable')
    return 'This endpoint has no active Agent credential and cannot receive a removal authorization.';
  if (code === 'authorization_not_active')
    return 'This authorization is expired, revoked, or already used. Refresh the endpoint status before retrying.';
  if (status === 401)
    return 'Your session is invalid or expired. Sign in again, then retry the action.';
  if (status === 403)
    return 'You do not have permission for this action, or a required recent MFA check was not satisfied.';
  if (status === 404)
    return 'The endpoint or authorization is no longer available in your current access scope.';
  if (status === 409)
    return 'The endpoint state changed or the authorization is no longer active. Refresh and try again.';
  if (status === 422)
    return 'The request did not pass validation. Review the selected endpoint and try again.';
  if (status === 429)
    return 'Too many attempts were made. Wait briefly before trying again.';
  if (status === 503 || status === 502 || status === 504)
    return 'The service is temporarily unavailable. Please try again shortly.';
  if (status >= 500)
    return 'The server could not complete this request. Try again; if it continues, contact your administrator with the time of the error.';
  return `The request failed (HTTP ${status}). If this continues, contact your administrator.`;
}
