import { X } from "lucide-react";
import { useEffect, type ButtonHTMLAttributes, type ReactNode } from "react";

type Variant = "primary" | "secondary" | "ghost" | "danger";

// Interface green for the one main action, black and green outlines for the rest.
const VARIANTS: Record<Variant, string> = {
  primary: "bg-accent text-black hover:brightness-110 disabled:opacity-40",
  secondary: "bg-black text-ink ring-1 ring-line hover:ring-muted disabled:opacity-40",
  ghost: "text-muted hover:text-ink hover:bg-raised disabled:opacity-40",
  danger: "bg-alarm text-white hover:opacity-90 disabled:opacity-40",
};

export function Button({
  variant = "secondary",
  className = "",
  children,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return (
    <button
      {...rest}
      className={`inline-flex items-center justify-center gap-2 rounded-md px-3.5 py-2 text-[0.94rem] font-semibold transition-[opacity,background-color,color] disabled:cursor-not-allowed ${VARIANTS[variant]} ${className}`}
    >
      {children}
    </button>
  );
}

export function Dialog({
  title,
  subtitle,
  onClose,
  children,
  footer,
}: {
  title: string;
  subtitle?: ReactNode;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="flex max-h-[90vh] w-full max-w-3xl flex-col overflow-hidden rounded-xl bg-raised shadow-2xl ring-1 ring-line"
      >
        <div className="flex items-start gap-4 px-7 pb-4 pt-6">
          <div className="min-w-0 flex-1">
            <h2 className="text-2xl font-bold text-accent glow-text">{title}</h2>
            {subtitle && <p className="mt-1.5 max-w-[60ch] text-muted">{subtitle}</p>}
          </div>
          <button onClick={onClose} className="rounded-md p-1.5 text-muted hover:text-ink" aria-label="Close" title="Close">
            <X className="size-5" />
          </button>
        </div>
        <div className="flex-1 overflow-y-auto px-7 pb-6">{children}</div>
        {footer && <div className="flex items-center gap-3 border-t border-line px-7 py-4">{footer}</div>}
      </div>
    </div>
  );
}
