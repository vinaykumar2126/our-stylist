import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

// Content-Security-Policy for production builds.
// `connect-src` also allows a local backend (http://localhost / 127.0.0.1) so a production
// build can be previewed against the backend running on your machine.
const CONTENT_SECURITY_POLICY = [
  "default-src 'self'",
  "script-src 'self'",
  "style-src 'self'",
  "img-src 'self' data: blob: https: http://localhost:* http://127.0.0.1:*",
  "font-src 'self'",
  "connect-src 'self' https: http://localhost:* http://127.0.0.1:*",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
].join("; ");

/**
 * Adds the CSP <meta> tag only when building for production (`npm run build`).
 * In `npm run dev`, Vite injects CSS through inline <style> tags; `style-src 'self'` would
 * block them and the app would render unstyled.
 */
function cspForProductionBuilds(): Plugin {
  return {
    name: "csp-for-production-builds",
    apply: "build",
    transformIndexHtml() {
      return [
        {
          tag: "meta",
          attrs: { "http-equiv": "Content-Security-Policy", content: CONTENT_SECURITY_POLICY },
          injectTo: "head-prepend",
        },
      ];
    },
  };
}

const SECURITY_HEADERS = {
  "X-Content-Type-Options": "nosniff",
  "X-Frame-Options": "DENY",
  "Referrer-Policy": "strict-origin-when-cross-origin",
  "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
};

export default defineConfig({
  plugins: [react(), cspForProductionBuilds()],
  server: {
    host: "127.0.0.1",
    // `make tunnel-web` exposes this server at https://<random>.trycloudflare.com (phones)
    allowedHosts: [".trycloudflare.com"],
    port: 5173,
    headers: SECURITY_HEADERS,
  },
  preview: {
    host: "127.0.0.1",
    allowedHosts: [".trycloudflare.com"],
    port: 4173,
    headers: SECURITY_HEADERS,
  },
});
