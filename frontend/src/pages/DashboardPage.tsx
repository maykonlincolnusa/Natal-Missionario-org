import { useCallback, useEffect, useState, type FormEvent } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  ClipboardList,
  Gift,
  KeyRound,
  LogOut,
  MapPin,
  PackageCheck,
  QrCode,
  ScanLine,
  UserPlus,
  Users,
  X,
} from 'lucide-react'
import { BeneficiaryForm } from '../components/BeneficiaryForm'
import { BeneficiaryTable } from '../components/BeneficiaryTable'
import { CheckinPanel } from '../components/CheckinPanel'
import { useAuth } from '../context/AuthContext'
import * as api from '../lib/api'
import type { Beneficiary, BeneficiaryStatus, Stats } from '../types'

type DashboardTab = 'list' | 'duplicates' | 'checkin' | 'new'

export function DashboardPage() {
  const { user, logout } = useAuth()
  const [tab, setTab] = useState<DashboardTab>('list')

  const [items, setItems] = useState<Beneficiary[]>([])
  const [stats, setStats] = useState<Stats>({
    total: 0,
    autocadastro: 0,
    voluntario: 0,
    pendentes: 0,
    aprovados: 0,
    entregues: 0,
    recusados: 0,
    alertas_duplicidade: 0,
  })
  const [loadingList, setLoadingList] = useState(true)
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<BeneficiaryStatus | ''>('')
  const [createdBanner, setCreatedBanner] = useState<Beneficiary | null>(null)
  const [errorBanner, setErrorBanner] = useState<string | null>(null)
  const [mlFeedback, setMlFeedback] = useState<string | null>(null)
  const [retrainingMl, setRetrainingMl] = useState(false)
  const [autoOpenScanner, setAutoOpenScanner] = useState(false)

  const [showPwdModal, setShowPwdModal] = useState(false)
  const [currentPwd, setCurrentPwd] = useState('')
  const [newPwd, setNewPwd] = useState('')
  const [pwdMsg, setPwdMsg] = useState<{ type: 'ok' | 'err'; text: string } | null>(null)
  const [savingPwd, setSavingPwd] = useState(false)

  const refreshData = useCallback(async () => {
    setLoadingList(true)
    setErrorBanner(null)
    try {
      const onlyDuplicates = tab === 'duplicates'
      const [listRes, statsRes] = await Promise.all([
        api.listBeneficiaries({
          q: search,
          status: onlyDuplicates ? '' : statusFilter,
          only_duplicates: onlyDuplicates,
        }),
        api.getStats(),
      ])
      setItems(listRes.items)
      setStats(statsRes)
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : 'Erro ao carregar os cadastros.',
      )
    } finally {
      setLoadingList(false)
    }
  }, [search, statusFilter, tab])

  useEffect(() => {
    const timer = setTimeout(() => {
      void refreshData()
    }, 180)
    return () => clearTimeout(timer)
  }, [refreshData])

  async function handleStatusUpdate(
    id: number,
    nextStatus: BeneficiaryStatus,
    duplicateReviewed?: boolean,
  ) {
    try {
      await api.updateBeneficiaryStatus(id, nextStatus, undefined, duplicateReviewed)
      await refreshData()
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Erro ao atualizar status.')
    }
  }

  async function handleDelete(id: number, nome: string) {
    if (!window.confirm(`Deseja realmente excluir o cadastro de ${nome}?`)) return
    try {
      await api.deleteBeneficiary(id)
      await refreshData()
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Erro ao excluir cadastro.')
    }
  }

  async function handleVolunteerSuccess(created: Beneficiary) {
    setCreatedBanner(created)
    await refreshData()
  }

  async function handleChangePassword(e: FormEvent) {
    e.preventDefault()
    setPwdMsg(null)
    if (newPwd.length < 8) {
      setPwdMsg({ type: 'err', text: 'A nova senha deve ter pelo menos 8 caracteres.' })
      return
    }
    setSavingPwd(true)
    try {
      await api.changePassword(currentPwd, newPwd)
      setPwdMsg({ type: 'ok', text: 'Senha alterada com sucesso!' })
      setCurrentPwd('')
      setNewPwd('')
    } catch (err) {
      setPwdMsg({
        type: 'err',
        text: err instanceof Error ? err.message : 'Não foi possível alterar a senha.',
      })
    } finally {
      setSavingPwd(false)
    }
  }

  const tabButton = (
    id: DashboardTab,
    label: string,
    Icon: typeof ClipboardList,
    badge?: number,
  ) => {
    const active = tab === id
    return (
      <button
        type="button"
        onClick={() => {
          setTab(id)
          if (id !== 'new') setCreatedBanner(null)
        }}
        className={`inline-flex items-center gap-2 rounded-xl px-4 py-2.5 text-sm font-bold transition cursor-pointer ${
          active
            ? 'bg-[#1B4332] text-white shadow-sm'
            : 'bg-white text-stone-700 border border-stone-200 hover:bg-stone-50'
        }`}
      >
        <Icon className="h-4 w-4" />
        {label}
        {typeof badge === 'number' && badge > 0 && (
          <span
            className={`rounded-full px-2 py-0.5 text-xs font-extrabold ${
              active ? 'bg-amber-400 text-stone-900' : 'bg-amber-100 text-amber-900'
            }`}
          >
            {badge}
          </span>
        )}
      </button>
    )
  }

  return (
    <div className="min-h-screen bg-[#FAF9F6]">
      <header className="border-b border-stone-200 bg-white print:hidden">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-4 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#1B4332] text-white">
              <Gift className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-extrabold text-stone-900 sm:text-lg">
                Painel Natal Missionário
              </h1>
              <p className="text-xs text-stone-500">
                Voluntário: <strong className="text-stone-700">{user?.nome}</strong>
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setPwdMsg(null)
                setShowPwdModal(true)
              }}
              className="inline-flex items-center gap-1.5 rounded-xl border border-stone-300 bg-white px-3 py-2 text-xs sm:text-sm font-semibold text-stone-700 hover:bg-stone-50 transition cursor-pointer"
            >
              <KeyRound className="h-4 w-4" />
              <span className="hidden sm:inline">Alterar senha</span>
            </button>

            <button
              type="button"
              onClick={() => void logout()}
              className="inline-flex items-center gap-1.5 rounded-xl border border-stone-300 bg-white px-3.5 py-2 text-sm font-semibold text-stone-700 hover:bg-stone-50 transition cursor-pointer"
            >
              <LogOut className="h-4 w-4" />
              Sair
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-6 sm:px-6">
        <div className="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-4 print:hidden">
          <div className="rounded-2xl border border-stone-200 bg-white p-4 shadow-sm">
            <div className="flex items-center justify-between text-stone-500">
              <span className="text-xs font-semibold uppercase">Total</span>
              <Users className="h-4 w-4 text-[#1B4332]" />
            </div>
            <div className="mt-2 text-2xl font-extrabold text-stone-900">{stats.total}</div>
          </div>

          <div className="rounded-2xl border border-stone-200 bg-white p-4 shadow-sm">
            <div className="flex items-center justify-between text-stone-500">
              <span className="text-xs font-semibold uppercase">Aprovados</span>
              <ClipboardCheck className="h-4 w-4 text-sky-700" />
            </div>
            <div className="mt-2 text-2xl font-extrabold text-stone-900">{stats.aprovados}</div>
          </div>

          <div className="rounded-2xl border border-stone-200 bg-white p-4 shadow-sm">
            <div className="flex items-center justify-between text-stone-500">
              <span className="text-xs font-semibold uppercase">Entregues</span>
              <PackageCheck className="h-4 w-4 text-emerald-700" />
            </div>
            <div className="mt-2 text-2xl font-extrabold text-stone-900">{stats.entregues}</div>
          </div>

          <button
            type="button"
            onClick={() => setTab('duplicates')}
            className={`rounded-2xl border p-4 text-left shadow-sm transition cursor-pointer ${
              stats.alertas_duplicidade > 0
                ? 'border-amber-300 bg-amber-50 hover:bg-amber-100/70'
                : 'border-stone-200 bg-white hover:bg-stone-50'
            }`}
          >
            <div className="flex items-center justify-between text-stone-600">
              <span className="text-xs font-semibold uppercase">Alertas Duplicidade</span>
              <AlertTriangle
                className={`h-4 w-4 ${
                  stats.alertas_duplicidade > 0 ? 'text-amber-700' : 'text-stone-400'
                }`}
              />
            </div>
            <div className="mt-2 text-2xl font-extrabold text-stone-900">
              {stats.alertas_duplicidade}
            </div>
          </button>
        </div>

        <div className="mb-6 flex flex-wrap items-center gap-2.5 print:hidden">
          {tabButton('list', 'Lista de Cadastros', ClipboardList)}
          {tabButton(
            'duplicates',
            'Alertas de Duplicidade',
            AlertTriangle,
            stats.alertas_duplicidade,
          )}
          {tabButton('checkin', 'Check-in de Entrega', QrCode)}
          {tabButton('new', 'Novo Cadastro', UserPlus)}
          <button
            type="button"
            onClick={() => {
              setTab('new')
              setAutoOpenScanner(true)
            }}
            className="inline-flex items-center gap-2 rounded-xl border border-emerald-300 bg-emerald-50 px-4 py-2.5 text-sm font-bold text-[#1B4332] shadow-sm transition hover:bg-emerald-100 cursor-pointer sm:ml-auto"
          >
            <ScanLine className="h-4 w-4" />
            <span>Escanear Ficha / Documento</span>
          </button>
        </div>

        {errorBanner && (
          <div className="mb-4 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm font-medium text-red-800">
            {errorBanner}
          </div>
        )}

        {(tab === 'list' || tab === 'duplicates') && (
          <div className="space-y-4">
            {tab === 'duplicates' && (
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-emerald-200 bg-emerald-50/70 px-4 py-3 text-xs text-stone-700">
                <div>
                  <strong className="text-[#1B4332]">
                    Classificação ML ativa (Scikit-Learn + TF-IDF + Google Maps):
                  </strong>{' '}
                  {mlFeedback ||
                    'Cada aprovação ou recusa ensina o modelo a diferenciar famílias distintas de tentativas repetidas.'}
                </div>
                {user?.role === 'admin' && (
                  <button
                    type="button"
                    disabled={retrainingMl}
                    onClick={async () => {
                      setRetrainingMl(true)
                      setMlFeedback(null)
                      try {
                        const info = await api.retrainMlModel()
                        setMlFeedback(
                          `Modelo recalibrado (${info.real_samples} revisões reais aplicadas).`,
                        )
                      } catch (err) {
                        setErrorBanner(
                          err instanceof Error ? err.message : 'Erro ao recalibrar modelo ML.',
                        )
                      } finally {
                        setRetrainingMl(false)
                      }
                    }}
                    className="rounded-xl border border-[#1B4332] bg-white px-3 py-1.5 font-bold text-[#1B4332] hover:bg-emerald-100/60 disabled:opacity-60 transition cursor-pointer"
                  >
                    {retrainingMl ? 'Recalibrando...' : 'Recalibrar modelo'}
                  </button>
                )}
              </div>
            )}
            {tab === 'list' && !loadingList && items.length === 0 && !search && !statusFilter && (
              <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-emerald-200 bg-emerald-50/70 p-4">
                <div className="text-sm text-stone-700">
                  <strong className="text-[#1B4332]">Nenhum cadastro encontrado nesta base ainda.</strong>{' '}
                  Cadastre uma família ou escaneie uma ficha/documento pela câmera ou arquivo.
                </div>
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => setTab('new')}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-[#1B4332] px-3.5 py-2 text-xs font-bold text-white hover:bg-[#143325] cursor-pointer"
                  >
                    <UserPlus className="h-4 w-4" />
                    Novo Cadastro
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setTab('new')
                      setAutoOpenScanner(true)
                    }}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-[#1B4332] bg-white px-3.5 py-2 text-xs font-bold text-[#1B4332] hover:bg-emerald-100 cursor-pointer"
                  >
                    <ScanLine className="h-4 w-4" />
                    Escanear Ficha / Documento
                  </button>
                </div>
              </div>
            )}
            <BeneficiaryTable
              items={items}
              loading={loadingList}
              canManageSensitive={user?.role === 'admin'}
              isAlertView={tab === 'duplicates'}
              search={search}
              statusFilter={statusFilter}
              onSearchChange={setSearch}
              onStatusFilterChange={setStatusFilter}
              onStatusUpdate={handleStatusUpdate}
              onDelete={handleDelete}
              onExportCsv={api.downloadCsv}
            />
          </div>
        )}

        {tab === 'checkin' && (
          <CheckinPanel isAdmin={user?.role === 'admin'} onDelivered={refreshData} />
        )}

        {tab === 'new' && (
          <div className="mx-auto max-w-2xl space-y-4">
            {createdBanner && (
              <div className="flex items-start gap-3 rounded-2xl border border-emerald-200 bg-emerald-50 p-4 text-emerald-950">
                <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-[#1B4332]" />
                <div className="text-sm space-y-1">
                  <div>
                    <strong>{createdBanner.nome}</strong> cadastrado(a) com sucesso! Protocolo:{' '}
                    <span className="font-mono font-bold">{createdBanner.protocolo}</span>.
                  </div>
                  {(createdBanner.maps_formatted_address ||
                    (createdBanner.maps_lat !== null && createdBanner.maps_lng !== null)) && (
                    <div className="flex flex-wrap items-center gap-2 text-xs text-emerald-900">
                      <MapPin className="h-3.5 w-3.5 shrink-0" />
                      <span>
                        {createdBanner.maps_formatted_address || 'Localização georreferenciada via Google Maps'}
                      </span>
                      {createdBanner.maps_lat !== null && createdBanner.maps_lng !== null && (
                        <a
                          href={`https://www.google.com/maps/search/?api=1&query=${createdBanner.maps_lat},${createdBanner.maps_lng}`}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="font-bold underline hover:text-emerald-950"
                        >
                          Ver pino no Google Maps
                        </a>
                      )}
                    </div>
                  )}
                  {createdBanner.duplicate_flag && (
                    <span className="mt-1 block font-semibold text-amber-900">
                      Atenção: sinalizado como possível mesma família ({createdBanner.duplicate_score}%).
                    </span>
                  )}
                </div>
              </div>
            )}

            <div className="rounded-3xl border border-stone-200 bg-white p-6 shadow-sm">
              <div className="mb-5">
                <h2 className="text-lg font-bold text-stone-900">
                  Novo Cadastro de Família
                </h2>
                <p className="text-sm text-stone-600">
                  Preencha os dados da família para garantir 1 cesta básica por residência.
                </p>
              </div>
              <BeneficiaryForm
                onSuccess={handleVolunteerSuccess}
                autoOpenScanner={autoOpenScanner}
                onScannerOpened={() => setAutoOpenScanner(false)}
                onBatchImported={async () => {
                  await refreshData()
                }}
              />
            </div>
          </div>
        )}
      </main>

      {showPwdModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <div className="w-full max-w-md rounded-2xl border border-stone-200 bg-white p-6 shadow-xl">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-lg font-bold text-stone-900">Alterar senha</h2>
              <button
                type="button"
                onClick={() => setShowPwdModal(false)}
                className="rounded-lg p-1 text-stone-400 hover:bg-stone-100 hover:text-stone-700 cursor-pointer"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            {pwdMsg && (
              <div
                className={`mb-4 rounded-xl px-4 py-3 text-sm font-medium ${
                  pwdMsg.type === 'ok'
                    ? 'border border-emerald-200 bg-emerald-50 text-emerald-900'
                    : 'border border-red-200 bg-red-50 text-red-800'
                }`}
              >
                {pwdMsg.text}
              </div>
            )}

            <form onSubmit={handleChangePassword} className="space-y-4">
              <div>
                <label className="mb-1 block text-sm font-semibold text-stone-800">
                  Senha atual
                </label>
                <input
                  type="password"
                  value={currentPwd}
                  onChange={(e) => setCurrentPwd(e.target.value)}
                  required
                  className="w-full rounded-xl border border-stone-300 px-4 py-2.5 text-base focus:border-[#1B4332] focus:outline-none"
                />
              </div>
              <div>
                <label className="mb-1 block text-sm font-semibold text-stone-800">
                  Nova senha (mínimo 8 caracteres)
                </label>
                <input
                  type="password"
                  value={newPwd}
                  onChange={(e) => setNewPwd(e.target.value)}
                  minLength={8}
                  required
                  className="w-full rounded-xl border border-stone-300 px-4 py-2.5 text-base focus:border-[#1B4332] focus:outline-none"
                />
              </div>
              <button
                type="submit"
                disabled={savingPwd}
                className="w-full rounded-xl bg-[#1B4332] py-3 text-sm font-bold text-white hover:bg-[#143326] disabled:opacity-60 transition cursor-pointer"
              >
                {savingPwd ? 'Salvando...' : 'Salvar nova senha'}
              </button>
            </form>
          </div>
        </div>
      )}
    </div>
  )
}
