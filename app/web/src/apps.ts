import { Activity, Camera, CirclePlay, Gamepad2, MessageCircle, Moon, Music2, type LucideIcon } from "lucide-react";

export interface AppMeta {
  label: string;
  color: string;
  icon: LucideIcon;
}

// One fixed color per app, readable on dark and light backgrounds.
export const APP_META: Record<string, AppMeta> = {
  youtube: { label: "YouTube", color: "#ef4444", icon: CirclePlay },
  tiktok: { label: "TikTok", color: "#06b6d4", icon: Music2 },
  instagram: { label: "Instagram", color: "#d946ef", icon: Camera },
  messaging: { label: "Messaging", color: "#22c55e", icon: MessageCircle },
  gaming: { label: "Gaming", color: "#f59e0b", icon: Gamepad2 },
  idle: { label: "Idle", color: "#71717a", icon: Moon },
};

export const UNLABELED: AppMeta = { label: "Unlabeled", color: "#71717a", icon: Activity };

export function appMeta(app: string | null | undefined): AppMeta {
  if (!app) return UNLABELED;
  return APP_META[app] ?? { label: app, color: "#a1a1aa", icon: Activity };
}

/** Apps whose time is counted (idle never is). */
export function countedApps(apps: string[]): string[] {
  return apps.filter((a) => a !== "idle");
}
