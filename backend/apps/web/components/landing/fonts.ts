import { Geist } from "next/font/google";

/**
 * The landing page's one typeface. Geist is a tight, neutral grotesk that holds up at display
 * sizes with negative tracking; the console keeps IBM Plex. Loaded here, so only "/" pays for it.
 */
export const geist = Geist({
  variable: "--font-geist",
  subsets: ["latin"],
  display: "swap",
});
