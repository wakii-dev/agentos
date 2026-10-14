import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { CardTitle } from './card';

describe('CardTitle', () => {
  it('provides a native level-three heading by default', () => {
    render(<CardTitle>Summary</CardTitle>);
    expect(screen.getByRole('heading', { level: 3, name: 'Summary' })).toBeInTheDocument();
  });
});
