import http from 'http';
import { WebSocketServer } from 'ws';

const server = http.createServer((req, res) => {
  res.writeHead(200, { 'content-type': 'application/json' });
  res.end(JSON.stringify({ ok: true, message: "mock orca remote server running" }));
});

const wss = new WebSocketServer({ server });
wss.on('connection', (ws) => {
  ws.on('message', (message) => {
    try {
      const data = JSON.parse(message.toString());
      if (data.method === 'status.get' || data.method === 'agent.list' || data.method === 'repo.list') {
        ws.send(JSON.stringify({
          id: data.id,
          ok: true,
          result: data.method === 'agent.list' ? { agents: [
            { orcaSessionId: "mock-sess-1", kind: "chat", agent: "claude", state: "working", workspace: "mock-repo", title: "Mock Bot", updatedAt: Date.now() }
          ] } : data.method === 'repo.list' ? { repos: [
            { id: "mock-repo-1", name: "mock-repo", path: "/workspace/mock-repo", gitRemoteIdentity: { remoteUrl: "https://github.com/mock/repo" } }
          ] } : { running: true, version: "1.4.324" }
        }));
      }
    } catch {
      // ignore
    }
  });
});

server.listen(6768, '127.0.0.1', () => {
  console.log('Mock remote Orca server running on 127.0.0.1:6768');
});
