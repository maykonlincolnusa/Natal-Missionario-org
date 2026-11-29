import { useState } from 'react'
import {
  AlertTriangle,
  Check,
  ChevronDown,
  ChevronUp,
  Download,
  MapPin,
  Search,
  Trash2,
  UserCheck,
  XCircle,
} from 'lucide-react'
import { formatPhone } from '../lib/masks'
import type { Beneficiary, BeneficiaryStatus } from '../types'

interface BeneficiaryTableProps {
  items: Beneficiary[]
  loading: boolean
  canManageSensitive: boolean
  isAlertView?: boolean
  search: string
  statusFilter: BeneficiaryStatus | ''
  onSearchChange: (value: string) => void
  onStatusFilterChange: (value: BeneficiaryStatus | '') => void
  onStatusUpdate: (
    id: number,
    nextStatus: BeneficiaryStatus,
    duplicateReviewed?: boolean,
  ) => Promise<void>
  onDelete: (id: number, nome: string) => Promise<void>
  onExportCsv: () => Promise<void>
}

const STATUS_BADGES: Record<BeneficiaryStatus, string> = {
  pendente: 'bg-amber-100 text-amber-900 border-amber-200',
  aprovado: 'bg-sky-100 text-sky-900 border-sky-200',
  entregue: 'bg-emerald-100 text-emerald-900 border-emerald-200',
  recusado: 'bg-red-100 text-red-900 border-red-200',
}

function formatAddress(item: Beneficiary): string {
  if (item.sem_endereco_fixo) return 'Sem endereço fixo'
  const parts = [
    item.endereco_rua,
    item.endereco_numero,
    item.endereco_bairro,
    item.endereco_complemento,
  ].filter(Boolean)
  if (parts.length === 0 && !item.endereco_cep) return 'Não informado'
  const base = parts.join(', ')
  if (!item.endereco_cep) return base
  const cep = `${item.endereco_cep.slice(0, 5)}-${item.endereco_cep.slice(5)}`
  return base ? `${base} (CEP ${cep})` : `CEP ${cep}`
}

export function BeneficiaryTable({
  items,
  loading,
  canManageSensitive,
  isAlertView = false,
  search,
  statusFilter,
  onSearchChange,
  onStatusFilterChange,
  onStatusUpdate,
  onDelete,
  onExportCsv,
}: BeneficiaryTableProps) {
  const [updatingId, setUpdatingId] = useState<number | null>(null)
  const [exporting, setExporting] = useState(false)
  const [expandedExtrasId, setExpandedExtrasId] = useState<number | null>(null)

  async function handleStatusChange(
    id: number,
    status: BeneficiaryStatus,
    duplicateReviewed?: boolean,
  ) {
    setUpdatingId(id)
    try {
      await onStatusUpdate(id, status, duplicateReviewed)
    } finally {
      setUpdatingId(null)
    }
  }

  async function handleExport() {
    setExporting(true)
    try {
      await onExportCsv()
    } finally {
      setExporting(false)
    }
  }

  return (
    <div className="rounded-2xl border border-stone-200 bg-white shadow-sm">
      <div className="flex flex-col gap-3 border-b border-stone-200 p-4 sm:p-5 lg:flex-row lg:items-center lg:justify-between">
        <div className="relative flex-1 max-w-md">
          <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-stone-400" />
          <input
            type="text"
            placeholder="Buscar por nome, CPF, telefone ou protocolo..."
            value={search}
            onChange={(e) => onSearchChange(e.target.value)}
            className="w-full rounded-xl border border-stone-300 bg-stone-50 py-2.5 pl-10 pr-4 text-sm text-stone-900 placeholder:text-stone-400 focus:border-[#1B4332] focus:bg-white focus:outline-none"
          />
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {!isAlertView && (
            <select
              value={statusFilter}
              onChange={(e) => onStatusFilterChange(e.target.value as BeneficiaryStatus | '')}
              aria-label="Filtrar por status"
              className="rounded-xl border border-stone-300 bg-white px-3 py-2.5 text-sm font-medium text-stone-700 focus:border-[#1B4332] focus:outline-none"
            >
              <option value="">Todos os status</option>
              <option value="pendente">Pendente</option>
              <option value="aprovado">Aprovado</option>
              <option value="entregue">Entregue</option>
              <option value="recusado">Recusado</option>
            </select>
          )}

          {canManageSensitive && (
            <button
              type="button"
              onClick={handleExport}
              disabled={exporting}
              className="inline-flex items-center gap-2 rounded-xl border border-stone-300 bg-stone-50 px-3.5 py-2.5 text-sm font-semibold text-stone-700 hover:bg-stone-100 disabled:opacity-60 transition cursor-pointer"
            >
              <Download className="h-4 w-4 text-[#1B4332]" />
              {exporting ? 'Exportando...' : 'Exportar CSV'}
            </button>
          )}
        </div>
      </div>

      {loading ? (
        <div className="p-10 text-center text-sm text-stone-500">Carregando cadastros...</div>
      ) : items.length === 0 ? (
        <div className="p-10 text-center text-sm text-stone-500">
          {isAlertView
            ? 'Nenhum alerta de possível duplicidade familiar pendente no momento.'
            : 'Nenhum cadastro encontrado com os filtros atuais.'}
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-stone-200 text-left text-sm">
            <thead className="bg-stone-50 text-xs font-semibold uppercase tracking-wide text-stone-500">
              <tr>
                <th className="px-4 py-3">Protocolo / Pessoa</th>
                <th className="px-4 py-3">Contato</th>
                <th className="px-4 py-3">Endereço / Vínculo Familiar</th>
                <th className="px-4 py-3">Responsável</th>
                <th className="px-4 py-3">Status da Cesta</th>
                <th className="px-4 py-3 text-right">Ações</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-stone-100 bg-white">
              {items.map((item) => {
                const pendingAlert =
                  item.duplicate_flag && !item.duplicate_reviewed && item.status !== 'recusado'
                const extrasEntries = Object.entries(item.dados_extras || {})
                const isExpanded = expandedExtrasId === item.id
                return (
                  <tr
                    key={item.id}
                    className={`transition-colors ${
                      pendingAlert ? 'bg-amber-50/40 hover:bg-amber-50/80' : 'hover:bg-stone-50/70'
                    }`}
                  >
                    <td className="px-4 py-3.5 align-top">
                      <span className="inline-block rounded-md bg-stone-100 px-2 py-0.5 font-mono text-xs font-semibold text-stone-700">
                        {item.protocolo}
                      </span>
                      <div className="mt-1 font-semibold text-stone-900">{item.nome}</div>
                      <div className="text-xs text-stone-500">CPF: {item.cpf_masked}</div>
                      {item.nome_mae && (
                        <div className="text-[11px] text-stone-500">Mãe: {item.nome_mae}</div>
                      )}
                    </td>

                    <td className="px-4 py-3.5 align-top whitespace-nowrap">
                      <div className="font-medium text-stone-800">{formatPhone(item.telefone)}</div>
                      <div className="text-xs text-stone-500">{item.email || 'Sem e-mail'}</div>
                    </td>

                    <td className="px-4 py-3.5 align-top max-w-sm">
                      <div className="flex flex-wrap items-center gap-1.5 text-xs text-stone-700">
                        <span>{formatAddress(item)}</span>
                        {(item.maps_formatted_address || item.maps_lat !== null) && (
                          <span
                            title={item.maps_formatted_address || 'Localização verificada'}
                            className="inline-flex items-center gap-0.5 rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-bold text-[#1B4332]"
                          >
                            <MapPin className="h-3 w-3" />
                            Maps
                          </span>
                        )}
                      </div>
                      {(item.maps_formatted_address ||
                        (item.maps_lat !== null && item.maps_lng !== null)) && (
                        <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-emerald-800">
                          {item.maps_formatted_address && (
                            <span className="truncate max-w-[260px]" title={item.maps_formatted_address}>
                              Google Maps: {item.maps_formatted_address}
                            </span>
                          )}
                          {item.maps_lat !== null && item.maps_lng !== null && (
                            <a
                              href={`https://www.google.com/maps/search/?api=1&query=${item.maps_lat},${item.maps_lng}`}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="font-semibold underline hover:text-emerald-950"
                            >
                              Ver no mapa
                            </a>
                          )}
                        </div>
                      )}

                      {pendingAlert && (
                        <div className="mt-2 rounded-xl border border-amber-300 bg-amber-50 p-2.5 text-xs text-amber-950">
                          <div className="flex items-center gap-1.5 font-bold text-amber-900">
                            <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-700" />
                            Possível mesma família ({item.duplicate_score}%)
                          </div>
                          {item.duplicate_reasons.length > 0 && (
                            <ul className="mt-1 list-disc pl-4 space-y-0.5 text-[11px]">
                              {item.duplicate_reasons.map((r, idx) => (
                                <li key={idx}>{r}</li>
                              ))}
                            </ul>
                          )}
                        </div>
                      )}

                      {extrasEntries.length > 0 && (
                        <div className="mt-1.5">
                          <button
                            type="button"
                            onClick={() =>
                              setExpandedExtrasId(isExpanded ? null : item.id)
                            }
                            className="inline-flex items-center gap-1 text-[11px] font-bold text-[#1B4332] hover:underline cursor-pointer"
                          >
                            {isExpanded ? (
                              <ChevronUp className="h-3.5 w-3.5" />
                            ) : (
                              <ChevronDown className="h-3.5 w-3.5" />
                            )}
                            Ficha completa ({extrasEntries.length} campos)
                          </button>
                          {isExpanded && (
                            <div className="mt-1.5 rounded-xl border border-stone-200 bg-stone-50 p-2.5 text-[11px] text-stone-700 space-y-1">
                              {extrasEntries.map(([k, v]) => (
                                <div key={k}>
                                  <strong>{k}:</strong> {v}
                                </div>
                              ))}
                            </div>
                          )}
                        </div>
                      )}

                      {item.observacoes && (
                        <div className="mt-1 rounded bg-stone-100 px-2 py-1 text-xs text-stone-700">
                          Obs.: {item.observacoes}
                        </div>
                      )}
                    </td>

                    <td className="px-4 py-3.5 align-top whitespace-nowrap">
                      <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-[#1B4332] border border-emerald-200">
                        <UserCheck className="h-3.5 w-3.5" />
                        {item.cadastrado_por_nome || 'Equipe'}
                      </span>
                    </td>

                    <td className="px-4 py-3.5 align-top whitespace-nowrap">
                      <select
                        value={item.status}
                        disabled={updatingId === item.id}
                        onChange={(e) =>
                          handleStatusChange(item.id, e.target.value as BeneficiaryStatus)
                        }
                        aria-label={`Status de ${item.nome}`}
                        className={`rounded-lg border px-2.5 py-1.5 text-xs font-bold focus:outline-none ${STATUS_BADGES[item.status]}`}
                      >
                        <option value="pendente">Pendente</option>
                        <option value="aprovado">Aprovado</option>
                        <option value="entregue">Entregue</option>
                        <option value="recusado">Recusado</option>
                      </select>
                    </td>

                    <td className="px-4 py-3.5 align-top text-right whitespace-nowrap">
                      <div className="inline-flex items-center gap-1.5">
                        {pendingAlert && (
                          <>
                            <button
                              type="button"
                              disabled={updatingId === item.id}
                              onClick={() => handleStatusChange(item.id, 'aprovado', true)}
                              title="Aprovar mesmo assim"
                              className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1.5 text-xs font-bold text-white hover:bg-emerald-700 disabled:opacity-60 transition cursor-pointer"
                            >
                              <Check className="h-3.5 w-3.5" />
                              Aprovar
                            </button>
                            <button
                              type="button"
                              disabled={updatingId === item.id}
                              onClick={() => handleStatusChange(item.id, 'recusado', true)}
                              title="Recusar por duplicidade familiar"
                              className="inline-flex items-center gap-1 rounded-lg bg-red-600 px-2.5 py-1.5 text-xs font-bold text-white hover:bg-red-700 disabled:opacity-60 transition cursor-pointer"
                            >
                              <XCircle className="h-3.5 w-3.5" />
                              Recusar
                            </button>
                          </>
                        )}

                        {canManageSensitive && (
                          <button
                            type="button"
                            onClick={() => onDelete(item.id, item.nome)}
                            title="Excluir cadastro"
                            className="inline-flex items-center justify-center rounded-lg p-2 text-stone-400 hover:bg-red-50 hover:text-red-700 transition cursor-pointer"
                          >
                            <Trash2 className="h-4 w-4" />
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
