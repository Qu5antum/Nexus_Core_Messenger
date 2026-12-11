import api from './client'
import type { ApiDetailResponse, UserRole } from './types'

export type RegisterRequest = {
    username: string
    phone_number: string
    is_active: boolean
    password: string
    confirm_password: string
    role: UserRole
    description?: string | null
    avatar_url?: string | null
}

export type LoginResponse = {
    access_token: string
    refresh_token: string
    token_type: string
    role: UserRole
}

export type RefreshTokenRequest = {
    token: string
}

export type RefreshTokenResponse = {
    access_token: string
    token_type: string
}

export const register = (
    data: RegisterRequest
): Promise<ApiDetailResponse> =>
    api
        .post<ApiDetailResponse>('/api/user/register', data)
        .then(response => response.data)

export const login = (
    username: string,
    password: string
): Promise<LoginResponse> => {
    const params = new URLSearchParams()
    params.append('username', username)
    params.append('password', password)
    return api
        .post<LoginResponse>('/api/user/login', params)
        .then(response => response.data)
}

export const refresh = (
    token: string
): Promise<RefreshTokenResponse> =>
    api
        .post<RefreshTokenResponse>('/api/user/refresh', {
            token,
        } satisfies RefreshTokenRequest)
        .then(response => response.data)
