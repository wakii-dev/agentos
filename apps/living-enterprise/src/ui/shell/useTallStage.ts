/**
 * Whether the viewport is tall enough for the reveal to stack its evidence in two rows under the
 * headline. The same threshold the headline uses to pick its size (`[@media(max-height:800px)]`), so
 * the two decisions agree. Read from `window.innerHeight`, so jsdom (768 px) takes the short path.
 */
import { useEffect, useState } from "react";
import { TALL_STAGE_PX } from "./reveal/evidenceLayout";

const tall = () => typeof window !== "undefined" && window.innerHeight >= TALL_STAGE_PX;

export function useTallStage(): boolean {
  const [value, setValue] = useState(tall);
  useEffect(() => {
    const measure = () => setValue(tall());
    measure();
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, []);
  return value;
}
