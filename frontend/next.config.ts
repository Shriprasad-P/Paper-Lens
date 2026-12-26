import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  output: "standalone",
  // Next 16 blocks /_next/* requests whose Origin host is not the one the dev
  // server started with; allow 127.0.0.1 so Playwright (and a browser opened on
  // 127.0.0.1) hydrate against a dev server that was started as localhost.
  allowedDevOrigins: ["127.0.0.1"],
  turbopack: { root: process.cwd() },
};

export default nextConfig;
