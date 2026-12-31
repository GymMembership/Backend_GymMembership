// Usage (in a <script type="module">):
//   import { api, login } from "./api.js";
//   await login(email, password);
//   const { items } = await api("/classes");
const BASE = "/api/v1"; // same origin through Nginx
let token = null;       // kept in memory only; the refresh cookie survives reloads
let refreshing = null;

function send(path, { method = "GET", body } = {}) {
  const headers = {};
  if (body) headers["Content-Type"] = "application/json";
  if (token) headers.Authorization = `Bearer ${token}`;
  return fetch(BASE + path, { method, headers, credentials: "include",
                              body: body && JSON.stringify(body) });
}

async function read(res) {
  const data = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) {
    throw Object.assign(new Error(data?.error?.message ?? "Request failed"),
                        { status: res.status, ...data?.error });
  }
  return data;
}

export function refresh() {
  // One shared request: refresh tokens rotate, so parallel calls would fail
  refreshing ??= send("/auth/refresh", { method: "POST" })
    .then(read)
    .then((d) => { token = d.access_token; return d.user; })
    .finally(() => { refreshing = null; });
  return refreshing;
}

export async function api(path, options) {
  let res = await send(path, options);
  if (res.status === 401 && !path.startsWith("/auth/log")) {
    try { await refresh(); res = await send(path, options); } catch { token = null; }
  }
  return read(res);
}

async function start(path, body) {
  const data = await read(await send(path, { method: "POST", body }));
  token = data.access_token;
  return data.user;
}
export const login = (email, password) => start("/auth/login", { email, password });
export const register = (details) => start("/auth/register", details);
export async function logout() {
  await read(await send("/auth/logout", { method: "POST" }));
  token = null;
}
