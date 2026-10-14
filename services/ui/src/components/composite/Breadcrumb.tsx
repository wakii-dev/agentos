import { Link } from 'react-router-dom';
import { ChevronRight, Home } from 'lucide-react';

export interface BreadcrumbItem {
  label: string;
  to?: string;
}

interface Props {
  items: BreadcrumbItem[];
}

export function Breadcrumb({ items }: Props) {
  return (
    <nav aria-label="breadcrumb" className="flex items-center gap-1.5 text-[13px]">
      {items.map((item, i) => {
        const isFirst = i === 0;
        const isLast = i === items.length - 1;
        const showHome = isFirst && item.to === '/dashboard';

        return (
          <span key={i} className="inline-flex items-center gap-1.5">
            {i > 0 && <ChevronRight size={12} className="text-muted-foreground" aria-hidden />}
            {isLast ? (
              <span className="text-muted-foreground">
                {showHome && <Home size={14} className="inline mr-1" aria-hidden />}
                {item.label}
              </span>
            ) : item.to ? (
              <Link to={item.to} className="text-muted-foreground hover:text-ink transition-colors">
                {showHome && <Home size={14} className="inline mr-1" aria-hidden />}
                {item.label}
              </Link>
            ) : (
              <span className="text-muted-foreground">
                {showHome && <Home size={14} className="inline mr-1" aria-hidden />}
                {item.label}
              </span>
            )}
          </span>
        );
      })}
    </nav>
  );
}
