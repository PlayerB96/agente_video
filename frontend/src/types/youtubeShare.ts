export type ShareFormat = 'shorts' | 'video'

export type PrivacyStatus = 'private' | 'unlisted' | 'public'

export interface YouTubeShareSuggest {
  title: string
  description: string
  tags: string[]
  suggested_format: ShareFormat
  duration_sec: number
  platform: string
  mode: string
}

export interface YouTubeSharePayload {
  account_id: number
  format: ShareFormat
  title: string
  description: string
  tags: string[]
  privacy_status: PrivacyStatus
}

export interface YouTubeShareResult {
  video_id: string
  watch_url: string
  privacy_status: string
  thumbnail_uploaded: boolean
  thumbnail_error?: string | null
}
