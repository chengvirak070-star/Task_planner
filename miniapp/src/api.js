// Client for the backend API (shapes are in backend/app/schemas.py).
// Every request carries Telegram initData for sign-in (NFR-08).

const BASE = (import.meta.env.VITE_API_URL || '/api').replace(/\/$/, '');

let initData = '';

export function setInitData(raw) {
  initData = raw;
}

export class ApiError extends Error {
  /** status 0 means the network request itself failed. */
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

async function readDetail(res) {
  try {
    const body = await res.json();
    if (typeof body?.detail === 'string') return body.detail;
  } catch {
    // not JSON
  }
  return res.statusText;
}

async function request(method, path, body) {
  const headers = { Authorization: `tma ${initData}` };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  let res;
  try {
    res = await fetch(BASE + path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, 'network');
  }
  if (!res.ok) throw new ApiError(res.status, await readDetail(res));
  return res.status === 204 ? undefined : res.json();
}

export const api = {
  me: () => request('GET', '/me'),

  listTasks: () => request('GET', '/tasks'),
  getTask: (id) => request('GET', `/tasks/${id}`),
  /** body: { title, subject_id, due_at, priority, note, remind_before_min, steps: string[],
   *  import_id?, status? } */
  createTask: (body) => request('POST', '/tasks', body),
  /** patch: any of the create fields (except steps), plus status: 'todo' | 'done' */
  updateTask: (id, patch) => request('PATCH', `/tasks/${id}`, patch),
  deleteTask: (id) => request('DELETE', `/tasks/${id}`),

  addStep: (taskId, text) => request('POST', `/tasks/${taskId}/steps`, { text }),
  /** patch: { text?, done? } */
  updateStep: (id, patch) => request('PATCH', `/steps/${id}`, patch),
  deleteStep: (id) => request('DELETE', `/steps/${id}`),

  /** FR-12 Edit: what ML read from a bot import, to pre-fill Add Task. */
  getImport: (id) => request('GET', `/imports/${id}`),

  listSubjects: () => request('GET', '/subjects'),
  addSubject: (name) => request('POST', '/subjects', { name }),
  deleteSubject: (id) => request('DELETE', `/subjects/${id}`),
};
