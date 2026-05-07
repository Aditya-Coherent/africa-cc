import { Loader2, AlertTriangle } from "lucide-react";
import { Button } from "@/components/ui/button";

interface PageLoaderProps {
  message?: string;
}

export function PageLoader({ message = "Loading..." }: PageLoaderProps) {
  return (
    <div className="flex items-center justify-center h-full gap-2.5">
      <Loader2 size={20} className="text-primary animate-spin" />
      <span className="text-[13px] text-muted-foreground">{message}</span>
    </div>
  );
}

interface PageErrorProps {
  message?: string;
  onBack?: () => void;
  backLabel?: string;
}

export function PageError({ message = "Something went wrong", onBack, backLabel = "Go back" }: PageErrorProps) {
  return (
    <div className="flex flex-col items-center justify-center h-full gap-3">
      <AlertTriangle size={24} className="text-destructive" />
      <span className="text-[13px] text-muted-foreground">{message}</span>
      {onBack && (
        <Button variant="outline" size="sm" onClick={onBack}>
          {backLabel}
        </Button>
      )}
    </div>
  );
}
