export type LogoPosition = 'top_left' | 'top_right' | 'bottom_left' | 'bottom_right'
export type RuleActionType = 'youtube_subscribe' | 'cta_banner' | 'image_overlay' | 'logo_pop'
export type RulePosition = 'top' | 'center' | 'bottom'
export type RuleAnimation = 'fade' | 'slide_up' | 'pop'

export interface BrandSettings {
  channel_name: string
  channel_handle: string
  logo_url: string | null
  logo_position: LogoPosition
  logo_scale_pct: number
  logo_opacity: number
  logo_always_visible: boolean
  font_family: string
  font_size_vertical: number
  font_size_horizontal: number
  text_color: string
  outline_color: string
  primary_color: string
  accent_color: string
  banner_bg_color: string
  updated_at: string
}

export type BrandSettingsUpdatePayload = Omit<BrandSettings, 'logo_url' | 'updated_at'>

export interface KeywordRule {
  id: number
  enabled: boolean
  keywords: string
  action_type: RuleActionType
  display_text: string
  asset_url: string | null
  position: RulePosition
  duration_sec: number
  animation: RuleAnimation
  created_at: string
}

export type KeywordRulePayload = Omit<KeywordRule, 'id' | 'asset_url' | 'created_at'>

export interface SettingsBundle {
  brand: BrandSettings
  rules: KeywordRule[]
  available_fonts: string[]
}
