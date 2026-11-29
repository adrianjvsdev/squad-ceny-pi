import axios from "axios";
import { getToken, getRefreshToken, saveTokens, clearTokens } from "./auth";

const BASE_URL = "http://localhost:8000";

const api = axios.create({
  baseURL: BASE_URL,
  headers: { "Content-Type": "application/json" },
});

// Rotas públicas: não recebem token nem disparam refresh em caso de 401
// (um token velho no localStorage quebrava o registro; uma senha errada no
// login não deve tentar renovar token).
const ROTAS_PUBLICAS = ["/api/token/", "/api/registro/"];
const ehRotaPublica = (url = "") => ROTAS_PUBLICAS.some((rota) => url.endsWith(rota));

// ─── Request interceptor: anexa o access token nas rotas protegidas ───
api.interceptors.request.use(
  (config) => {
    const token = getToken();
    if (token && !ehRotaPublica(config.url)) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => Promise.reject(error),
);

// ─── Response interceptor: tenta renovar o token se receber 401 ───
let isRefreshing = false;
let failedQueue = [];

function processQueue(error, token = null) {
  failedQueue.forEach((prom) => {
    if (error) prom.reject(error);
    else prom.resolve(token);
  });
  failedQueue = [];
}

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;

    // Se for 401 e ainda não tentamos renovar para esta requisição
    if (
      error.response?.status === 401 &&
      !originalRequest._retry &&
      !ehRotaPublica(originalRequest.url)
    ) {
      const refresh = getRefreshToken();

      // Se não há refresh token, desloga imediatamente
      if (!refresh) {
        clearTokens();
        window.location.href = "/login";
        return Promise.reject(error);
      }

      if (isRefreshing) {
        // Já há um refresh em andamento: enfileira esta requisição
        return new Promise((resolve, reject) => {
          failedQueue.push({ resolve, reject });
        })
          .then((token) => {
            originalRequest.headers.Authorization = `Bearer ${token}`;
            return api(originalRequest);
          })
          .catch((err) => Promise.reject(err));
      }

      originalRequest._retry = true;
      isRefreshing = true;

      try {
        const { data } = await axios.post(`${BASE_URL}/api/token/refresh/`, {
          refresh,
        });
        saveTokens(data.access, refresh);
        processQueue(null, data.access);
        originalRequest.headers.Authorization = `Bearer ${data.access}`;
        return api(originalRequest);
      } catch (refreshError) {
        processQueue(refreshError, null);
        clearTokens();
        window.location.href = "/login";
        return Promise.reject(refreshError);
      } finally {
        isRefreshing = false;
      }
    }

    return Promise.reject(error);
  },
);

export default api;
