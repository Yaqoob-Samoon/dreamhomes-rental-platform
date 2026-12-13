import axios from 'axios';

// Set VITE_API_URL on Vercel (e.g. https://dreamhomes-api.onrender.com); locally it falls back to the dev server
export const API_URL = (import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000').replace(/\/$/, '');
// Same server for live chat: http -> ws, https -> wss
export const WS_URL = API_URL.replace(/^http/, 'ws');

const api = axios.create({
  baseURL: `${API_URL}/api`,
});

// Yeh interceptor har request se pehle khud token attach kar dega
api.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('token');
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => {
    return Promise.reject(error);
  }
);

export default api;