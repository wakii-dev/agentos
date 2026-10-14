import { Area, AreaChart, ResponsiveContainer } from 'recharts';
import { cn } from '@/lib/utils';

export interface SparklineProps {
  /** Array of numeric values to plot */
  data: number[];
  /** Semantic color token name */
  accent?: 'brand' | 'accent' | 'status-ok' | 'status-warn' | 'status-err';
  /** Trend direction hint */
  trend?: 'up' | 'down' | 'flat';
  className?: string;
}

/**
 * Minimal sparkline chart using recharts.
 * @example <Sparkline data={[10, 20, 15, 30, 25]} accent="accent" />
 */
export function Sparkline({ data, accent = 'accent', trend: _trend, className }: SparklineProps) {
  const chartData = data.map((value, i) => ({ value, i }));
  const color = `var(--${accent})`;

  return (
    <div className={cn('h-8 w-full', className)} aria-hidden>
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={chartData} margin={{ top: 2, right: 2, bottom: 2, left: 2 }}>
          <defs>
            <linearGradient id={`spark-fill-${accent}`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={color} stopOpacity={0.2} />
              <stop offset="100%" stopColor={color} stopOpacity={0} />
            </linearGradient>
          </defs>
          <Area
            type="monotone"
            dataKey="value"
            stroke={color}
            strokeWidth={1.5}
            fill={`url(#spark-fill-${accent})`}
            animationDuration={800}
            dot={false}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

export default Sparkline;
