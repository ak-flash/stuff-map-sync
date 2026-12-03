import type { Conflict, Mutation, Snapshot } from "./inventory";

export type Reply = { applied: number; skipped: number; accepted: Record<string, number>; conflicts: Conflict[] };
export type ArchiveResult = { restored: string; rollback: string };
export class ApiError extends Error {
  constructor(readonly status: number, message: string) { super(message); }
}

export async function api(path: string, token: string, body?: object | FormData, snapshot?: Snapshot) {
  const headers: Record<string,string> = { Authorization:`Bearer ${token}` };
  if (snapshot) Object.assign(headers, {
    "X-StuffMap-Protocol": "1", "X-StuffMap-Database": snapshot.database_id, "X-StuffMap-Generation": snapshot.generation,
  });
  if (body && !(body instanceof FormData)) headers["Content-Type"] = "application/json";
  const response = await fetch(`/api/v1${path}`, {
    headers, method: body === undefined ? "GET" : "POST", redirect: "error", cache: "no-store",
    body: body === undefined || body instanceof FormData ? body : JSON.stringify(body),
  });
  if (!response.ok) throw new ApiError(response.status,(await response.json().catch(() => ({}))).detail ?? `HTTP ${response.status}`);
  return response;
}

export async function readSnapshot(token: string): Promise<Snapshot> {
  const data: Snapshot = await (await api("/snapshot?include_deleted=true",token)).json();
  if (data.protocol_version !== 1) throw new ApiError(426,"Incompatible sync service");
  return data;
}

export async function postChanges(token: string, snapshot: Snapshot, device_id: string, changes: Mutation[], atomic: boolean): Promise<Reply> {
  return (await api("/sync/push", token, { device_id, changes, atomic }, snapshot)).json();
}

export async function purgeTrash(token: string, body: { rows?: { table: string; id: string }[]; all?: boolean }): Promise<{ removed: number }> {
  return (await api("/trash/purge", token, body)).json();
}
