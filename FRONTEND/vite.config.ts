import { defineConfig, loadEnv } from 'vite';

export default defineConfig(({ mode }) => {
    const env = loadEnv(mode, process.cwd(), 'VITE_');
    const proxy = {
        '/api/v1': { target: env.VITE_BATTERY_PROXY_TARGET || 'http://127.0.0.1:58400', changeOrigin: true },
    };
    return {
        base: './',
        server: { proxy },
        preview: { proxy },
    };
});
