import { apiPost } from '@/services/api'
import type { RenderItem } from '@/types/flow'
import type {
  ShareFormat,
  YouTubeSharePayload,
  YouTubeShareResult,
  YouTubeShareSuggest,
} from '@/types/youtubeShare'

export function suggestYouTubeShare(
  renderId: number,
  format?: ShareFormat | null,
): Promise<YouTubeShareSuggest> {
  return apiPost<YouTubeShareSuggest>(`/api/renders/${renderId}/share/youtube/suggest`, {
    format: format ?? null,
  })
}

export function shareRenderToYouTube(
  renderId: number,
  payload: YouTubeSharePayload,
): Promise<YouTubeShareResult> {
  return apiPost<YouTubeShareResult>(`/api/renders/${renderId}/share/youtube`, payload)
}

export function markRenderYouTubePublished(
  renderId: number,
  options?: { watch_url?: string | null; video_id?: string | null },
): Promise<RenderItem> {
  return apiPost<RenderItem>(`/api/renders/${renderId}/share/youtube/mark`, {
    watch_url: options?.watch_url ?? null,
    video_id: options?.video_id ?? null,
  })
}

export function isYouTubePublished(item: Pick<RenderItem, 'youtube_video_id' | 'youtube_published_at'>): boolean {
  return Boolean(item.youtube_video_id || item.youtube_published_at)
}
