import { Activity, Clapperboard, Gamepad2, MessageCircle, Moon, UsersRound } from "lucide-react";
import type { ComponentType, CSSProperties } from "react";
import { InstagramMark, TikTokMark, YouTubeMark } from "./brandIcons";

export interface AppMeta {
  label: string;
  color: string;
  /** Logo for brands, a plain icon for categories. */
  icon: ComponentType<{ className?: string; style?: CSSProperties }>;
}

// One fixed hue per app, chosen to stay apart from the interface green on black.
// (Messaging is blue, not green: green on this page means the interface and "connected".)
export const APP_META: Record<string, AppMeta> = {
  youtube: { label: "YouTube", color: "#ff5a4e", icon: YouTubeMark },
  // TikTok and Instagram are shown together; their own entries name them inside it
  social: { label: "Social media", color: "#e45fd8", icon: UsersRound },
  // an unsure label between two video apps
  video: { label: "Video", color: "#ff9f43", icon: Clapperboard },
  tiktok: { label: "TikTok", color: "#22d3ee", icon: TikTokMark },
  instagram: { label: "Instagram", color: "#e45fd8", icon: InstagramMark },
  messaging: { label: "Messaging", color: "#6b8cff", icon: MessageCircle },
  gaming: { label: "Gaming", color: "#fbbf24", icon: Gamepad2 },
  idle: { label: "Idle", color: "#6e6e6e", icon: Moon },
};

/** Traffic the model has not labeled (no model, or the window is still open). */
export const UNLABELED: AppMeta = { label: "Not labeled yet", color: "#3a8f55", icon: Activity };

export function appMeta(app: string | null | undefined): AppMeta {
  if (!app) return UNLABELED;
  return APP_META[app] ?? { label: app, color: "#a1a1aa", icon: Activity };
}

/** Apps whose time is counted (idle never is). */
export function countedApps(apps: string[]): string[] {
  return apps.filter((a) => a !== "idle");
}
