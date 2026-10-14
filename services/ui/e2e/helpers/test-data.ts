import { randomUUID } from 'node:crypto';

export function uniqueName(prefix: string) {
  return `${prefix}-${randomUUID().slice(0, 8)}`;
}

export function testCsvBuffer() {
  return Buffer.from('col1,col2\nval1,val2\nval3,val4\n');
}
