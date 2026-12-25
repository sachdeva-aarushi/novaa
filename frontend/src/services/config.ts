/**
 * frontend/src/services/config.ts
 *
 * Single authoritative API & WebSocket base URL resolver for the NOVA frontend.
 * Prevents hardcoded localhost or relative URLs from failing in cross-origin production.
 */

export const API_BASE_URL: string =
  (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/+$/, '') ||
  'http://localhost:8000'

export function apiUrl(path: string): string {
  const normalized = path.startsWith('/') ? path : `/${path}`
  return `${API_BASE_URL}${normalized}`
}
