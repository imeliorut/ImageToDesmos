export const ACCEPTED_TYPES = ['image/png', 'image/jpeg', 'image/webp', 'image/bmp']

/** Returns a user-facing problem description, or null if the file can be uploaded. */
export function validateImage(file: File, maxUploadMb: number): string | null {
  if (!ACCEPTED_TYPES.includes(file.type)) return 'Please choose a PNG, JPEG, WebP or BMP image.'
  if (file.size > maxUploadMb * 1024 * 1024) return `Images must be smaller than ${maxUploadMb} MB.`
  return null
}
