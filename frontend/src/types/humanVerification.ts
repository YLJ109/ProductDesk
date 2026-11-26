export interface HumanChallenge {
  challenge_id: string
  background_image: string
  piece_image: string
  image_width: number
  image_height: number
  piece_width: number
  piece_top: number
  expires_in: number
}

export interface HumanVerifyRequest {
  email: string
  challenge_id: string
  distance: number // 原图横坐标，与页面显示尺寸无关。
  duration_ms: number
}

export interface HumanVerifyResponse {
  verification_token: string
  expires_in: number
}
