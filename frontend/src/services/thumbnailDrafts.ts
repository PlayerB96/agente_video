/** Borradores de imagen de miniatura en memoria (sesión). No sube a R2. */

export type SubjectMode = 'frame' | 'upload'

export interface ThumbnailDraft {
  subjectFile: File | null
  illustrationFile: File | null
  subjectMode: SubjectMode
}

const drafts = new Map<number, ThumbnailDraft>()

export function getThumbnailDraft(renderId: number): ThumbnailDraft | null {
  return drafts.get(renderId) ?? null
}

export function saveThumbnailDraft(renderId: number, draft: ThumbnailDraft): void {
  drafts.set(renderId, {
    subjectFile: draft.subjectFile,
    illustrationFile: draft.illustrationFile,
    subjectMode: draft.subjectMode,
  })
}

export function clearThumbnailDraft(renderId: number): void {
  drafts.delete(renderId)
}
