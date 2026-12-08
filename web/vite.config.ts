import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// En local, lancer « npm run dev » (netlify dev) : le site et l'API (/api) sont servis ensemble.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // Autorise un lien de démonstration temporaire (cloudflared).
    allowedHosts: [".trycloudflare.com"],
  },
});
