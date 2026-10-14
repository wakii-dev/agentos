import { type APIRequestContext } from '@playwright/test';

export class AuthApi {
  constructor(private request: APIRequestContext) {}
  async login(username: string, password: string) {
    const r = await this.request.post('/api/auth/login', { data: { username, password } });
    return { response: r, data: r.ok() ? await r.json() : null };
  }
  async me() {
    return this.request.get('/api/auth/me');
  }
}

export class WorkflowsApi {
  constructor(private request: APIRequestContext) {}
  async list() { return this.request.get('/api/workflows'); }
  async get(id: string) { return this.request.get(`/api/workflows/${id}`); }
  async create(data: Record<string, any>) { return this.request.post('/api/workflows', { data }); }
  async update(id: string, data: Record<string, any>) { return this.request.put(`/api/workflows/${id}`, { data }); }
  async delete(id: string) { return this.request.delete(`/api/workflows/${id}`); }
}

export class RunsApi {
  constructor(private request: APIRequestContext) {}
  async list() { return this.request.get('/api/runs'); }
  async get(id: string) { return this.request.get(`/api/runs/${id}`); }
  async create(data: Record<string, any>) { return this.request.post('/api/runs', { data }); }
  async cancel(id: string) { return this.request.post(`/api/runs/${id}/cancel`); }
  async artifacts(id: string) { return this.request.get(`/api/runs/${id}/artifacts`); }
}

export class ApprovalsApi {
  constructor(private request: APIRequestContext) {}
  async list() { return this.request.get('/api/approvals'); }
  async decide(id: string, decision: 'approve' | 'reject', comment?: string) {
    return this.request.post(`/api/approvals/${id}/decide`, { data: { decision, comment } });
  }
}

export class UploadsApi {
  constructor(private request: APIRequestContext) {}
  async upload(file: Buffer, filename: string) {
    return this.request.post('/api/uploads', {
      multipart: { file: { name: filename, mimeType: 'application/octet-stream', buffer: file } },
    });
  }
}
