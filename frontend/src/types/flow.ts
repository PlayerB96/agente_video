export type NodeKey = 'start' | 'ytdlp' | 'whisper' | 'openai' | 'render' | 'end'

export type NodeState = 'idle' | 'running' | 'done' | 'error'

export type RunStatus = 'pending' | 'running' | 'completed' | 'failed'

export type PlatformKey = 'youtube_shorts' | 'tiktok' | 'instagram_reels' | 'youtube_landscape' | 'square'

export type FramingMode = 'blur_bg' | 'center_crop'

export type FlowMode = 'clips' | 'long_form'

export type RenderKind = 'clip' | 'long_form'

export type LongTransition = 'cut' | 'crossfade' | 'fade_black'

export type TargetMinutes = 5 | 10 | 15

export type ThumbnailTemplate = 'split_highlight' | 'alert_banner' | 'clean_center' | 'frame_classic'

export type IllustrationPosition = 'top_left' | 'bottom_left' | 'top_right' | 'bottom_right' | 'center_left'

export interface ThumbnailConfig {
  template: ThumbnailTemplate
  headline: string
  timestamp_sec: number
  remove_bg: boolean
  show_logo: boolean
  use_frame_bg?: boolean
  illustration_position: IllustrationPosition
  illustration_scale_pct: number
  accent_color?: string
  has_custom_subject?: boolean
  has_illustration?: boolean
}

export interface FlowRun {
  id: string
  status: RunStatus
  source_url: string
  instructions: string
  max_clips: number
  platform: PlatformKey
  framing_mode: FramingMode
  burn_subtitles: boolean
  apply_brand_config: boolean
  mode: FlowMode
  target_minutes: number | null
  transition: LongTransition
  error: string | null
  created_at: string
  updated_at: string
}

export interface FlowSegment {
  order_index: number
  title: string
  start_sec: number
  end_sec: number
}

export interface FlowStep {
  id: number
  node_key: NodeKey
  status: NodeState
  message: string
  duration_ms: number | null
  created_at: string
}

export interface FlowRunDetail {
  run: FlowRun
  steps: FlowStep[]
  segments: FlowSegment[]
}

export interface FlowRunPayload {
  source_url: string
  instructions: string
  max_clips: number
}

export interface RenderItem {
  id: number
  run_id: string
  title: string
  start_sec: number
  end_sec: number
  size_bytes: number
  created_at: string
  url: string
  kind: RenderKind
  platform?: string | null
  mode?: string | null
  thumbnail_url: string | null
  thumbnail_config: ThumbnailConfig | null
  youtube_video_id?: string | null
  youtube_url?: string | null
  youtube_published_at?: string | null
}

export interface ActiveFlowItem {
  id: string
  status: RunStatus
  source_url: string
  platform: PlatformKey
  max_clips: number
  rendered_clips: number
  current_step: NodeKey | null
  current_message: string
  created_at: string
}

export interface RenderEventData {
  id: number
  run_id: string
  title: string
  start_sec: number
  end_sec: number
  size_bytes: number
  url: string
  kind: RenderKind
}

export type FlowEvent =
  | { seq: number; run_id: string; type: 'run'; status: RunStatus; error?: string | null }
  | {
      seq: number
      run_id: string
      type: 'step'
      node_key: NodeKey
      status: Exclude<NodeState, 'idle'>
      message: string
      duration_ms?: number
    }
  | { seq: number; run_id: string; type: 'render'; render: RenderEventData }
  | {
      seq: number
      run_id: string
      type: 'progress'
      node_key: NodeKey
      clip_index: number
      clip_total: number
      percent: number
    }
