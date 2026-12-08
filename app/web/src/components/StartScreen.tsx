import { Play } from "lucide-react";
import { Logo } from "./Logo";

/** First thing on launch: one button. Everything else waits until it is pressed. */
export function StartScreen({ onStart, onDemo }: { onStart: () => void; onDemo: () => void }) {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center px-6 text-center">
      <Logo className="glow h-56 w-72 text-accent" />
      <h1 className="sr-only">NetScreen</h1>
      <p className="mt-8 max-w-[46ch] text-lg text-muted">
        Which app each phone on the hotspot is using, from the shape of its traffic alone.
      </p>
      <button
        autoFocus
        onClick={onStart}
        className="glow mt-14 inline-flex items-center gap-3 rounded-lg bg-accent px-10 py-5 text-xl font-extrabold text-black transition hover:brightness-110"
      >
        <Play className="size-6 fill-current" /> Start monitoring
      </button>
      <button onClick={onDemo} className="mt-10 text-sm text-faint underline underline-offset-4 hover:text-ink">
        Play a demo recording instead
      </button>
    </div>
  );
}
