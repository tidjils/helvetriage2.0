import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// En développement, les appels /api sont redirigés vers l'API Python (port 8000).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": "http://localhost:8000" },
    // Autorise un lien de démonstration temporaire (cloudflared, voir README).
    allowedHosts: [".trycloudflare.com"],
  },
});
