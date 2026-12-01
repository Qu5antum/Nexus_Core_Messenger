import axios, { type InternalAxiosRequestConfig } from 'axios'

const api = axios.create({
    baseURL: import.meta.env.VITE_API_URL || 'http://localhost:8000',
})

api.interceptors.request.use((config) => {
    const token = localStorage.getItem('access_token')
    if (token && config.headers) {
        config.headers['Authorization'] = `Bearer ${token}`
    }
    return config
})

type RetryableRequestConfig = InternalAxiosRequestConfig & {
    _retry?: boolean
}

let refreshPromise: Promise<string> | null = null
let isRedirectingToLogin = false

async function requestNewAccessToken(): Promise<string> {
    const refreshToken = localStorage.getItem('refresh_token')
    if (!refreshToken) {
        throw new Error('Refresh token is missing')
    }

    const baseURL = (api.defaults.baseURL || 'http://localhost:8000').replace(/\/+$/, '')
    const response = await axios.post(`${baseURL}/api/user/refresh`, {
        token: refreshToken,
    })
    const accessToken = response.data?.access_token

    if (typeof accessToken !== 'string' || !accessToken) {
        throw new Error('Refresh endpoint did not return an access token')
    }

    localStorage.setItem('access_token', accessToken)
    return accessToken
}

function clearSessionAndRedirect(): void {
    localStorage.removeItem('access_token')
    localStorage.removeItem('refresh_token')
    localStorage.removeItem('user_id')
    localStorage.removeItem('username')

    if (!isRedirectingToLogin) {
        isRedirectingToLogin = true
        window.location.assign('/login')
    }
}

api.interceptors.response.use(
    response => response,
    async error => {
        const originalRequest = error.config as RetryableRequestConfig | undefined
        const requestUrl = originalRequest?.url ?? ''
        const isAuthRequest =
            requestUrl.includes('/api/user/login') ||
            requestUrl.includes('/api/user/refresh')

        if (
            error.response?.status !== 401 ||
            !originalRequest ||
            originalRequest._retry ||
            isAuthRequest
        ) {
            return Promise.reject(error)
        }

        originalRequest._retry = true

        try {
            if (!refreshPromise) {
                refreshPromise = requestNewAccessToken().finally(() => {
                    refreshPromise = null
                })
            }

            const accessToken = await refreshPromise
            originalRequest.headers['Authorization'] = `Bearer ${accessToken}`
            return api(originalRequest)
        } catch (refreshError) {
            const refreshStatus = axios.isAxiosError(refreshError)
                ? refreshError.response?.status
                : undefined
            const hasRefreshToken = Boolean(localStorage.getItem('refresh_token'))

            // Network/server failures are temporary; only an explicitly rejected
            // refresh token should destroy the local session.
            if (!hasRefreshToken || refreshStatus === 401 || refreshStatus === 403) {
                clearSessionAndRedirect()
            }

            return Promise.reject(refreshError)
        }
    }
)

export default api

export const API_BASE = api.defaults.baseURL

export function buildWsUrl(token: string) {
    const base = api.defaults.baseURL || 'http://localhost:8000'
    const url = new URL(base)
    const protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
    return `${protocol}//${url.host}/api/ws?token=${encodeURIComponent(token)}`
}
