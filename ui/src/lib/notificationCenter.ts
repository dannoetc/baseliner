export type AppNotificationLevel = "info" | "success" | "warning" | "error";

export type AppNotification = {
  id: string;
  title: string;
  message: string;
  level: AppNotificationLevel;
  createdAt: string;
  readAt?: string | null;
};

const STORAGE_KEY = "baseliner.app.notifications.v1";
const CHANGE_EVENT = "baseliner:notifications:changed";
const MAX_ITEMS = 60;

function nowIso(): string {
  return new Date().toISOString();
}

function readRaw(): AppNotification[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw) as AppNotification[];
    if (!Array.isArray(parsed)) return [];
    return parsed.filter((item) => item && typeof item.id === "string");
  } catch {
    return [];
  }
}

function writeRaw(items: AppNotification[]): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(STORAGE_KEY, JSON.stringify(items.slice(0, MAX_ITEMS)));
  window.dispatchEvent(new CustomEvent(CHANGE_EVENT));
}

export function listAppNotifications(): AppNotification[] {
  return readRaw().sort((a, b) => {
    const ta = new Date(a.createdAt).getTime();
    const tb = new Date(b.createdAt).getTime();
    return tb - ta;
  });
}

export function pushAppNotification(input: {
  title: string;
  message: string;
  level?: AppNotificationLevel;
}): AppNotification {
  const item: AppNotification = {
    id: `note-${Date.now()}-${Math.random().toString(16).slice(2, 8)}`,
    title: input.title,
    message: input.message,
    level: input.level ?? "info",
    createdAt: nowIso(),
    readAt: null,
  };
  const next = [item, ...readRaw()];
  writeRaw(next);
  return item;
}

export function markAllNotificationsRead(): void {
  const now = nowIso();
  const next = readRaw().map((item) => ({ ...item, readAt: item.readAt ?? now }));
  writeRaw(next);
}

export function clearNotifications(): void {
  writeRaw([]);
}

export function subscribeNotificationCenter(listener: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  const handler = () => listener();
  window.addEventListener(CHANGE_EVENT, handler as EventListener);
  window.addEventListener("storage", handler as EventListener);
  return () => {
    window.removeEventListener(CHANGE_EVENT, handler as EventListener);
    window.removeEventListener("storage", handler as EventListener);
  };
}
