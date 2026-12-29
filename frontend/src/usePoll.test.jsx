import { describe, it, expect } from 'vitest';
import { renderHook, act } from '@testing-library/react';
import { usePoll } from './usePoll';

describe('usePoll', () => {
  it('exposes data once the loader resolves', async () => {
    const { result } = renderHook(() => usePoll(async () => ({ value: 7 }), 5000));
    await act(async () => {}); // flush the initial run
    expect(result.current.data).toEqual({ value: 7 });
    expect(result.current.error).toBeNull();
  });

  it('surfaces loader failures as error without wiping context', async () => {
    const { result } = renderHook(() => usePoll(async () => { throw new Error('engine down'); }, 5000));
    await act(async () => {});
    expect(result.current.data).toBeNull();
    expect(result.current.error).toBe('engine down');
  });
});
