import { forwardRef } from "react";
import type { LucideProps } from "lucide-react";

/** A plain right-facing triangle, shared by all editor Play actions. */
export const PlayGlyph = forwardRef<SVGSVGElement, LucideProps>(function PlayGlyph(
  { size=14, ...props }, ref,
) {
  return <svg {...props} ref={ref} width={size} height={size} viewBox="0 0 16 16"
    data-play-glyph aria-hidden="true" focusable="false" fill="currentColor" stroke="none">
    <polygon points="4.5,2.6 13,8 4.5,13.4"/>
  </svg>;
});
