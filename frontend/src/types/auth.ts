export interface AuthUser {
  id: number
  username: string
}

export interface LoginInfo {
  registration_open: boolean
  provider_contact_email: string
  message: string
}

export interface LoginResponse {
  access_token: string
  token_type: string
  user: AuthUser
}
