import type { LucideIcon } from 'lucide-react';

interface Props {
  icon?: LucideIcon;
  children: React.ReactNode;
}

export function SectionHeading({ icon: Icon, children }: Props) {
  return (
    <h2 className="text-[16px] leading-[1.4] font-semibold flex items-center gap-2">
      {Icon && <Icon size={18} strokeWidth={1.5} className="text-muted-foreground" />}
      {children}
    </h2>
  );
}
