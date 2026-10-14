import { useEffect, useRef } from 'react';
import { useMotionValue, useTransform, animate, useReducedMotion } from 'framer-motion';

export interface AnimatedNumberProps {
  /** Starting value */
  from: number;
  /** Target value */
  to: number;
  /** Animation duration in seconds */
  duration?: number;
  /** Custom formatter */
  format?: (n: number) => string;
  className?: string;
}

/**
 * Animated number counter using framer-motion.
 * Respects reduced motion preference.
 * @example <AnimatedNumber from={0} to={1234} format={n => n.toLocaleString()} />
 */
export function AnimatedNumber({ from, to, duration = 0.8, format, className }: AnimatedNumberProps) {
  const reduce = useReducedMotion();
  const motionVal = useMotionValue(reduce ? to : from);
  const display = useTransform(motionVal, (v) => (format ? format(Math.round(v)) : Math.round(v).toString()));
  const ref = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    if (reduce) {
      motionVal.set(to);
      return;
    }
    const ctrl = animate(motionVal, to, { duration, ease: [0.16, 1, 0.3, 1] });
    return () => ctrl.stop();
  }, [to, duration, reduce, motionVal]);

  useEffect(() => {
    const unsub = display.on('change', (v) => {
      if (ref.current) ref.current.textContent = v;
    });
    return unsub;
  }, [display]);

  return <span ref={ref} className={className}>{format ? format(reduce ? to : from) : (reduce ? to : from).toString()}</span>;
}

export default AnimatedNumber;
