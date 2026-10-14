import type { Variants, Transition } from 'framer-motion';

export const transitions = {
  fast: { duration: 0.12, ease: [0.16, 1, 0.3, 1] } as Transition,
  base: { duration: 0.18, ease: [0.16, 1, 0.3, 1] } as Transition,
  slow: { duration: 0.28, ease: [0.22, 1, 0.36, 1] } as Transition,
  spring: { type: 'spring', stiffness: 380, damping: 30 } as Transition,
};

export const fadeInUp: Variants = {
  hidden: { opacity: 0, y: 8 },
  visible: { opacity: 1, y: 0, transition: transitions.base },
};

export const stagger = (delay = 0.04): Variants => ({
  hidden: {},
  visible: { transition: { staggerChildren: delay } },
});

export const pageTransition: Variants = {
  initial: { opacity: 0 },
  animate: { opacity: 1, transition: transitions.fast },
  exit: { opacity: 0, transition: transitions.fast },
};

export const hoverLift = {
  whileHover: { y: -2, transition: transitions.fast },
  whileTap: { y: 0, transition: transitions.fast },
};
