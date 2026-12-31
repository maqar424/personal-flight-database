import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { VitePWA } from "vite-plugin-pwa";

export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      // A new version installs itself at the start of the app and reloads the page once (see main.tsx).
      registerType: "autoUpdate",
      injectRegister: false,
      manifestFilename: "manifest.json", // the server does not know the type of .webmanifest
      manifest: {
        id: "/",
        name: "Flight log",
        short_name: "Flights",
        description: "My own flights on a map and in numbers",
        lang: "en",
        start_url: "/",
        display: "standalone",
        theme_color: "#1757ac",
        background_color: "#1757ac",
        icons: [
          { src: "icon-192.png", sizes: "192x192", type: "image/png" },
          { src: "icon-512.png", sizes: "512x512", type: "image/png" },
          { src: "icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
        ],
      },
      workbox: {
        globPatterns: ["**/*.{html,js,css,svg,png}"],
        navigateFallback: undefined, // every screen is at "/", so no other address needs the app shell
        // Let a new version take over at once. The plugin sets these two only if it registers the service worker itself.
        skipWaiting: true,
        clientsClaim: true,
        cleanupOutdatedCaches: true,
        runtimeCaching: [
          {
            // The only data kept for offline use. Map tiles must not be stored: OpenStreetMap forbids it.
            urlPattern: ({ url }) => url.pathname === "/api/flights",
            handler: "NetworkFirst",
            options: { cacheName: "flights", networkTimeoutSeconds: 5 },
          },
        ],
      },
    }),
  ],
});
