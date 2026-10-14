import { test, expect } from '../fixtures/api-test.fixture';

test.describe('File Upload API contracts', () => {
  const csvBuffer = Buffer.from('col1,col2\nval1,val2\n');

  test('POST /api/uploads accepts multipart file', async ({ apiContext }) => {
    const res = await apiContext.post('/api/uploads', {
      multipart: {
        file: { name: 'test.csv', mimeType: 'text/csv', buffer: csvBuffer },
      },
    });
    expect(res.ok(), `upload failed: ${res.status()}`).toBeTruthy();
    const body = await res.json();
    const hasFileInfo = body.filename || body.name || body.path || body.size !== undefined || body.id;
    expect(hasFileInfo).toBeTruthy();
  });

  test('uploaded artifact is downloadable', async ({ apiContext }) => {
    const upload = await apiContext.post('/api/uploads', {
      multipart: {
        file: { name: 'test.csv', mimeType: 'text/csv', buffer: csvBuffer },
      },
    });
    test.skip(!upload.ok(), 'Upload not available');
    const body = await upload.json();
    const artifactId = body.id ?? body.artifact_id;
    test.skip(!artifactId, 'No artifact id returned');

    const res = await apiContext.get(`/api/artifacts/${artifactId}/download`);
    expect(res.ok()).toBeTruthy();
  });
});
