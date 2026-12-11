import type { Metadata } from "next";
import { Source_Serif_4 } from "next/font/google";

import { Toaster } from "@/components/ui/sonner";
import "./globals.css";

// The serif for headings and for text that is read: book titles, summaries, answers, chapters.
// A variable font, so the weights 400 and 600 come from one file; latin-ext carries the
// Montenegrin letters (č, ć, đ, š, ž). Used through the font-serif class (globals.css).
const sourceSerif = Source_Serif_4({
  subsets: ["latin", "latin-ext"],
  style: ["normal", "italic"],
  display: "swap",
  variable: "--font-source-serif",
});

export const metadata: Metadata = {
  title: "bookcrunch.ai",
  description: "Faithful book summaries and answers that cite the exact passage.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${sourceSerif.variable} h-full antialiased`}>
      <body className="flex min-h-full flex-col">
        {children}
        <Toaster position="top-center" />
      </body>
    </html>
  );
}
