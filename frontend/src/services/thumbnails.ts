import { apiDelete, apiPost, apiPostForm } from '@/services/api'
import type { IllustrationPosition, RenderItem, ThumbnailTemplate } from '@/types/flow'

export interface GenerateThumbnailOptions {
  renderId: number
  template: ThumbnailTemplate
  headline: string
  timestampSec: number
  removeBg: boolean
  showLogo: boolean
  useFrameBg: boolean
  illustrationPosition: IllustrationPosition
  illustrationScalePct: number
  accentColor?: string
  subjectImage?: File | null
  illustrationImage?: File | null
}

export function generateRenderThumbnail(options: GenerateThumbnailOptions): Promise<RenderItem> {
  const form = new FormData()
  form.append('template', options.template)
  form.append('headline', options.headline)
  form.append('timestamp_sec', String(options.timestampSec))
  // "1"/"0" evita ambigüedad de bool en FormData (p. ej. string "false" mal interpretado).
  form.append('remove_bg', options.removeBg ? 'true' : 'false')
  form.append('show_logo', options.showLogo ? 'true' : 'false')
  form.append('use_frame_bg', options.useFrameBg ? 'true' : 'false')
  form.append('illustration_position', options.illustrationPosition)
  form.append('illustration_scale_pct', String(options.illustrationScalePct))
  if (options.accentColor) {
    form.append('accent_color', options.accentColor)
  }
  if (options.subjectImage) {
    form.append('subject_image', options.subjectImage)
  }
  if (options.illustrationImage) {
    form.append('illustration_image', options.illustrationImage)
  }
  return apiPostForm<RenderItem>(`/api/renders/${options.renderId}/thumbnail`, form)
}

export function deleteRenderThumbnail(renderId: number): Promise<void> {
  return apiDelete(`/api/renders/${renderId}/thumbnail`)
}

export function suggestRenderThumbnailTexts(renderId: number): Promise<{ suggestions: string[] }> {
  return apiPost<{ suggestions: string[] }>(`/api/renders/${renderId}/thumbnail/suggest`, {})
}
