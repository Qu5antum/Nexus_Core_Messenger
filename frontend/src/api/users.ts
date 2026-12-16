import api from './client'
import type {
    ApiDetailResponse,
    CurrentUserProfile,
    UserResponse,
} from './types'

import type { UserProfileResponse } from './types'

export type User = UserResponse
export type { CurrentUserProfile } from './types'

export const getUserProfile = async (
    userId: string
): Promise<UserProfileResponse> => {
    const response = await api.get<UserProfileResponse>(
        `/api/user/${userId}/profile`
    )
    return response.data
}

export const getUserAvatar = async (userId: string): Promise<string> => {
    const response = await api.get<Blob>(`/api/user/${userId}/avatar`, {
        responseType: 'blob',
    })
    return URL.createObjectURL(response.data)
}

export const getCurrentUserProfile = async (): Promise<CurrentUserProfile> => {
    const response = await api.get<CurrentUserProfile>('/api/user/profile')
    return response.data
}

export type UpdateProfileData = {
    username?: string
    phoneNumber?: string
    email?: string
    description?: string
    avatarFile?: File | null
}

export const updateProfile = (
    data: UpdateProfileData
): Promise<ApiDetailResponse> => {
    const formData = new FormData()
    if (data.username !== undefined) {
        formData.append('username', data.username)
    }
    if (data.phoneNumber !== undefined) {
        formData.append('phone_number', data.phoneNumber)
    }
    if (data.email !== undefined) {
        formData.append('email', data.email)
    }
    if (data.description !== undefined) {
        formData.append('description', data.description)
    }
    if (data.avatarFile) {
        formData.append(
            'avatar_upload_file',
            data.avatarFile,
            data.avatarFile.name
        )
    }

    return api
        .patch<ApiDetailResponse>('/api/user/update/profile', formData)
        .then(response => response.data)
}

export const getCurrentUserAvatar = async (): Promise<string | null> => {
    try {
        const response = await api.get<Blob>('/api/user/avatar', {
            responseType: 'blob',
        })
        if (!response.data || response.data.size === 0) {
            return null
        }
        return URL.createObjectURL(response.data)
    } catch {
        return null
    }
}
