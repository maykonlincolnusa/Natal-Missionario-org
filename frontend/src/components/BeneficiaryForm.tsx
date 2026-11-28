import { useState, type FormEvent } from 'react'
import { Loader2, MapPin, ShieldCheck, UserCheck } from 'lucide-react'
import { ApiError, registerByVolunteer } from '../lib/api'
import { formatCEP, formatCPF, formatPhone, isValidCPF, onlyDigits } from '../lib/masks'
import type { Beneficiary, BeneficiaryPayload } from '../types'

interface BeneficiaryFormProps {
  onSuccess: (result: Beneficiary) => void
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

export function BeneficiaryForm({ onSuccess }: BeneficiaryFormProps) {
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

  const [errors, setErrors] = useState<FormErrors>({})
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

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
              onChange={(e) => setSemEnderecoFixo(e.target.checked)}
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
                onChange={(e) => setCep(formatCEP(e.target.value))}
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
                onChange={(e) => setRua(e.target.value)}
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
                onChange={(e) => setNumero(e.target.value)}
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
                onChange={(e) => setBairro(e.target.value)}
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
        )}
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
          Dados protegidos por criptografia (LGPD) e verificados automaticamente contra duplicidade familiar.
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
  )
}
