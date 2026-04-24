import type { Metadata } from "next"
import { Inter, Fira_Code } from "next/font/google"
import { Analytics } from "@vercel/analytics/next"
import "./globals.css"

// Stripe typography — Inter with specific weights
const inter = Inter({
  subsets: ["latin"],
  variable: "--font-inter",
  weight: ["400", "500", "600", "700"]
})
const firaCode = Fira_Code({
  subsets: ["latin"],
  variable: "--font-mono-custom",
  weight: ["400", "500"]
})

export const metadata: Metadata = {
  title: "ColdCompile — Autonomous Cold Outreach",
  description:
    "Autonomous cold-outreach agent: scrapes new-grad SWE jobs, finds hiring contacts, verifies emails, and drafts Gmail outreach through a 7-node LangGraph pipeline.",
  generator: "v0.app",
  icons: {
    icon: [
      { url: "/icon-light-32x32.png", media: "(prefers-color-scheme: light)" },
      { url: "/icon-dark-32x32.png", media: "(prefers-color-scheme: dark)" },
      { url: "/icon.svg", type: "image/svg+xml" },
    ],
    apple: "/apple-icon.png",
  },
}

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode
}>) {
  return (
    <html
      lang="en"
      className={`bg-background ${inter.variable} ${firaCode.variable}`}
      suppressHydrationWarning
    >
      <body className="font-sans antialiased" suppressHydrationWarning>
        {children}
        {process.env.NODE_ENV === "production" && <Analytics />}
      </body>
    </html>
  )
}
