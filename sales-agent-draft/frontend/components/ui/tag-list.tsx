import { Badge } from "@/components/ui/badge";

interface InlineTagListProps {
  items: string[];
  color?: string;
}

export function InlineTagList({ items, color }: InlineTagListProps) {
  return (
    <div className="flex flex-wrap gap-1">
      {items.map((item) => (
        <Badge
          key={item}
          variant="outline"
          className="text-[10px] font-normal px-1.5 py-0"
          style={color ? { color } : undefined}
        >
          {item}
        </Badge>
      ))}
    </div>
  );
}
