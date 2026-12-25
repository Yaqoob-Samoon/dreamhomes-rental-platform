import axios from 'axios';
import { clearSession } from './auth/session';

const api = axios.create({
  baseURL: 'http://127.0.0.1:8000/api',
});

api.interceptors.request.use(config => {
  const token = localStorage.getItem('token');
  const publicAuth = config.url.startsWith('/auth/') && config.url !== '/auth/users/me';
  if (token && !publicAuth) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

api.interceptors.response.use(response => response, error => {
  const { status, data } = error.response ?? {};
  const authorization = error.config?.headers?.Authorization;
  if (authorization?.startsWith('Bearer ') &&
      (status === 401 || (status === 403 && data?.detail === 'ACCOUNT_BLOCKED'))) {
    clearSession(authorization.slice(7));
  }
  return Promise.reject(error);
});

export default api;
