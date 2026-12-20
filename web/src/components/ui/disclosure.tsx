import type { ComponentProps } from "react";
import { ChevronRight } from "@/components/ui/icons";

// Native details keeps Enter/Space support, focus and open state.
export function DisclosureSummary({ children, ...props }: ComponentProps<"summary">) {
  return (
    <summary data-slot="disclosure-summary" {...props}>
      <ChevronRight className="disclosure-chevron" size={18} />
      <span>{children}</span>
    </summary>
  );
}
