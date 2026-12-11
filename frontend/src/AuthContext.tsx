import React, { createContext, useContext, useState, useEffect } from 'react'
import * as authApi from './api/auth'
import type { RegisterRequest } from './api/auth'
import type { ApiDetailResponse } from './api/types'
import { useNavigate } from 'react-router-dom'

type AuthContextType = {
    token: string | null
    userId: string | null
    username: string | null
    updateUsername: (username: string) => void
    login: (username: string, password: string) => Promise<void>
    logout: () => void
    register: (data: RegisterRequest) => Promise<ApiDetailResponse>
}

const AuthContext = createContext<AuthContextType | undefined>(undefined)

function decodeJwt(token: string) {
    try {
        const parts = token.split('.')
        if (parts.length < 2) return null
        const payload = parts[1]
        const decoded = atob(payload.replace(/-/g, '+').replace(/_/g, '/'))
        return JSON.parse(decodeURIComponent(escape(decoded)))
    } catch {
        return null
    }
}

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
    const [token, setToken] = useState<string | null>(localStorage.getItem('access_token'))
    const [userId, setUserId] = useState<string | null>(localStorage.getItem('user_id'))
    const [username, setUsername] = useState<string | null>(localStorage.getItem('username'))
    const navigate = useNavigate()

    useEffect(() => {
        if (token) localStorage.setItem('access_token', token)
        else localStorage.removeItem('access_token')
    }, [token])

    useEffect(() => {
        if (userId) localStorage.setItem('user_id', userId)
        else localStorage.removeItem('user_id')
    }, [userId])

    useEffect(() => {
        if (username) localStorage.setItem('username', username)
        else localStorage.removeItem('username')
    }, [username])

    const login = async (usernameArg: string, password: string) => {
        const res = await authApi.login(usernameArg, password)
        if (res?.access_token) {
            if (res.refresh_token) {
                localStorage.setItem('refresh_token', res.refresh_token)
            } else {
                localStorage.removeItem('refresh_token')
            }
            setToken(res.access_token)
            setUsername(usernameArg)
            const payload = decodeJwt(res.access_token)
            setUserId(payload?.sub ?? null)
            navigate('/')
        }
    }

    const logout = () => {
        setToken(null)
        setUserId(null)
        setUsername(null)
        localStorage.removeItem('access_token')
        localStorage.removeItem('refresh_token')
        navigate('/login')
    }

    const updateUsername = (newUsername: string) => {
        setUsername(newUsername)
    }

    const register = (data: RegisterRequest): Promise<ApiDetailResponse> =>
        authApi.register(data)
    

    return (
        <AuthContext.Provider value={{ token, userId, username, updateUsername, login, logout, register }}>
            {children}
        </AuthContext.Provider>
    )
}

export function useAuth() {
    const ctx = useContext(AuthContext)
    if (!ctx) throw new Error('useAuth must be used within AuthProvider')
    return ctx
}
