import { useEffect, useRef, useState } from 'react';

function easeOutApple(t: number): number {
  return 1 - Math.pow(1 - t, 3);
}

export function useAnimatedNumber(target: number, durationMs = 240): number {
  const [value, setValue] = useState<number>(target);
  const currentRef = useRef<number>(target);

  useEffect(() => {
    const preference = typeof window !== 'undefined' && typeof window.matchMedia === 'function'
      ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;

    if (preference?.matches || durationMs <= 0) {
      currentRef.current = target;
      setValue(target);
      return;
    }

    const startVal = currentRef.current;
    const delta = target - startVal;
    if (Math.abs(delta) < 1e-6) {
      currentRef.current = target;
      setValue(target);
      return;
    }

    let rafId = 0;
    const startTime = performance.now();

    const step = (now: number) => {
      const progress = Math.max(0, Math.min(1, (now - startTime) / durationMs));
      const next = startVal + delta * easeOutApple(progress);
      currentRef.current = next;
      setValue(next);
      if (progress < 1) {
        rafId = requestAnimationFrame(step);
      }
    };

    const stopMotion = () => {
      if (preference?.matches) {
        cancelAnimationFrame(rafId);
        currentRef.current = target;
        setValue(target);
      }
    };
    preference?.addEventListener?.('change', stopMotion);
    rafId = requestAnimationFrame(step);
    return () => {
      preference?.removeEventListener?.('change', stopMotion);
      if (rafId) {
        cancelAnimationFrame(rafId);
      }
    };
  }, [target, durationMs]);

  return value;
}
