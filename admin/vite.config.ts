import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ mode }) => {
  const { RAG_API_TARGET = "http://127.0.0.1:8000" } = loadEnv(mode, ".", "RAG_");
  return {
    base: "/admin/",
    build: {
      rollupOptions: {
        output: {
          manualChunks: {
            antd: ["antd", "@ant-design/icons"],
            refine: ["@refinedev/core", "@refinedev/react-router"],
            charts: ["recharts"],
          },
        },
      },
    },
    plugins: [
      react(),
      {
        name: "admin-trailing-slash",
        configureServer(server) {
          server.middlewares.use((request, response, next) => {
            if ((request as { url?: string }).url === "/admin") {
              response.statusCode = 302;
              response.setHeader("Location", "/admin/");
              response.end();
              return;
            }
            next();
          });
        },
      },
    ],
    server: {
      host: "127.0.0.1",
      port: 5174,
      strictPort: true,
      proxy: { "/api": RAG_API_TARGET },
    },
  };
});
