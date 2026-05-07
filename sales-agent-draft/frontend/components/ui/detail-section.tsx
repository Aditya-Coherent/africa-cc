import { Separator } from "@/components/ui/separator";

interface PanelSectionProps {
  title: string;
  children: React.ReactNode;
}

export function PanelSection({ title, children }: PanelSectionProps) {
  return (
    <div className="mb-5">
      <div className="flex items-center gap-1.5 mb-2">
        <Separator className="flex-1" />
        <span className="text-[9px] font-bold tracking-[0.09em] text-muted-foreground/50 uppercase shrink-0">
          {title}
        </span>
        <Separator className="flex-1" />
      </div>
      {children}
    </div>
  );
}
