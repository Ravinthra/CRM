import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatInrCtc(min: number, max: number): string {
  const fmt = new Intl.NumberFormat("en-IN");
  if (!min && !max) return "Competitive Annual CTC (INR)";
  if (min && max) return `INR ${fmt.format(min)} - ${fmt.format(max)} / yr`;
  return `INR ${fmt.format(min || max)} / yr`;
}

export function triggerBlobDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
