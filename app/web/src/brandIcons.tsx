import type { SVGProps } from "react";

// Simple one-color marks for the three apps that have a well-known logo. They are drawn here
// (24 x 24, filled with the current color) so no icon package is needed; the other app
// classes (messaging, gaming, idle) are categories, not brands, and keep plain icons.

type Props = SVGProps<SVGSVGElement>;

const base = { viewBox: "0 0 24 24", fill: "currentColor", "aria-hidden": true } as const;

export function YouTubeMark(props: Props) {
  return (
    <svg {...base} {...props}>
      <path
        fillRule="evenodd"
        d="M5.6 4.6h12.8A4.6 4.6 0 0 1 23 9.2v5.6a4.6 4.6 0 0 1-4.6 4.6H5.6A4.6 4.6 0 0 1 1 14.8V9.2a4.6 4.6 0 0 1 4.6-4.6ZM9.8 8.6v6.8l5.9-3.4-5.9-3.4Z"
      />
    </svg>
  );
}

export function TikTokMark(props: Props) {
  return (
    <svg {...base} {...props}>
      <path d="M12 2.5h3.3c.3 2.6 2.3 4.5 5.2 4.6v3.3c-2 0-3.8-.7-5.2-1.8v7.2a5.2 5.2 0 1 1-5.2-5.2v3.3a1.9 1.9 0 1 0 1.9 1.9Z" />
    </svg>
  );
}

export function InstagramMark(props: Props) {
  return (
    <svg {...base} {...props}>
      <path
        fillRule="evenodd"
        d="M7.5 2h9A5.5 5.5 0 0 1 22 7.5v9a5.5 5.5 0 0 1-5.5 5.5h-9A5.5 5.5 0 0 1 2 16.5v-9A5.5 5.5 0 0 1 7.5 2Zm0 2.2A3.3 3.3 0 0 0 4.2 7.5v9a3.3 3.3 0 0 0 3.3 3.3h9a3.3 3.3 0 0 0 3.3-3.3v-9a3.3 3.3 0 0 0-3.3-3.3h-9ZM12 7a5 5 0 1 1 0 10 5 5 0 0 1 0-10Zm0 2.2a2.8 2.8 0 1 0 0 5.6 2.8 2.8 0 0 0 0-5.6Z"
      />
      <circle cx="17.4" cy="6.6" r="1.3" />
    </svg>
  );
}
