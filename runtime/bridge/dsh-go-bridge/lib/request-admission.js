/** Shared admission adapter for the 0.2.2 Connection and alpha.2 WebServer APIs.
 * Authentication and Host/Origin policy remain owned by the engine.
 */
const rejectionStatus = status => Number.isInteger(status) && status >= 400 && status <= 599;

export function requestRejection(ctx, req, response, transport = 'http') {
  let cleanup = () => {};
  try {
    const connection = ctx.get('connection');
    if (connection === undefined) return 503;
    if (typeof connection.requestRejection === 'function') {
      const status = connection.requestRejection(req);
      return status === undefined || rejectionStatus(status) ? status : 503;
    }
    const webServer = ctx.webServer;
    if (typeof webServer?.authorize !== 'function') return 503;
    if (!req || !req.headers || typeof req.headers !== 'object' || Array.isArray(req.headers) ||
        typeof req.method !== 'string' || (req.url !== undefined && typeof req.url !== 'string') ||
        !req.socket || typeof req.socket !== 'object' || typeof req.once !== 'function' || typeof req.off !== 'function' ||
        typeof response?.once !== 'function' || typeof response.off !== 'function' ||
        !['http', 'upgrade'].includes(transport)) return 503;
    const url = new URL(req.url ?? '/', 'http://x');
    const controller = new AbortController();
    cleanup = () => {
      req.off('aborted', onClose);
      response.off('close', onClose);
      response.off('finish', cleanup);
    };
    const onClose = () => { controller.abort(); cleanup(); };
    req.once('aborted', onClose);
    response.once('close', onClose);
    response.once('finish', cleanup);
    if (req.aborted || req.socket.destroyed || response.destroyed) {
      onClose();
      return 503;
    }
    const admission = webServer.authorize({
      headers: req.headers, method: req.method, url, transport,
      socket: req.socket, signal: controller.signal,
    }, 'required');
    // authorize is synchronous. An asynchronous replacement is not admission.
    if (admission instanceof Promise) void admission.catch(() => {});
    if (admission?.kind === 'deny' && rejectionStatus(admission.status)) {
      cleanup();
      return admission.status;
    }
    if (admission?.kind !== 'allow' || !(admission.peer?.signal instanceof AbortSignal)) {
      cleanup();
      return 503;
    }
    if (admission.peer.signal.aborted || controller.signal.aborted) {
      cleanup();
      return 401;
    }
    // Keep the request signal live only until the HTTP response / upgrade closes.
    return undefined;
  } catch {
    cleanup();
    return 503;
  }
}
