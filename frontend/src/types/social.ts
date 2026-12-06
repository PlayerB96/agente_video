export type SocialProvider = 'youtube'

export type SocialAccountStatus = 'connected' | 'expired' | 'revoked'

export interface SocialAccount {
  id: number
  provider: SocialProvider | string
  external_account_id: string
  display_name: string
  handle: string
  channel_url: string
  avatar_url: string | null
  status: SocialAccountStatus | string
  scopes: string
  created_at: string
  updated_at: string
}

export interface YouTubeOAuthStatus {
  configured: boolean
  redirect_uri: string
  message: string | null
}

export interface YouTubeConnectResponse {
  auth_url: string
}
