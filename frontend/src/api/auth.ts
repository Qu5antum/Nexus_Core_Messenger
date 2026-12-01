import api from './client'

export type RefreshTokenResponse = {
    access_token: string
    token_type: string
}

export const register = (data: any) => api.post('/api/user/register', data).then(r => r.data)

export const login = (username: string, password: string) => {
    const params = new URLSearchParams()
    params.append('username', username)
    params.append('password', password)
    return api.post('/api/user/login', params).then(r => r.data)
}

export const refresh = (token: string) =>
    api.post<RefreshTokenResponse>('/api/user/refresh', { token }).then(response => response.data)
