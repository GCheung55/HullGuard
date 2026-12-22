import { cn } from "@/lib/utils";
import * as SliderPrimitive from "@radix-ui/react-slider";
import type * as React from "react";

export interface SliderProps extends React.ComponentProps<typeof SliderPrimitive.Root> {
  thumbId?: string;
  thumbAriaLabelledBy?: string;
  thumbAriaDescribedBy?: string;
}

export function Slider({
  className,
  thumbId,
  thumbAriaLabelledBy,
  thumbAriaDescribedBy,
  ...props
}: SliderProps) {
  return (
    <SliderPrimitive.Root
      className={cn(
        "relative flex w-full touch-none select-none items-center data-[disabled]:cursor-not-allowed data-[disabled]:opacity-45",
        className,
      )}
      {...props}
    >
      <SliderPrimitive.Track className="relative h-1.5 w-full grow overflow-hidden rounded-full bg-[var(--hg-slider-track)]">
        <SliderPrimitive.Range className="absolute h-full bg-primary" />
      </SliderPrimitive.Track>
      <SliderPrimitive.Thumb
        id={thumbId}
        aria-labelledby={thumbAriaLabelledBy}
        aria-describedby={thumbAriaDescribedBy}
        className="block size-4 shrink-0 cursor-pointer rounded-full border-2 border-primary bg-card transition-colors outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring data-[disabled]:cursor-not-allowed"
      />
    </SliderPrimitive.Root>
  );
}
