import type { NextConfig } from "next";
import { withSentryConfig } from "@sentry/nextjs/config";

const extraDevOrigins = (process.env.NEXT_ALLOWED_DEV_ORIGINS ?? "")
  .split(",")
  .map((origin) => origin.trim())
  .filter(Boolean);

const nextConfig: NextConfig = {
  reactStrictMode: true,
  distDir: process.env.NEXT_DIST_DIR || ".next",
  allowedDevOrigins: [
    "localhost",
    "*.localhost",
    "127.0.0.1",
    "10.*.*.*",
    "192.168.*.*",
    "172.*.*.*",
    "*.local",
    ...extraDevOrigins,
  ],
};

export default withSentryConfig(nextConfig, {
  org: "classroom-dp",
  project: "classroom-frontend",
  authToken: process.env.SENTRY_AUTH_TOKEN,
  widenClientFileUpload: true,
  silent: !process.env.CI,
});
