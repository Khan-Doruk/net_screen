/**
 * Shown instead of the whole interface while there is nothing to watch (hotspot off, or
 * capture cannot start). NetScreen keeps checking and continues by itself.
 */
export function PauseScreen({
  title,
  detail,
  onDemo,
}: {
  title: string;
  detail: string;
  onDemo: () => void;
}) {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center px-6 text-center">
      <div className="ns-breathe flex gap-7 text-accent" aria-hidden>
        <span className="block h-36 w-11 rounded-md bg-current glow" />
        <span className="block h-36 w-11 rounded-md bg-current glow" />
      </div>
      <h1 className="glow-text mt-12 text-4xl font-extrabold text-accent">{title}</h1>
      <p className="mt-4 max-w-[52ch] text-lg text-muted">{detail}</p>
      <button onClick={onDemo} className="mt-16 text-sm text-faint underline underline-offset-4 hover:text-ink">
        Play a demo recording instead
      </button>
    </div>
  );
}
