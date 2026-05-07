import type { NextConfig } from "next";
import path from "path";
import { config as loadEnv } from "dotenv";

// Load env vars from root .env so both frontend and backend share one file
loadEnv({ path: path.resolve(__dirname, "..", ".env") });

const securityHeaders = [
  { key: "X-Frame-Options",           value: "DENY" },
  { key: "X-Content-Type-Options",    value: "nosniff" },
  { key: "Referrer-Policy",           value: "strict-origin-when-cross-origin" },
  { key: "X-DNS-Prefetch-Control",    value: "on" },
  { key: "Permissions-Policy",        value: "camera=(), microphone=(), geolocation=()" },
  {
    key: "Strict-Transport-Security",
    value: "max-age=63072000; includeSubDomains; preload",
  },
  {
    key: "Content-Security-Policy",
    value: [
      "default-src 'self'",
      // TODO(security): Replace 'unsafe-inline' with a per-request nonce.
      // Requires: (1) generate nonce in middleware, (2) pass via response header,
      // (3) read in layout.tsx server component, (4) apply to dangerouslySetInnerHTML
      // themeScript tag. Until then, 'unsafe-inline' is required for Next.js hydration.
      // See: https://nextjs.org/docs/app/building-your-application/configuring/content-security-policy
      "script-src 'self' 'unsafe-inline' https://checkout.razorpay.com",
      "style-src 'self' 'unsafe-inline' https://checkout.razorpay.com",
      // Auth0 for session; Nominatim for city geocoding; Razorpay for payments
      "connect-src 'self' https://*.auth0.com https://nominatim.openstreetmap.org https://api.razorpay.com https://lumberjack.razorpay.com",
      "img-src 'self' data: https://lh3.googleusercontent.com https://img.logo.dev https://*.gstatic.com https://www.google.com https://checkout.razorpay.com",
      "font-src 'self' https://checkout.razorpay.com",
      // No plugins, no base tag injection, no cross-origin form submissions
      "object-src 'none'",
      "base-uri 'self'",
      "form-action 'self' https://*.auth0.com https://api.razorpay.com",
      // Razorpay renders its checkout in an iframe — allow it
      "frame-src https://api.razorpay.com https://checkout.razorpay.com",
      "frame-ancestors 'none'",
    ].join("; "),
  },
]

const nextConfig: NextConfig = {
  output: "standalone",
  // geoip-lite reads from the bundled MaxMind .dat files at runtime — Node.js only.
  // Mark it as external so Next.js doesn't attempt to bundle it for the browser.
  serverExternalPackages: ["geoip-lite"],
  turbopack: {
    root: path.resolve(__dirname),
  },
  typescript: {
    ignoreBuildErrors: true,
  },
  async headers() {
    return [
      {
        source: "/(.*)",
        headers: securityHeaders,
      },
    ]
  },
};

export default nextConfig;
