import "@testing-library/jest-dom";
import { toHaveNoViolations } from "jest-axe";

expect.extend(toHaveNoViolations);

// Polyfill localStorage for jsdom (some environments don't provide it)
if (typeof window !== 'undefined' && !window.localStorage) {
  const store: Record<string, string> = {};
  Object.defineProperty(window, 'localStorage', {
    configurable: true,
    value: {
      getItem: (k: string) => store[k] ?? null,
      setItem: (k: string, v: string) => { store[k] = v; },
      removeItem: (k: string) => { delete store[k]; },
      clear: () => { Object.keys(store).forEach(k => delete store[k]); },
      get length() { return Object.keys(store).length; },
      key: (i: number) => Object.keys(store)[i] ?? null,
    },
  });
}

// Polyfill ResizeObserver for jsdom (needed by cmdk + @xyflow/react)
global.ResizeObserver = class ResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
};

// Polyfill scrollIntoView for jsdom (needed by cmdk)
Element.prototype.scrollIntoView = function () {};

// Polyfill Pointer Capture APIs for jsdom (needed by @radix-ui Select/Dropdown —
// they call target.hasPointerCapture()/setPointerCapture() on pointer events,
// which jsdom doesn't implement). Without these, interacting with a Radix Select
// in a test throws "hasPointerCapture is not a function".
if (!Element.prototype.hasPointerCapture) {
  Element.prototype.hasPointerCapture = function () { return false; };
}
if (!Element.prototype.setPointerCapture) {
  Element.prototype.setPointerCapture = function () {};
}
if (!Element.prototype.releasePointerCapture) {
  Element.prototype.releasePointerCapture = function () {};
}

// Polyfill window.matchMedia for jsdom (needed by Sonner Toaster theme
// detection — `next-themes` + Sonner read `prefers-color-scheme`).
if (typeof window !== 'undefined' && !window.matchMedia) {
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    value: (query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
      dispatchEvent: () => false,
    }),
  });
}

// Polyfill DOMRect for @xyflow/react node measurement under jsdom.
if (typeof window !== 'undefined' && !(window as unknown as { DOMRect?: unknown }).DOMRect) {
  (window as unknown as { DOMRect: unknown }).DOMRect = class DOMRect {
    bottom = 0; height = 0; left = 0; right = 0; top = 0; width = 0; x = 0; y = 0;
    toJSON() { return this; }
  };
}
