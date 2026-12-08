import { useId } from "react";

/*
  The NetScreen mark: a hotspot sign whose four parts share one center and one opening angle.
  Dot, NET on the inner ring, a rising traffic shape on the middle ring, SCREEN on the outer ring.
  Below ~48 px letters cannot be read, so `compact` draws the two text rings as plain strokes.
*/
const CX = 50;
const CY = 88;
const SPAN = 50; // half the opening angle, in degrees
const R = { net: 21, bars: 39.5, screen: 60 };
// random lengths, chosen once and fixed so the mark never changes
export const BARS = [13.7, 7.3, 15.9, 3.3, 9.5, 14.3, 4.8, 7, 15.6, 7.3, 12.3];

const rad = (a: number) => (a * Math.PI) / 180;
const pt = (r: number, a: number) => [CX + r * Math.sin(rad(a)), CY - r * Math.cos(rad(a))] as const;
const arc = (r: number) => {
  const [x1, y1] = pt(r, -SPAN);
  const [x2, y2] = pt(r, SPAN);
  return `M${x1.toFixed(2)} ${y1.toFixed(2)} A${r} ${r} 0 0 1 ${x2.toFixed(2)} ${y2.toFixed(2)}`;
};
const arcLen = (r: number) => r * rad(2 * SPAN);

function Bars({ minLen = 0, width }: { minLen?: number; width: number }) {
  const step = (2 * SPAN - 6) / (BARS.length - 1);
  return (
    <>
      {BARS.map((len, i) => {
        const h = Math.max(len, minLen);
        const a = -SPAN + 3 + i * step;
        const [x1, y1] = pt(R.bars - h / 2, a);
        const [x2, y2] = pt(R.bars + h / 2, a);
        return <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} stroke="currentColor" strokeWidth={width} strokeLinecap="round" />;
      })}
    </>
  );
}

function RingText({ id, r, size, children }: { id: string; r: number; size: number; children: string }) {
  const base = r - size * 0.36; // capitals stand on the baseline: run it half a cap height inside the ring
  return (
    <>
      <path id={id} d={arc(base)} fill="none" />
      <text fontSize={size} fontWeight={800} fill="currentColor" style={{ fontFamily: "var(--font-sans)" }}>
        <textPath href={`#${id}`} startOffset="50%" textAnchor="middle" textLength={arcLen(base) - 2} lengthAdjust="spacing">
          {children}
        </textPath>
      </text>
    </>
  );
}

export function Logo({ compact = false, className = "" }: { compact?: boolean; className?: string }) {
  const id = useId().replace(/:/g, "");
  return (
    <svg viewBox="0 18 100 80" className={className} aria-hidden overflow="visible">
      {compact ? (
        <>
          <path d={arc(R.net)} fill="none" stroke="currentColor" strokeWidth={7} strokeLinecap="round" />
          <Bars minLen={8} width={6.5} />
          <path d={arc(R.screen)} fill="none" stroke="currentColor" strokeWidth={7} strokeLinecap="round" />
          <circle cx={CX} cy={CY} r={8} fill="currentColor" />
        </>
      ) : (
        <>
          <RingText id={`${id}n`} r={R.net} size={13}>
            NET
          </RingText>
          <Bars width={3.4} />
          <RingText id={`${id}s`} r={R.screen} size={15}>
            SCREEN
          </RingText>
          <circle cx={CX} cy={CY} r={6} fill="currentColor" />
        </>
      )}
    </svg>
  );
}
