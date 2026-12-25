import { useEffect, useRef, useState } from 'react';

export function useAnimatedNumber(target: number, duration = 400): number {
  const [value, setValue] = useState(target);
  const fromRef = useRef(target);
  const frameRef = useRef<number | undefined>(undefined);

  useEffect(() => {
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches || fromRef.current === target) {
      fromRef.current = target;
      setValue(target);
      return;
    }

    const from = fromRef.current;
    const began = performance.now();

    const tick = (now: number) => {
      const elapsed = Math.min(1, (now - began) / duration);
      const eased = 1 - Math.pow(1 - elapsed, 3);
      const next = from + (target - from) * eased;
      fromRef.current = next;
      setValue(next);
      if (elapsed < 1) {
        frameRef.current = requestAnimationFrame(tick);
      } else {
        fromRef.current = target;
        frameRef.current = undefined;
      }
    };

    frameRef.current = requestAnimationFrame(tick);
    return () => {
      if (frameRef.current !== undefined) {
        cancelAnimationFrame(frameRef.current);
        frameRef.current = undefined;
      }
    };
  }, [target, duration]);

  return value;
}
