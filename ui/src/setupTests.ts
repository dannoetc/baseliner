import '@testing-library/jest-dom'

// Mantine reads color scheme from matchMedia; provide a minimal stub for tests.
window.matchMedia =
  window.matchMedia ||
  (() =>
    ({
      matches: false,
      media: '',
      onchange: null,
      addListener: () => {},
      removeListener: () => {},
      addEventListener: () => {},
      removeEventListener: () => {},
      dispatchEvent: () => false
    }) as MediaQueryList)

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}

// Mantine ScrollArea relies on ResizeObserver.
// eslint-disable-next-line @typescript-eslint/ban-ts-comment
// @ts-ignore
window.ResizeObserver = window.ResizeObserver || ResizeObserverStub
