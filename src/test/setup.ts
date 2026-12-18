/**
 * Vitest Node setup: provides an in-memory `window.localStorage` implementation
 * so independent simulator stores initialize cleanly without a browser DOM.
 */

class MemoryStorage implements Storage {
  private readonly store = new Map<string, string>()

  get length(): number {
    return this.store.size
  }

  clear(): void {
    this.store.clear()
  }

  getItem(key: string): string | null {
    return this.store.has(key) ? this.store.get(key)! : null
  }

  key(index: number): string | null {
    return Array.from(this.store.keys())[index] ?? null
  }

  removeItem(key: string): void {
    this.store.delete(key)
  }

  setItem(key: string, value: string): void {
    this.store.set(key, String(value))
  }
}

if (typeof globalThis.window === 'undefined') {
  const storage = new MemoryStorage()
  Object.defineProperty(globalThis, 'window', {
    value: {
      localStorage: storage,
    },
    writable: true,
    configurable: true,
  })
}
