import { apiDelete, apiGet } from '@/services/api'
import type { SocialAccount, YouTubeConnectResponse, YouTubeOAuthStatus } from '@/types/social'

export function listSocialAccounts(): Promise<SocialAccount[]> {
  return apiGet<SocialAccount[]>('/api/social/accounts')
}

export function getYouTubeOAuthStatus(): Promise<YouTubeOAuthStatus> {
  return apiGet<YouTubeOAuthStatus>('/api/social/youtube/status')
}

export function startYouTubeConnect(): Promise<YouTubeConnectResponse> {
  return apiGet<YouTubeConnectResponse>('/api/social/youtube/connect')
}

export function disconnectSocialAccount(accountId: number): Promise<void> {
  return apiDelete(`/api/social/accounts/${accountId}`)
}
