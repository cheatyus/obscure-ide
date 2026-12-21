import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

/** Merge conditional CSS and Tailwind classes deterministically without duplicates. */
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}
