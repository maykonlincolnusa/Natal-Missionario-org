import type {
  AddressValidateResponse,
  Beneficiary,
  BeneficiaryListResponse,
  BeneficiaryPayload,
  BeneficiaryStatus,
  CheckinLookupResponse,
  ScanDocumentResponse,
  Stats,
  TokenResponse,
  User,
} from '../types'

export class ApiError extends Error {
  status: number

  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers)
  const isFormData = typeof FormData !== 'undefined' && options.body instanceof FormData
  if (options.body && !isFormData && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  const method = (options.method || 'GET').toUpperCase()
  if (method !== 'GET' && method !== 'HEAD' && method !== 'OPTIONS') {
    headers.set('X-Requested-With', 'XMLHttpRequest')
  }

  const res = await fetch(path, {
    ...options,
    headers,
    credentials: 'include',
  })

  if (!res.ok) {
    let message = 'Não foi possível concluir a solicitação.'
    try {
      const data = await res.json()
      if (typeof data?.detail === 'string') {
        message = data.detail
      } else if (Array.isArray(data?.detail) && data.detail[0]?.msg) {
        message = String(data.detail[0].msg).replace(/^Value error,\s*/i, '')
      }
    } catch {
      // keep fallback message
    }
    throw new ApiError(message, res.status)
  }

  if (res.status === 204) {
    return undefined as T
  }
  return (await res.json()) as T
}

export async function login(email: string, password: string): Promise<TokenResponse> {
  return request<TokenResponse>('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  })
}

export async function logout(): Promise<void> {
  return request<void>('/api/auth/logout', { method: 'POST' })
}

export async function getMe(): Promise<User> {
  return request<User>('/api/auth/me')
}

export async function changePassword(
  currentPassword: string,
  newPassword: string,
): Promise<void> {
  return request<void>('/api/auth/change-password', {
    method: 'POST',
    body: JSON.stringify({
      current_password: currentPassword,
      new_password: newPassword,
    }),
  })
}

export async function registerByVolunteer(payload: BeneficiaryPayload): Promise<Beneficiary> {
  return request<Beneficiary>('/api/beneficiaries', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function validateAddress(payload: {
  endereco_rua: string
  endereco_numero: string
  endereco_bairro: string
  endereco_cep?: string
  cidade?: string
}): Promise<AddressValidateResponse> {
  return request<AddressValidateResponse>('/api/beneficiaries/address/validate', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function scanDocument(files: File[]): Promise<ScanDocumentResponse> {
  const form = new FormData()
  for (const file of files) {
    form.append('files', file)
  }
  return request<ScanDocumentResponse>('/api/beneficiaries/scan-document', {
    method: 'POST',
    body: form,
  })
}

export async function listBeneficiaries(params: {
  q?: string
  status?: BeneficiaryStatus | ''
  only_duplicates?: boolean
}): Promise<BeneficiaryListResponse> {
  const qs = new URLSearchParams()
  if (params.q?.trim()) qs.set('q', params.q.trim())
  if (params.status) qs.set('status', params.status)
  if (params.only_duplicates) qs.set('only_duplicates', 'true')
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  return request<BeneficiaryListResponse>(`/api/beneficiaries${suffix}`)
}

export async function getStats(): Promise<Stats> {
  return request<Stats>('/api/beneficiaries/stats')
}

export async function updateBeneficiaryStatus(
  id: number,
  status: BeneficiaryStatus,
  observacoes?: string,
  duplicateReviewed?: boolean,
): Promise<Beneficiary> {
  return request<Beneficiary>(`/api/beneficiaries/${id}`, {
    method: 'PATCH',
    body: JSON.stringify({
      status,
      observacoes,
      duplicate_reviewed: duplicateReviewed,
    }),
  })
}

export async function lookupCheckin(q: string): Promise<CheckinLookupResponse> {
  const qs = new URLSearchParams({ q: q.trim() })
  return request<CheckinLookupResponse>(`/api/beneficiaries/checkin?${qs.toString()}`)
}

export async function deliverBasket(id: number, forceOverride = false): Promise<Beneficiary> {
  return request<Beneficiary>(`/api/beneficiaries/${id}/deliver`, {
    method: 'POST',
    body: JSON.stringify({ force_override: forceOverride }),
  })
}

export async function retrainMlModel(): Promise<{
  algorithm: string
  mode: string
  real_samples: number
}> {
  return request('/api/beneficiaries/ml/retrain', { method: 'POST' })
}

export async function deleteBeneficiary(id: number): Promise<void> {
  return request<void>(`/api/beneficiaries/${id}`, { method: 'DELETE' })
}

export async function downloadCsv(): Promise<void> {
  const res = await fetch('/api/beneficiaries/export.csv', {
    credentials: 'include',
  })
  if (!res.ok) {
    throw new ApiError('Erro ao exportar planilha CSV.', res.status)
  }
  const blob = await res.blob()
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = 'natal-missionario-cadastros.csv'
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}
