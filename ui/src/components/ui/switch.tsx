import { cn } from "@/lib/utils";
import * as SwitchPrimitive from "@radix-ui/react-switch";
import type * as React from "react";

export function Switch({ className, ...props }: React.ComponentProps<typeof SwitchPrimitive.Root>) {
  return (
    <SwitchPrimitive.Root
      className={cn(
        "hg-switch peer inline-flex h-5 w-9 shrink-0 cursor-pointer items-center rounded-full border border-transparent transition-colors outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring data-[state=checked]:bg-primary data-[state=unchecked]:bg-[var(--hg-switch-off-bg)] disabled:cursor-not-allowed disabled:opacity-45",
        className,
      )}
      {...props}
    >
      <SwitchPrimitive.Thumb
        className={cn(
          "hg-switch-thumb pointer-events-none block size-4 rounded-full bg-[var(--hg-switch-thumb)] transition-transform data-[state=checked]:[transform:translateX(16px)] data-[state=unchecked]:[transform:translateX(2px)]",
        )}
      />
    </SwitchPrimitive.Root>
  );
}
