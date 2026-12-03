import * as React from "react";
import { cn } from "@/lib/utils";

/**
 * Terminal input: black panel field, hairline border, amber caret
 * and amber focus outline (terminal.html §2: editable = amber).
 * Square, no shadow.
 */
const Input = React.forwardRef<
  HTMLInputElement,
  React.InputHTMLAttributes<HTMLInputElement>
>(({ className, type, ...props }, ref) => {
  return (
    <input
      type={type}
      className={cn(
        "flex min-h-11 w-full min-w-0 border border-line-strong bg-surface px-3 py-2 text-sm text-fg caret-accent placeholder:text-fg-faint focus-visible:border-accent focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-accent disabled:cursor-not-allowed disabled:opacity-50",
        className,
      )}
      ref={ref}
      {...props}
    />
  );
});
Input.displayName = "Input";

export { Input };
