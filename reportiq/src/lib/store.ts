import { useEffect, useState } from 'react';

/** useState that persists to localStorage (or sessionStorage for secrets). */
export function usePersistent<T>(key: string, initial: T, storage: 'local' | 'session' = 'local') {
  const store = () => (storage === 'local' ? window.localStorage : window.sessionStorage);
  const [value, setValue] = useState<T>(() => {
    try {
      const raw = store().getItem(key);
      return raw ? (JSON.parse(raw) as T) : initial;
    } catch {
      return initial;
    }
  });
  useEffect(() => {
    try { store().setItem(key, JSON.stringify(value)); } catch { /* quota or private mode */ }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, value]);
  return [value, setValue] as const;
}

export const uid = (p: string) => `${p}_${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
