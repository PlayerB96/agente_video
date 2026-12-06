import { apiDelete, apiGet, apiPost, apiPostForm, withAuthToken } from '@/services/api'
import type {
  ActiveFlowItem,
  FlowEvent,
  FlowRun,
  FlowRunDetail,
  FlowMode,
  FlowRunPayload,
  FramingMode,
  LongTransition,
  PlatformKey,
  RenderItem,
  TargetMinutes,
} from '@/types/flow'

export function createFlowRun(payload: FlowRunPayload): Promise<FlowRun> {
  return apiPost<FlowRun>('/api/flows/run', payload)
}

export interface FlowUploadOptions {
  video: File
  instructions: string
  maxClips: number
  platform: PlatformKey
  framingMode: FramingMode
  burnSubtitles: boolean
  applyBrandConfig: boolean
  mode?: FlowMode
  targetMinutes?: TargetMinutes
  transition?: LongTransition
}

export function createFlowUploadRun(options: FlowUploadOptions): Promise<FlowRun> {
  const formData = new FormData()
  formData.append('video', options.video)
  formData.append('instructions', options.instructions)
  formData.append('max_clips', String(options.maxClips))
  formData.append('platform', options.platform)
  formData.append('framing_mode', options.framingMode)
  formData.append('burn_subtitles', String(options.burnSubtitles))
  formData.append('apply_brand_config', String(options.applyBrandConfig))
  formData.append('mode', options.mode ?? 'clips')
  if (options.mode === 'long_form') {
    formData.append('target_minutes', String(options.targetMinutes ?? 10))
    formData.append('transition', options.transition ?? 'cut')
  }
  return apiPostForm<FlowRun>('/api/flows/run-upload', formData)
}

export function getFlowDetail(runId: string): Promise<FlowRunDetail> {
  return apiGet<FlowRunDetail>(`/api/flows/${runId}`)
}

export function listRenders(): Promise<RenderItem[]> {
  return apiGet<RenderItem[]>('/api/renders')
}

export function listActiveFlows(): Promise<ActiveFlowItem[]> {
  return apiGet<ActiveFlowItem[]>('/api/flows/active')
}

export function deleteRender(renderId: number): Promise<void> {
  return apiDelete(`/api/renders/${renderId}`)
}

/** Stream global de cambios (clips nuevos, progreso y estado de cualquier ejecución). Cerrar al salir. */
export function openRenderEvents(onEvent: (event: FlowEvent) => void): EventSource {
  const source = new EventSource(withAuthToken('/api/renders/events'))
  source.onmessage = (message: MessageEvent<string>) => {
    onEvent(JSON.parse(message.data) as FlowEvent)
  }
  return source
}

/** Abre el stream SSE de una ejecución. El llamador debe cerrar el EventSource. */
export function openFlowEvents(
  runId: string,
  onEvent: (event: FlowEvent) => void,
  onConnectionError: () => void,
): EventSource {
  const source = new EventSource(withAuthToken(`/api/flows/${runId}/events`))
  source.onmessage = (message: MessageEvent<string>) => {
    onEvent(JSON.parse(message.data) as FlowEvent)
  }
  source.onerror = () => {
    onConnectionError()
  }
  return source
}
