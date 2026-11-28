import { useState, type FormEvent } from 'react'
import { AlertTriangle, CheckCircle2, Loader2, PackageCheck, Search, ShieldAlert } from 'lucide-react'
import { ApiError, deliverBasket, lookupCheckin } from '../lib/api'
import { formatPhone } from '../lib/masks'
import type { CheckinLookupResponse } from '../types'

interface CheckinPanelProps {
  isAdmin: boolean
  onDelivered: () => Promise<void>
}

export function CheckinPanel({ isAdmin, onDelivered }: CheckinPanelProps) {
  const [query, setQuery] = useState('')
  const [searching, setSearching] = useState(false)
  const [delivering, setDelivering] = useState(false)
  const [result, setResult] = useState<CheckinLookupResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [successMsg, setSuccessMsg] = useState<string | null>(null)

  async function handleLookup(e: FormEvent) {
    e.preventDefault()
    if (query.trim().length < 3) return
    setSearching(true)
    setError(null)
    setSuccessMsg(null)
    setResult(null)
    try {
      const res = await lookupCheckin(query.trim())
      setResult(res)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Erro ao consultar cadastro.')
    } finally {
      setSearching(false)
    }
  }

  async function handleDeliver(forceOverride = false) {
    if (!result) return
    if (
      forceOverride &&
      !window.confirm(
        'Tem certeza que deseja liberar uma entrega excepcional mesmo havendo cesta já entregue no mesmo grupo familiar?',
      )
    ) {
      return
    }
    setDelivering(true)
    setError(null)
    try {
      const updated = await deliverBasket(result.beneficiary.id, forceOverride)
      setSuccessMsg(
        `Entrega confirmada para ${updated.nome} (Protocolo ${updated.protocolo})!`,
      )
      setResult(null)
      setQuery('')
      await onDelivered()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Erro ao registrar entrega.')
    } finally {
      setDelivering(false)
    }
  }

  const isHouseholdBlock = Boolean(
    result &&
      !result.can_deliver &&
      result.beneficiary.status !== 'entregue' &&
      result.beneficiary.status !== 'recusado',
  )

  return (
    <div className="mx-auto max-w-2xl space-y-5">
      <div className="rounded-3xl border border-stone-200 bg-white p-6 shadow-sm">
        <h2 className="text-lg font-bold text-stone-900">Check-in no Dia da Entrega</h2>
        <p className="mt-1 text-sm text-stone-600">
          Digite o <strong>CPF completo</strong> ou o <strong>Protocolo</strong> (ex.: NM-2026-0001) para conferir se a família já retirou cesta.
        </p>

        <form onSubmit={handleLookup} className="mt-4 flex flex-col gap-2.5 sm:flex-row">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-stone-400" />
            <input
              type="text"
              placeholder="CPF (11 números) ou Protocolo..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              className="w-full min-h-[48px] rounded-xl border border-stone-300 bg-stone-50 pl-10 pr-4 text-base text-stone-900 focus:border-[#1B4332] focus:bg-white focus:outline-none"
            />
          </div>
          <button
            type="submit"
            disabled={searching || query.trim().length < 3}
            className="inline-flex min-h-[48px] items-center justify-center gap-2 rounded-xl bg-[#1B4332] px-6 py-3 text-sm font-bold text-white hover:bg-[#143326] disabled:opacity-60 transition cursor-pointer"
          >
            {searching ? <Loader2 className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />}
            Consultar
          </button>
        </form>
      </div>

      {successMsg && (
        <div className="flex items-center gap-3 rounded-2xl border border-emerald-200 bg-emerald-50 p-4 text-sm font-semibold text-emerald-950">
          <CheckCircle2 className="h-5 w-5 shrink-0 text-[#1B4332]" />
          {successMsg}
        </div>
      )}

      {error && (
        <div className="rounded-2xl border border-red-200 bg-red-50 p-4 text-sm font-medium text-red-800">
          {error}
        </div>
      )}

      {result && (
        <div
          className={`rounded-3xl border-2 bg-white p-6 shadow-sm ${
            !result.can_deliver
              ? 'border-red-300'
              : result.household_warnings.length > 0
                ? 'border-amber-300'
                : 'border-emerald-300'
          }`}
        >
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <span className="inline-block rounded-md bg-stone-100 px-2.5 py-0.5 font-mono text-xs font-bold text-stone-700">
                {result.beneficiary.protocolo}
              </span>
              <h3 className="mt-1.5 text-xl font-extrabold text-stone-900">
                {result.beneficiary.nome}
              </h3>
              <p className="text-sm text-stone-600">
                CPF: {result.beneficiary.cpf_masked} • Tel: {formatPhone(result.beneficiary.telefone)}
              </p>
            </div>

            <span
              className={`rounded-full px-3 py-1 text-xs font-bold uppercase ${
                result.can_deliver
                  ? 'bg-emerald-100 text-emerald-900'
                  : 'bg-red-100 text-red-900'
              }`}
            >
              Status atual: {result.beneficiary.status}
            </span>
          </div>

          {!result.can_deliver && result.block_reason && (
            <div className="mt-4 flex items-start gap-3 rounded-2xl border border-red-200 bg-red-50 p-4 text-sm font-semibold text-red-900">
              <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-red-700" />
              <div>{result.block_reason}</div>
            </div>
          )}

          {result.household_warnings.length > 0 && (
            <div className="mt-4 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-950">
              <div className="flex items-center gap-1.5 font-bold text-amber-900">
                <AlertTriangle className="h-4 w-4 text-amber-700" />
                Atenção antes de entregar:
              </div>
              <ul className="mt-1.5 list-disc pl-4 space-y-1">
                {result.household_warnings.map((w, idx) => (
                  <li key={idx}>{w}</li>
                ))}
              </ul>
            </div>
          )}

          {result.related_matches.length > 0 && (
            <div className="mt-4 rounded-2xl border border-stone-200 bg-stone-50 p-4">
              <p className="text-xs font-bold uppercase tracking-wide text-stone-500">
                Cadastros com vínculo próximo
              </p>
              <ul className="mt-2 space-y-1.5 text-xs text-stone-700">
                {result.related_matches.map((m) => (
                  <li key={m.id} className="flex flex-wrap items-center justify-between gap-2">
                    <span>
                      <strong>{m.protocolo}</strong> ({m.nome}) — {m.reasons.join(', ')}
                    </span>
                    <span className="rounded bg-stone-200 px-2 py-0.5 font-semibold uppercase text-[10px]">
                      {m.status}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="mt-6 flex flex-wrap gap-3">
            {result.can_deliver ? (
              <button
                type="button"
                disabled={delivering}
                onClick={() => void handleDeliver(false)}
                className="inline-flex w-full min-h-[50px] items-center justify-center gap-2 rounded-xl bg-[#1B4332] px-6 py-3 text-base font-bold text-white hover:bg-[#143326] disabled:opacity-60 transition cursor-pointer"
              >
                {delivering ? (
                  <Loader2 className="h-5 w-5 animate-spin" />
                ) : (
                  <PackageCheck className="h-5 w-5" />
                )}
                Confirmar Entrega da Cesta
              </button>
            ) : (
              isHouseholdBlock &&
              isAdmin && (
                <button
                  type="button"
                  disabled={delivering}
                  onClick={() => void handleDeliver(true)}
                  className="inline-flex w-full min-h-[48px] items-center justify-center gap-2 rounded-xl border border-red-300 bg-red-50 px-5 py-3 text-sm font-bold text-red-800 hover:bg-red-100 disabled:opacity-60 transition cursor-pointer"
                >
                  Liberar entrega excepcional (Coordenação)
                </button>
              )
            )}
          </div>
        </div>
      )}
    </div>
  )
}
