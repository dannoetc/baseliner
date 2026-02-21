/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_CONTROL_API_BASE_URL?: string
  readonly VITE_CONTROL_API_ENABLED?: string
  readonly VITE_CONTROL_API_TOKENS?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}

declare global {
  const __CONTROL_UI_VERSION__: string
}

export {}
