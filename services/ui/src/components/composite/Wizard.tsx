import { Check } from "lucide-react";
import { cn } from "@/lib/utils";

export interface WizardStep {
  id: string;
  label: string;
  description?: string;
}

interface Props {
  steps: WizardStep[];
  currentStep: number;
  onStepChange?: (step: number) => void;
  children: React.ReactNode;
}

export function Wizard({ steps, currentStep, onStepChange, children }: Props) {
  return (
    <div className="space-y-6">
      {/* Step indicator */}
      <nav aria-label="Tiến trình" className="flex items-center gap-2">
        {steps.map((s, i) => (
          <div key={s.id} className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => onStepChange?.(i)}
              disabled={i > currentStep}
              aria-current={i === currentStep ? "step" : undefined}
              className={cn(
                "flex h-8 w-8 items-center justify-center rounded-full text-xs font-semibold transition-colors",
                i === currentStep && "bg-primary text-primary-foreground",
                i > currentStep && "bg-muted text-muted-foreground",
              )}
              style={i < currentStep ? { background: 'var(--status-ok)', color: 'var(--status-ok-ink)' } : undefined}
            >
              {i < currentStep ? <Check className="h-4 w-4" /> : i + 1}
            </button>
            <span className={cn("text-sm hidden sm:inline", i === currentStep ? "font-medium" : "text-muted-foreground")}>
              {s.label}
            </span>
            {i < steps.length - 1 && <div className="h-px w-8 bg-border" />}
          </div>
        ))}
      </nav>
      {/* Content */}
      <div>{children}</div>
    </div>
  );
}
