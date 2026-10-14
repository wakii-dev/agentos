import { createContext, useContext, type ReactNode } from 'react';
import type { ReportFormatCapability } from '@/lib/api';

const ReportFormatContext = createContext<ReportFormatCapability[] | undefined>(undefined);

export function ReportFormatProvider({ formats, children }: { formats: ReportFormatCapability[] | undefined; children: ReactNode }) {
  return <ReportFormatContext.Provider value={formats}>{children}</ReportFormatContext.Provider>;
}

export function useReportFormats(): ReportFormatCapability[] | undefined {
  return useContext(ReportFormatContext);
}
