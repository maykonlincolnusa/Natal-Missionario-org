import { useEffect, useState, type FormEvent } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  Loader2,
  MapPin,
  Plus,
  ScanLine,
  ShieldCheck,
  UserCheck,
  X,
} from 'lucide-react'
import { ApiError, registerByVolunteer, validateAddress } from '../lib/api'
import { formatCEP, formatCPF, formatPhone, isValidCPF, onlyDigits } from '../lib/masks'
import type { Beneficiary, BeneficiaryPayload, RelatedMatch } from '../types'
import { DocumentScannerModal, type ScannerApplyPayload } from './DocumentScannerModal'

interface BeneficiaryFormProps {
  onSuccess: (result: Beneficiary) => void
  onBatchImported?: (importedCount: number, flaggedCount: number) => Promise<void>
  autoOpenScanner?: boolean
  onScannerOpened?: () => void
}

interface FormErrors {
  nome?: string
  cpf?: string
  telefone?: string
  email?: string
  endereco_cep?: string
  endereco_rua?: string
  endereco_numero?: string
  endereco_bairro?: string
}

export function BeneficiaryForm({
  onSuccess,
  onBatchImported,
  autoOpenScanner,
  onScannerOpened,
}: BeneficiaryFormProps) {
  const [nome, setNome] = useState('')
  const [nomeMae, setNomeMae] = useState('')
  const [cpf, setCpf] = useState('')
  const [telefone, setTelefone] = useState('')
  const [email, setEmail] = useState('')
  const [semEnderecoFixo, setSemEnderecoFixo] = useState(false)
  const [cep, setCep] = useState('')
  const [rua, setRua] = useState('')
  const [numero, setNumero] = useState('')
  const [bairro, setBairro] = useState('')
  const [complemento, setComplemento] = useState('')
  const [observacoes, setObservacoes] = useState('')
  const [dadosExtras, setDadosExtras] = useState<Record<string, string>>({})
  const [newExtraKey, setNewExtraKey] = useState('')
  const [newExtraVal, setNewExtraVal] = useState('')

  const [mapsPlaceId, setMapsPlaceId] = useState<string | null>(null)
  const [mapsFormatted, setMapsFormatted] = useState<string | null>(null)
  const [mapsLat, setMapsLat] = useState<number | null>(null)
  const [mapsLng, setMapsLng] = useState<number | null>(null)
  const [mapsMatches, setMapsMatches] = useState<RelatedMatch[]>([])
  const [validatingMaps, setValidatingMaps] = useState(false)
  const [mapsError, setMapsError] = useState<string | null>(null)

  const [scannerOpen, setScannerOpen] = useState(false)

  useEffect(() => {
    if (autoOpenScanner) {
      setScannerOpen(true)
      onScannerOpened?.()
    }
  }, [autoOpenScanner, onScannerOpened])
  const [errors, setErrors] = useState<FormErrors>({})
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  function clearMapsState() {
    setMapsPlaceId(null)
    setMapsFormatted(null)
    setMapsLat(null)
    setMapsLng(null)
    setMapsMatches([])
    setMapsError(null)
  }

  function validate(): boolean {
    const next: FormErrors = {}
    if (nome.trim().length < 3) {
      next.nome = 'Informe o nome completo.'
    }
    if (!isValidCPF(cpf)) {
      next.cpf = 'Informe um CPF válido com 11 números.'
    }
    const phoneDigits = onlyDigits(telefone)
    if (phoneDigits.length !== 10 && phoneDigits.length !== 11) {
      next.telefone = 'Informe o telefone/WhatsApp com DDD.'
    }
    if (email.trim() && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
      next.email = 'E-mail inválido. Se preferir, deixe este campo em branco.'
    }

    if (!semEnderecoFixo) {
      const cepDigits = onlyDigits(cep)
      if (cepDigits.length > 0 && cepDigits.length !== 8) {
        next.endereco_cep = 'CEP deve ter 8 números (ou deixe em branco).'
      }
      if (!rua.trim()) {
        next.endereco_rua = 'Informe a rua ou avenida.'
      }
      if (!numero.trim()) {
        next.endereco_numero = 'Informe o número (ou "S/N").'
      }
      if (!bairro.trim()) {
        next.endereco_bairro = 'Informe o bairro.'
      }
    }

    setErrors(next)
    return Object.keys(next).length === 0
  }

  function resetForm() {
    setNome('')
    setNomeMae('')
    setCpf('')
    setTelefone('')
    setEmail('')
    setSemEnderecoFixo(false)
    setCep('')
    setRua('')
    setNumero('')
    setBairro('')
    setComplemento('')
    setObservacoes('')
    setDadosExtras({})
    clearMapsState()
    setErrors({})
  }

  async function handleValidateMaps() {
    setMapsError(null)
    if (!rua.trim() || !numero.trim() || !bairro.trim()) {
      setMapsError('Preencha Rua, Número e Bairro antes de cruzar no Google Maps.')
      return
    }
    setValidatingMaps(true)
    try {
      const res = await validateAddress({
        endereco_rua: rua.trim(),
        endereco_numero: numero.trim(),
        endereco_bairro: bairro.trim(),
        endereco_cep: onlyDigits(cep) || undefined,
      })
      setMapsMatches(res.existing_matches || [])
      if (res.validated) {
        setMapsPlaceId(res.place_id)
        setMapsFormatted(res.formatted_address)
        setMapsLat(res.lat)
        setMapsLng(res.lng)
        if (res.rua) setRua(res.rua)
        if (res.bairro) setBairro(res.bairro)
        if (res.cep) setCep(formatCEP(res.cep))
      } else {
        setMapsError(
          'Google Maps não confirmou este endereço exato. Verifique o CEP ou nome da rua.',
        )
      }
    } catch (err) {
      setMapsError(
        err instanceof ApiError ? err.message : 'Erro ao consultar o Google Maps.',
      )
    } finally {
      setValidatingMaps(false)
    }
  }

  function handleApplyScan(payload: ScannerApplyPayload) {
    const c = payload.candidate
    if (c.nome) setNome(c.nome)
    if (c.nome_mae) setNomeMae(c.nome_mae)
    if (c.cpf) setCpf(formatCPF(c.cpf))
    if (c.telefone) setTelefone(formatPhone(c.telefone))
    if (c.email) setEmail(c.email)
    if (c.endereco_cep) setCep(formatCEP(c.endereco_cep))
    if (c.endereco_rua) {
      setSemEnderecoFixo(false)
      setRua(c.endereco_rua)
    }
    if (c.endereco_numero) setNumero(c.endereco_numero)
    if (c.endereco_bairro) setBairro(c.endereco_bairro)
    if (c.endereco_complemento) setComplemento(c.endereco_complemento)
    if (c.observacoes) setObservacoes(c.observacoes)
    if (c.dados_extras) setDadosExtras(c.dados_extras)
    setMapsPlaceId(payload.mapsPlaceId)
    setMapsFormatted(payload.mapsFormattedAddress)
    setMapsLat(payload.mapsLat)
    setMapsLng(payload.mapsLng)
    setMapsMatches([])
    setErrors({})
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setSubmitError(null)
    if (!validate()) return

    const payload: BeneficiaryPayload = {
      nome: nome.trim(),
      nome_mae: nomeMae.trim() || undefined,
      cpf: onlyDigits(cpf),
      telefone: onlyDigits(telefone),
      email: email.trim() || undefined,
      sem_endereco_fixo: semEnderecoFixo,
      endereco_cep: semEnderecoFixo ? undefined : onlyDigits(cep) || undefined,
      endereco_rua: semEnderecoFixo ? undefined : rua.trim() || undefined,
      endereco_numero: semEnderecoFixo ? undefined : numero.trim() || undefined,
      endereco_bairro: semEnderecoFixo ? undefined : bairro.trim() || undefined,
      endereco_complemento: semEnderecoFixo ? undefined : complemento.trim() || undefined,
      maps_place_id: semEnderecoFixo ? undefined : mapsPlaceId || undefined,
      maps_formatted_address: semEnderecoFixo ? undefined : mapsFormatted || undefined,
      maps_lat: semEnderecoFixo ? undefined : mapsLat ?? undefined,
      maps_lng: semEnderecoFixo ? undefined : mapsLng ?? undefined,
      dados_extras: dadosExtras,
      observacoes: observacoes.trim() || undefined,
      lgpd_consent: true,
    }

    setSubmitting(true)
    try {
      const result = await registerByVolunteer(payload)
      resetForm()
      onSuccess(result)
    } catch (err) {
      if (err instanceof ApiError) {
        setSubmitError(err.message)
      } else {
        setSubmitError('Erro de conexão com o servidor. Tente novamente.')
      }
    } finally {
      setSubmitting(false)
    }
  }

  const inputClass =
    'w-full min-h-[48px] rounded-xl border border-stone-300 bg-white px-4 py-3 text-base text-stone-900 placeholder:text-stone-400 focus:border-[#1B4332] focus:outline-none focus:ring-2 focus:ring-[#1B4332]/20 transition'

  return (
    <>
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-emerald-200 bg-emerald-50/70 p-4">
        <div>
          <p className="text-sm font-bold text-[#1B4332]">Tem uma ficha de papel ou documento?</p>
          <p className="text-xs text-stone-600">
            Tire uma foto ou envie um PDF para preencher os campos e dados extras automaticamente.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setScannerOpen(true)}
          className="inline-flex items-center gap-2 rounded-xl bg-[#1B4332] px-4 py-2.5 text-sm font-bold text-white shadow-sm hover:bg-[#143326] transition cursor-pointer"
        >
          <ScanLine className="h-4 w-4" />
          Escanear Ficha / Documento
        </button>
      </div>

      <form onSubmit={handleSubmit} className="space-y-5" noValidate>
        {submitError && (
          <div
            role="alert"
            className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm font-medium text-red-800"
          >
            {submitError}
          </div>
        )}

        <div>
          <label htmlFor="nome-beneficiario" className="mb-1.5 block text-sm font-semibold text-stone-800">
            Nome completo <span className="text-red-700">*</span>
          </label>
          <input
            id="nome-beneficiario"
            type="text"
            autoComplete="name"
            placeholder="Ex.: Maria Aparecida da Silva"
            value={nome}
            onChange={(e) => setNome(e.target.value)}
            className={inputClass}
            required
          />
          {errors.nome && <p className="mt-1.5 text-sm font-medium text-red-700">{errors.nome}</p>}
        </div>

        <div>
          <label htmlFor="mae-beneficiario" className="mb-1.5 block text-sm font-semibold text-stone-800">
            Nome da mãe <span className="text-xs font-normal text-stone-500">(opcional — ajuda a evitar duplicidade familiar)</span>
          </label>
          <input
            id="mae-beneficiario"
            type="text"
            placeholder="Ex.: Francisca das Dores Silva"
            value={nomeMae}
            onChange={(e) => setNomeMae(e.target.value)}
            className={inputClass}
          />
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="cpf-beneficiario" className="mb-1.5 block text-sm font-semibold text-stone-800">
              CPF <span className="text-red-700">*</span>
            </label>
            <input
              id="cpf-beneficiario"
              type="text"
              inputMode="numeric"
              placeholder="000.000.000-00"
              value={cpf}
              onChange={(e) => setCpf(formatCPF(e.target.value))}
              className={inputClass}
              required
            />
            <p className="mt-1 text-xs text-stone-500">Protegido por criptografia; 1 cesta por família.</p>
            {errors.cpf && <p className="mt-1 text-sm font-medium text-red-700">{errors.cpf}</p>}
          </div>

          <div>
            <label htmlFor="tel-beneficiario" className="mb-1.5 block text-sm font-semibold text-stone-800">
              Telefone / WhatsApp <span className="text-red-700">*</span>
            </label>
            <input
              id="tel-beneficiario"
              type="tel"
              inputMode="numeric"
              autoComplete="tel"
              placeholder="(11) 99999-9999"
              value={telefone}
              onChange={(e) => setTelefone(formatPhone(e.target.value))}
              className={inputClass}
              required
            />
            <p className="mt-1 text-xs text-stone-500">Para contato sobre a retirada/entrega.</p>
            {errors.telefone && (
              <p className="mt-1 text-sm font-medium text-red-700">{errors.telefone}</p>
            )}
          </div>
        </div>

        <div>
          <label htmlFor="email-beneficiario" className="mb-1.5 block text-sm font-semibold text-stone-800">
            E-mail <span className="text-xs font-normal text-stone-500">(opcional)</span>
          </label>
          <input
            id="email-beneficiario"
            type="email"
            autoComplete="email"
            placeholder="email@exemplo.com"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className={inputClass}
          />
          {errors.email && <p className="mt-1.5 text-sm font-medium text-red-700">{errors.email}</p>}
        </div>

        <div className="rounded-2xl border border-stone-200 bg-stone-50/70 p-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="flex items-center gap-2 text-sm font-bold text-[#1B4332]">
              <MapPin className="h-4 w-4" />
              Endereço da família {!semEnderecoFixo && <span className="text-red-700">*</span>}
            </span>

            <label className="inline-flex items-center gap-2 rounded-lg border border-stone-300 bg-white px-3 py-1.5 text-xs font-semibold text-stone-700 cursor-pointer">
              <input
                type="checkbox"
                checked={semEnderecoFixo}
                onChange={(e) => {
                  setSemEnderecoFixo(e.target.checked)
                  clearMapsState()
                }}
                className="h-4 w-4 rounded border-stone-300 text-[#1B4332] focus:ring-[#1B4332]"
              />
              Não possuo endereço fixo
            </label>
          </div>

          {semEnderecoFixo ? (
            <p className="text-xs text-stone-600">
              Cadastro marcado como sem endereço fixo. Use as observações abaixo se houver ponto de referência.
            </p>
          ) : (
            <>
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-6">
                <div className="sm:col-span-2">
                  <label htmlFor="cep-beneficiario" className="mb-1 block text-xs font-semibold text-stone-700">
                    CEP <span className="font-normal text-stone-400">(opcional)</span>
                  </label>
                  <input
                    id="cep-beneficiario"
                    type="text"
                    inputMode="numeric"
                    placeholder="00000-000"
                    value={cep}
                    onChange={(e) => {
                      setCep(formatCEP(e.target.value))
                      clearMapsState()
                    }}
                    className={inputClass}
                  />
                  {errors.endereco_cep && (
                    <p className="mt-1 text-xs font-medium text-red-700">{errors.endereco_cep}</p>
                  )}
                </div>

                <div className="sm:col-span-4">
                  <label htmlFor="rua-beneficiario" className="mb-1 block text-xs font-semibold text-stone-700">
                    Rua / Avenida <span className="text-red-700">*</span>
                  </label>
                  <input
                    id="rua-beneficiario"
                    type="text"
                    placeholder="Ex.: Rua das Flores"
                    value={rua}
                    onChange={(e) => {
                      setRua(e.target.value)
                      clearMapsState()
                    }}
                    className={inputClass}
                    required={!semEnderecoFixo}
                  />
                  {errors.endereco_rua && (
                    <p className="mt-1 text-xs font-medium text-red-700">{errors.endereco_rua}</p>
                  )}
                </div>

                <div className="sm:col-span-2">
                  <label htmlFor="num-beneficiario" className="mb-1 block text-xs font-semibold text-stone-700">
                    Número <span className="text-red-700">*</span>
                  </label>
                  <input
                    id="num-beneficiario"
                    type="text"
                    placeholder="Ex.: 120 ou S/N"
                    value={numero}
                    onChange={(e) => {
                      setNumero(e.target.value)
                      clearMapsState()
                    }}
                    className={inputClass}
                    required={!semEnderecoFixo}
                  />
                  {errors.endereco_numero && (
                    <p className="mt-1 text-xs font-medium text-red-700">{errors.endereco_numero}</p>
                  )}
                </div>

                <div className="sm:col-span-2">
                  <label htmlFor="bairro-beneficiario" className="mb-1 block text-xs font-semibold text-stone-700">
                    Bairro <span className="text-red-700">*</span>
                  </label>
                  <input
                    id="bairro-beneficiario"
                    type="text"
                    placeholder="Ex.: Centro"
                    value={bairro}
                    onChange={(e) => {
                      setBairro(e.target.value)
                      clearMapsState()
                    }}
                    className={inputClass}
                    required={!semEnderecoFixo}
                  />
                  {errors.endereco_bairro && (
                    <p className="mt-1 text-xs font-medium text-red-700">{errors.endereco_bairro}</p>
                  )}
                </div>

                <div className="sm:col-span-2">
                  <label htmlFor="comp-beneficiario" className="mb-1 block text-xs font-semibold text-stone-700">
                    Complemento <span className="font-normal text-stone-400">(opcional)</span>
                  </label>
                  <input
                    id="comp-beneficiario"
                    type="text"
                    placeholder="Casa 2, Fundos..."
                    value={complemento}
                    onChange={(e) => setComplemento(e.target.value)}
                    className={inputClass}
                  />
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                <button
                  type="button"
                  disabled={validatingMaps}
                  onClick={() => void handleValidateMaps()}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-[#1B4332] bg-white px-3.5 py-2 text-xs font-bold text-[#1B4332] hover:bg-emerald-50 disabled:opacity-60 transition cursor-pointer"
                >
                  {validatingMaps ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <MapPin className="h-3.5 w-3.5" />
                  )}
                  Cruzar Endereço no Google Maps
                </button>

                {mapsFormatted && (
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-100 px-3 py-1 text-xs font-semibold text-[#1B4332]">
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    {mapsFormatted}
                  </span>
                )}
              </div>

              {mapsError && (
                <p className="text-xs font-medium text-amber-800">{mapsError}</p>
              )}

              {mapsMatches.length > 0 && (
                <div className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950">
                  <div className="flex items-center gap-1.5 font-bold text-amber-900">
                    <AlertTriangle className="h-4 w-4 text-amber-700" />
                    Atenção: já existe cadastro neste local/endereço!
                  </div>
                  <ul className="mt-1 list-disc pl-4 space-y-0.5">
                    {mapsMatches.map((m) => (
                      <li key={m.id}>
                        <strong>{m.protocolo}</strong> ({m.nome} — {m.status}): {m.reasons.join(', ')}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </>
          )}
        </div>

        <div className="rounded-2xl border border-stone-200 bg-stone-50/70 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-extrabold uppercase tracking-wide text-stone-600">
              Dados Complementares da Ficha ({Object.keys(dadosExtras).length})
            </span>
          </div>

          {Object.keys(dadosExtras).length > 0 && (
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {Object.entries(dadosExtras).map(([k, v]) => (
                <div key={k} className="flex items-center gap-1.5">
                  <span className="min-w-[96px] truncate text-xs font-bold text-stone-700" title={k}>
                    {k}:
                  </span>
                  <input
                    type="text"
                    value={v}
                    onChange={(e) => setDadosExtras({ ...dadosExtras, [k]: e.target.value })}
                    className="flex-1 rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-xs"
                  />
                  <button
                    type="button"
                    onClick={() => {
                      const next = { ...dadosExtras }
                      delete next[k]
                      setDadosExtras(next)
                    }}
                    className="rounded p-1 text-stone-400 hover:text-red-700 cursor-pointer"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
            </div>
          )}

          <div className="flex flex-wrap gap-2">
            <input
              type="text"
              placeholder="Campo extra (ex.: NIS, Moradores)"
              value={newExtraKey}
              onChange={(e) => setNewExtraKey(e.target.value)}
              className="w-48 rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-xs"
            />
            <input
              type="text"
              placeholder="Valor"
              value={newExtraVal}
              onChange={(e) => setNewExtraVal(e.target.value)}
              className="flex-1 min-w-[140px] rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-xs"
            />
            <button
              type="button"
              onClick={() => {
                if (!newExtraKey.trim() || !newExtraVal.trim()) return
                setDadosExtras({
                  ...dadosExtras,
                  [newExtraKey.trim()]: newExtraVal.trim(),
                })
                setNewExtraKey('')
                setNewExtraVal('')
              }}
              className="inline-flex items-center gap-1 rounded-lg border border-stone-300 bg-white px-3 py-1.5 text-xs font-bold text-stone-700 hover:bg-stone-100 cursor-pointer"
            >
              <Plus className="h-3.5 w-3.5" />
              Adicionar campo
            </button>
          </div>
        </div>

        <div>
          <label htmlFor="obs-beneficiario" className="mb-1.5 block text-sm font-semibold text-stone-800">
            Observações <span className="text-xs font-normal text-stone-500">(opcional)</span>
          </label>
          <textarea
            id="obs-beneficiario"
            rows={3}
            placeholder="Ex.: Ponto de referência ou necessidade especial..."
            value={observacoes}
            onChange={(e) => setObservacoes(e.target.value)}
            className="w-full rounded-xl border border-stone-300 bg-white px-4 py-3 text-base text-stone-900 placeholder:text-stone-400 focus:border-[#1B4332] focus:outline-none focus:ring-2 focus:ring-[#1B4332]/20 transition"
          />
        </div>

        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50/60 px-4 py-3 text-xs text-stone-700">
          <ShieldCheck className="h-4 w-4 shrink-0 text-[#1B4332]" />
          <span>
            Dados protegidos por criptografia (LGPD) e cruzados automaticamente com Google Maps e Machine Learning contra duplicidade familiar.
          </span>
        </div>

        <button
          type="submit"
          disabled={submitting}
          className="flex w-full min-h-[52px] items-center justify-center gap-2 rounded-xl bg-[#1B4332] px-6 py-3.5 text-base font-bold text-white shadow-sm hover:bg-[#143326] focus:outline-none focus:ring-4 focus:ring-[#1B4332]/30 disabled:opacity-60 transition cursor-pointer"
        >
          {submitting ? (
            <>
              <Loader2 className="h-5 w-5 animate-spin" />
              Salvando cadastro...
            </>
          ) : (
            <>
              <UserCheck className="h-5 w-5" />
              Salvar cadastro
            </>
          )}
        </button>
      </form>

      <DocumentScannerModal
        open={scannerOpen}
        onClose={() => setScannerOpen(false)}
        onApplyCandidate={handleApplyScan}
        onBatchImported={async (importedCount, flaggedCount) => {
          if (onBatchImported) {
            await onBatchImported(importedCount, flaggedCount)
          }
        }}
      />
    </>
  )
}
