export type BeneficiaryOrigin = 'autocadastro' | 'voluntario'
export type BeneficiaryStatus = 'pendente' | 'aprovado' | 'entregue' | 'recusado'

export interface User {
  id: number
  nome: string
  email: string
  role: 'admin' | 'voluntario' | string
  created_at: string
}

export interface TokenResponse {
  access_token: string
  token_type: string
  user: User
}

export interface BeneficiaryPayload {
  nome: string
  nome_mae?: string
  cpf: string
  telefone: string
  email?: string
  sem_endereco_fixo?: boolean
  endereco_cep?: string
  endereco_rua?: string
  endereco_numero?: string
  endereco_bairro?: string
  endereco_complemento?: string
  maps_place_id?: string
  maps_formatted_address?: string
  maps_lat?: number
  maps_lng?: number
  dados_extras?: Record<string, string>
  observacoes?: string
  lgpd_consent?: boolean
}

export interface Beneficiary {
  id: number
  protocolo: string
  nome: string
  nome_mae: string | null
  cpf_masked: string
  telefone: string
  email: string | null
  sem_endereco_fixo: boolean
  endereco_cep: string | null
  endereco_rua: string | null
  endereco_numero: string | null
  endereco_bairro: string | null
  endereco_complemento: string | null
  maps_place_id: string | null
  maps_formatted_address: string | null
  maps_lat: number | null
  maps_lng: number | null
  dados_extras: Record<string, string>
  observacoes: string | null
  origem: BeneficiaryOrigin
  status: BeneficiaryStatus
  duplicate_score: number
  duplicate_flag: boolean
  duplicate_reasons: string[]
  duplicate_reviewed: boolean
  cadastrado_por_id: number | null
  cadastrado_por_nome: string | null
  lgpd_consent_at: string | null
  created_at: string
  updated_at: string
}

export interface BeneficiaryListResponse {
  items: Beneficiary[]
  total: number
}

export interface Stats {
  total: number
  autocadastro: number
  voluntario: number
  pendentes: number
  aprovados: number
  entregues: number
  recusados: number
  alertas_duplicidade: number
}

export interface RelatedMatch {
  id: number
  protocolo: string
  nome: string
  status: BeneficiaryStatus
  score: number
  reasons: string[]
}

export interface CheckinLookupResponse {
  beneficiary: Beneficiary
  can_deliver: boolean
  block_reason: string | null
  household_warnings: string[]
  related_matches: RelatedMatch[]
}

export interface AddressValidateResponse {
  validated: boolean
  place_id: string | null
  formatted_address: string | null
  lat: number | null
  lng: number | null
  precision: string | null
  rua: string | null
  numero: string | null
  bairro: string | null
  cep: string | null
  existing_matches: RelatedMatch[]
}

export interface ScannedCandidate {
  nome: string | null
  nome_mae: string | null
  cpf: string | null
  telefone: string | null
  email: string | null
  endereco_cep: string | null
  endereco_rua: string | null
  endereco_numero: string | null
  endereco_bairro: string | null
  endereco_complemento: string | null
  observacoes: string | null
  dados_extras: Record<string, string>
}

export interface ScanDocumentResponse {
  raw_text: string
  confidence: number
  pages_processed: intOrNumber
  primary: ScannedCandidate
  candidates: ScannedCandidate[]
  warnings: string[]
  maps_formatted_address: string | null
  maps_place_id: string | null
  maps_lat: number | null
  maps_lng: number | null
}

type intOrNumber = number
