import { useEffect, useRef, useState } from 'react'
import {
  Camera,
  CheckCircle2,
  FileText,
  Loader2,
  Plus,
  RotateCw,
  ScanLine,
  Sparkles,
  Trash2,
  Upload,
  Users,
  X,
} from 'lucide-react'
import { ApiError, registerByVolunteer, scanDocument } from '../lib/api'
import { formatCEP, formatCPF, formatPhone, isValidCPF, onlyDigits } from '../lib/masks'
import type { Beneficiary, ScanDocumentResponse, ScannedCandidate } from '../types'

interface QueuedFile {
  id: string
  file: File
  previewUrl: string | null
  isPdf: boolean
  enhanced: boolean
}

export interface ScannerApplyPayload {
  candidate: ScannedCandidate
  mapsPlaceId: string | null
  mapsFormattedAddress: string | null
  mapsLat: number | null
  mapsLng: number | null
}

interface DocumentScannerModalProps {
  open: boolean
  onClose: () => void
  onApplyCandidate: (payload: ScannerApplyPayload) => void
  onBatchImported: (importedCount: number, flaggedCount: number) => Promise<void>
}

async function transformImageFile(
  file: File,
  rotateDeg: number,
  enhanceContrast: boolean,
): Promise<File> {
  const bitmap = await createImageBitmap(file)
  const swapAxes = rotateDeg % 180 !== 0
  const canvas = document.createElement('canvas')
  canvas.width = swapAxes ? bitmap.height : bitmap.width
  canvas.height = swapAxes ? bitmap.width : bitmap.height

  const ctx = canvas.getContext('2d')
  if (!ctx) return file

  ctx.save()
  ctx.translate(canvas.width / 2, canvas.height / 2)
  ctx.rotate((rotateDeg * Math.PI) / 180)
  ctx.drawImage(bitmap, -bitmap.width / 2, -bitmap.height / 2)
  ctx.restore()

  if (enhanceContrast) {
    const imgData = ctx.getImageData(0, 0, canvas.width, canvas.height)
    const d = imgData.data
    const contrast = 1.45
    const intercept = 128 * (1 - contrast)
    for (let i = 0; i < d.length; i += 4) {
      const lum = 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2]
      const adj = Math.max(0, Math.min(255, lum * contrast + intercept))
      d[i] = adj
      d[i + 1] = adj
      d[i + 2] = adj
    }
    ctx.putImageData(imgData, 0, 0)
  }

  const blob = await new Promise<Blob | null>((resolve) =>
    canvas.toBlob(resolve, 'image/jpeg', 0.92),
  )
  if (!blob) return file
  return new File([blob], file.name.replace(/\.[^.]+$/, '') + '.jpg', { type: 'image/jpeg' })
}

export function DocumentScannerModal({
  open,
  onClose,
  onApplyCandidate,
  onBatchImported,
}: DocumentScannerModalProps) {
  const [queued, setQueued] = useState<QueuedFile[]>([])
  const [cameraActive, setCameraActive] = useState(false)
  const [cameraError, setCameraError] = useState<string | null>(null)
  const [scanning, setScanning] = useState(false)
  const [scanError, setScanError] = useState<string | null>(null)
  const [result, setResult] = useState<ScanDocumentResponse | null>(null)
  const [selectedIdx, setSelectedIdx] = useState(0)
  const [edited, setEdited] = useState<ScannedCandidate | null>(null)
  const [reviewTab, setReviewTab] = useState<'fields' | 'raw'>('fields')
  const [newExtraKey, setNewExtraKey] = useState('')
  const [newExtraVal, setNewExtraVal] = useState('')
  const [batchImporting, setBatchImporting] = useState(false)
  const [batchStatus, setBatchStatus] = useState<string | null>(null)

  const videoRef = useRef<HTMLVideoElement | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  function stopCamera() {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop())
      streamRef.current = null
    }
    setCameraActive(false)
  }

  useEffect(() => {
    if (!open) {
      stopCamera()
    }
    return () => {
      stopCamera()
    }
  }, [open])

  useEffect(() => {
    if (result && result.candidates[selectedIdx]) {
      const c = result.candidates[selectedIdx]
      setEdited({
        ...c,
        dados_extras: { ...c.dados_extras },
      })
    }
  }, [result, selectedIdx])

  if (!open) return null

  async function startCamera() {
    setCameraError(null)
    if (!navigator.mediaDevices?.getUserMedia) {
      setCameraError('Câmera indisponível neste navegador. Use o upload de foto ou PDF.')
      return
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: 'environment' }, width: { ideal: 1920 } },
        audio: false,
      })
      streamRef.current = stream
      setCameraActive(true)
      setTimeout(() => {
        if (videoRef.current) {
          videoRef.current.srcObject = stream
          void videoRef.current.play()
        }
      }, 60)
    } catch {
      setCameraError('Permissão de câmera negada ou dispositivo não encontrado.')
    }
  }

  function captureFromCamera() {
    const video = videoRef.current
    if (!video || queued.length >= 5) return
    const canvas = document.createElement('canvas')
    canvas.width = video.videoWidth || 1280
    canvas.height = video.videoHeight || 720
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height)
    canvas.toBlob(
      (blob) => {
        if (!blob) return
        const file = new File([blob], `ficha-${Date.now()}.jpg`, { type: 'image/jpeg' })
        const previewUrl = URL.createObjectURL(blob)
        setQueued((prev) => [
          ...prev,
          { id: `${Date.now()}-${Math.random()}`, file, previewUrl, isPdf: false, enhanced: false },
        ])
      },
      'image/jpeg',
      0.92,
    )
  }

  function handleAddFiles(fileList: FileList | null) {
    if (!fileList) return
    const remaining = 5 - queued.length
    const additions: QueuedFile[] = []
    for (const file of Array.from(fileList).slice(0, remaining)) {
      const isPdf = file.type === 'application/pdf'
      additions.push({
        id: `${Date.now()}-${Math.random()}`,
        file,
        previewUrl: isPdf ? null : URL.createObjectURL(file),
        isPdf,
        enhanced: false,
      })
    }
    setQueued((prev) => [...prev, ...additions])
  }

  async function handleTransformQueued(id: string, rotateDeg: number, toggleEnhance: boolean) {
    const target = queued.find((q) => q.id === id)
    if (!target || target.isPdf) return
    const nextEnhanced = toggleEnhance ? !target.enhanced : target.enhanced
    const nextFile = await transformImageFile(target.file, rotateDeg, toggleEnhance && nextEnhanced)
    const nextPreview = URL.createObjectURL(nextFile)
    if (target.previewUrl) URL.revokeObjectURL(target.previewUrl)
    setQueued((prev) =>
      prev.map((q) =>
        q.id === id ? { ...q, file: nextFile, previewUrl: nextPreview, enhanced: nextEnhanced } : q,
      ),
    )
  }

  function handleRemoveQueued(id: string) {
    setQueued((prev) => {
      const target = prev.find((q) => q.id === id)
      if (target?.previewUrl) URL.revokeObjectURL(target.previewUrl)
      return prev.filter((q) => q.id !== id)
    })
  }

  async function handleRunScan() {
    if (queued.length === 0) return
    stopCamera()
    setScanning(true)
    setScanError(null)
    setBatchStatus(null)
    try {
      const res = await scanDocument(queued.map((q) => q.file))
      setResult(res)
      setSelectedIdx(0)
      setReviewTab('fields')
    } catch (err) {
      setScanError(err instanceof ApiError ? err.message : 'Erro ao processar leitura do documento.')
    } finally {
      setScanning(false)
    }
  }

  function handleApplyCurrent() {
    if (!edited || !result) return
    onApplyCandidate({
      candidate: edited,
      mapsPlaceId: selectedIdx === 0 ? result.maps_place_id : null,
      mapsFormattedAddress: selectedIdx === 0 ? result.maps_formatted_address : null,
      mapsLat: selectedIdx === 0 ? result.maps_lat : null,
      mapsLng: selectedIdx === 0 ? result.maps_lng : null,
    })
    onClose()
  }

  async function handleImportAllBatch() {
    if (!result) return
    const validOnes = result.candidates.filter(
      (c) =>
        c.nome &&
        c.nome.trim().length >= 3 &&
        c.cpf &&
        isValidCPF(c.cpf) &&
        c.telefone &&
        (onlyDigits(c.telefone).length === 10 || onlyDigits(c.telefone).length === 11) &&
        c.endereco_rua &&
        c.endereco_numero &&
        c.endereco_bairro,
    )
    if (validOnes.length === 0) {
      setBatchStatus(
        'Nenhum item da lista tem todos os campos obrigatórios (Nome, CPF válido, Telefone, Rua, Nº, Bairro) completos. Selecione cada pessoa para completar.',
      )
      return
    }
    setBatchImporting(true)
    setBatchStatus(null)
    let okCount = 0
    let flaggedCount = 0
    const errors: string[] = []
    for (const c of validOnes) {
      try {
        const created: Beneficiary = await registerByVolunteer({
          nome: c.nome!,
          nome_mae: c.nome_mae || undefined,
          cpf: onlyDigits(c.cpf!),
          telefone: onlyDigits(c.telefone!),
          email: c.email || undefined,
          sem_endereco_fixo: false,
          endereco_cep: c.endereco_cep ? onlyDigits(c.endereco_cep) : undefined,
          endereco_rua: c.endereco_rua!,
          endereco_numero: c.endereco_numero!,
          endereco_bairro: c.endereco_bairro!,
          endereco_complemento: c.endereco_complemento || undefined,
          dados_extras: c.dados_extras,
          observacoes: c.observacoes || undefined,
          lgpd_consent: true,
        })
        okCount += 1
        if (created.duplicate_flag) flaggedCount += 1
      } catch (err) {
        errors.push(`${c.nome}: ${err instanceof Error ? err.message : 'erro'}`)
      }
    }
    setBatchImporting(false)
    if (okCount > 0) {
      await onBatchImported(okCount, flaggedCount)
    }
    setBatchStatus(
      `Importados: ${okCount}/${validOnes.length} cadastros.${
        flaggedCount > 0 ? ` (${flaggedCount} sinalizado(s) com alerta familiar)` : ''
      }${errors.length > 0 ? ` Erros: ${errors.join(' | ')}` : ''}`,
    )
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-3 sm:p-5">
      <div className="flex max-h-[92vh] w-full max-w-4xl flex-col overflow-hidden rounded-3xl border border-stone-200 bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-stone-200 bg-stone-50 px-5 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#1B4332] text-white">
              <ScanLine className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-base font-extrabold text-stone-900 sm:text-lg">
                Scanner Inteligente de Fichas e Documentos
              </h2>
              <p className="text-xs text-stone-500">
                Cloud Vision OCR — processado em memória sem salvar imagens (LGPD)
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-stone-400 hover:bg-stone-200 hover:text-stone-800 cursor-pointer"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          {!result ? (
            <>
              <div className="flex flex-wrap gap-3">
                <button
                  type="button"
                  onClick={() => (cameraActive ? stopCamera() : void startCamera())}
                  className={`inline-flex items-center gap-2 rounded-xl px-4 py-2.5 text-sm font-bold transition cursor-pointer ${
                    cameraActive
                      ? 'bg-red-600 text-white hover:bg-red-700'
                      : 'bg-[#1B4332] text-white hover:bg-[#143326]'
                  }`}
                >
                  <Camera className="h-4 w-4" />
                  {cameraActive ? 'Fechar câmera' : 'Usar câmera'}
                </button>

                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={queued.length >= 5}
                  className="inline-flex items-center gap-2 rounded-xl border border-stone-300 bg-white px-4 py-2.5 text-sm font-bold text-stone-800 hover:bg-stone-50 disabled:opacity-50 transition cursor-pointer"
                >
                  <Upload className="h-4 w-4 text-[#1B4332]" />
                  Enviar foto(s) ou PDF ({queued.length}/5)
                </button>
                <input
                  ref={fileInputRef}
                  type="file"
                  multiple
                  accept="image/jpeg,image/png,image/webp,application/pdf"
                  className="hidden"
                  onChange={(e) => {
                    handleAddFiles(e.target.files)
                    e.target.value = ''
                  }}
                />
              </div>

              {cameraError && (
                <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs font-medium text-amber-900">
                  {cameraError}
                </div>
              )}

              {cameraActive && (
                <div className="overflow-hidden rounded-2xl border border-stone-300 bg-black">
                  <video ref={videoRef} playsInline muted className="max-h-72 w-full object-contain" />
                  <div className="flex justify-center bg-stone-900 p-3">
                    <button
                      type="button"
                      onClick={captureFromCamera}
                      disabled={queued.length >= 5}
                      className="inline-flex items-center gap-2 rounded-full bg-white px-6 py-2.5 text-sm font-extrabold text-stone-900 hover:bg-stone-100 disabled:opacity-50 cursor-pointer"
                    >
                      <Camera className="h-4 w-4 text-[#1B4332]" />
                      Capturar página ({queued.length}/5)
                    </button>
                  </div>
                </div>
              )}

              {queued.length > 0 && (
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
                  {queued.map((q, idx) => (
                    <div
                      key={q.id}
                      className="flex flex-col justify-between rounded-2xl border border-stone-200 bg-stone-50 p-3"
                    >
                      {q.isPdf ? (
                        <div className="flex h-36 flex-col items-center justify-center rounded-xl bg-white text-stone-600 border border-stone-200">
                          <FileText className="h-10 w-10 text-red-700" />
                          <span className="mt-2 max-w-full truncate px-2 text-xs font-semibold">
                            {q.file.name}
                          </span>
                        </div>
                      ) : (
                        <img
                          src={q.previewUrl || ''}
                          alt={`Página ${idx + 1}`}
                          className="h-36 w-full rounded-xl bg-white object-contain border border-stone-200"
                        />
                      )}

                      <div className="mt-2.5 flex items-center justify-between gap-1">
                        <span className="text-xs font-bold text-stone-600">Pág. {idx + 1}</span>
                        <div className="flex items-center gap-1">
                          {!q.isPdf && (
                            <>
                              <button
                                type="button"
                                onClick={() => void handleTransformQueued(q.id, 90, false)}
                                title="Girar 90°"
                                className="rounded-lg border border-stone-300 bg-white p-1.5 text-stone-700 hover:bg-stone-100 cursor-pointer"
                              >
                                <RotateCw className="h-3.5 w-3.5" />
                              </button>
                              <button
                                type="button"
                                onClick={() => void handleTransformQueued(q.id, 0, true)}
                                title="Alto contraste para leitura de folha"
                                className={`rounded-lg border px-2 py-1 text-[11px] font-bold cursor-pointer ${
                                  q.enhanced
                                    ? 'border-[#1B4332] bg-emerald-100 text-[#1B4332]'
                                    : 'border-stone-300 bg-white text-stone-700 hover:bg-stone-100'
                                }`}
                              >
                                Nitidez
                              </button>
                            </>
                          )}
                          <button
                            type="button"
                            onClick={() => handleRemoveQueued(q.id)}
                            title="Remover"
                            className="rounded-lg border border-stone-300 bg-white p-1.5 text-red-700 hover:bg-red-50 cursor-pointer"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {scanError && (
                <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm font-medium text-red-800">
                  {scanError}
                </div>
              )}
            </>
          ) : (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-emerald-200 bg-emerald-50/70 px-4 py-3">
                <div className="flex flex-wrap items-center gap-2 text-xs font-semibold text-stone-800">
                  <CheckCircle2 className="h-4 w-4 text-[#1B4332]" />
                  <span>
                    {result.pages_processed} página(s) processada(s) • Confiança OCR:{' '}
                    <strong>{result.confidence}%</strong>
                  </span>
                  {result.maps_formatted_address && (
                    <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 text-[#1B4332]">
                      Google Maps: {result.maps_formatted_address}
                    </span>
                  )}
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setReviewTab('fields')}
                    className={`rounded-lg px-3 py-1.5 text-xs font-bold cursor-pointer ${
                      reviewTab === 'fields'
                        ? 'bg-[#1B4332] text-white'
                        : 'bg-white text-stone-700 border border-stone-300'
                    }`}
                  >
                    Campos extraídos
                  </button>
                  <button
                    type="button"
                    onClick={() => setReviewTab('raw')}
                    className={`rounded-lg px-3 py-1.5 text-xs font-bold cursor-pointer ${
                      reviewTab === 'raw'
                        ? 'bg-[#1B4332] text-white'
                        : 'bg-white text-stone-700 border border-stone-300'
                    }`}
                  >
                    Texto bruto
                  </button>
                </div>
              </div>

              {result.warnings.length > 0 && (
                <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs font-medium text-amber-900">
                  {result.warnings.join(' ')}
                </div>
              )}

              {result.candidates.length > 1 && (
                <div className="rounded-2xl border border-sky-200 bg-sky-50/70 p-4 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="flex items-center gap-1.5 text-xs font-bold text-sky-950">
                      <Users className="h-4 w-4 text-sky-700" />
                      Folha com {result.candidates.length} cadastros detectados! Selecione para revisar ou importe em lote:
                    </span>
                    <button
                      type="button"
                      disabled={batchImporting}
                      onClick={() => void handleImportAllBatch()}
                      className="rounded-xl bg-sky-700 px-3.5 py-1.5 text-xs font-bold text-white hover:bg-sky-800 disabled:opacity-60 cursor-pointer"
                    >
                      {batchImporting ? 'Importando...' : 'Importar todos os válidos'}
                    </button>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {result.candidates.map((c, idx) => (
                      <button
                        key={idx}
                        type="button"
                        onClick={() => setSelectedIdx(idx)}
                        className={`rounded-xl px-3 py-1.5 text-xs font-bold transition cursor-pointer ${
                          selectedIdx === idx
                            ? 'bg-sky-800 text-white'
                            : 'bg-white text-sky-900 border border-sky-200'
                        }`}
                      >
                        #{idx + 1} {c.nome || c.cpf || 'Pessoa'}
                      </button>
                    ))}
                  </div>
                  {batchStatus && (
                    <p className="text-xs font-semibold text-sky-950">{batchStatus}</p>
                  )}
                </div>
              )}

              {reviewTab === 'raw' ? (
                <pre className="max-h-80 overflow-auto whitespace-pre-wrap rounded-2xl border border-stone-200 bg-stone-50 p-4 font-mono text-xs text-stone-800">
                  {result.raw_text || '(vazio)'}
                </pre>
              ) : (
                edited && (
                  <div className="space-y-4">
                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                      <div>
                        <label className="mb-1 block text-xs font-bold text-stone-700">Nome</label>
                        <input
                          type="text"
                          value={edited.nome || ''}
                          onChange={(e) => setEdited({ ...edited, nome: e.target.value })}
                          className="w-full rounded-xl border border-stone-300 px-3 py-2 text-sm"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-bold text-stone-700">
                          Nome da mãe
                        </label>
                        <input
                          type="text"
                          value={edited.nome_mae || ''}
                          onChange={(e) => setEdited({ ...edited, nome_mae: e.target.value })}
                          className="w-full rounded-xl border border-stone-300 px-3 py-2 text-sm"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-bold text-stone-700">CPF</label>
                        <input
                          type="text"
                          value={edited.cpf ? formatCPF(edited.cpf) : ''}
                          onChange={(e) => setEdited({ ...edited, cpf: formatCPF(e.target.value) })}
                          className="w-full rounded-xl border border-stone-300 px-3 py-2 text-sm"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-bold text-stone-700">
                          Telefone / WhatsApp
                        </label>
                        <input
                          type="text"
                          value={edited.telefone ? formatPhone(edited.telefone) : ''}
                          onChange={(e) =>
                            setEdited({ ...edited, telefone: formatPhone(e.target.value) })
                          }
                          className="w-full rounded-xl border border-stone-300 px-3 py-2 text-sm"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-bold text-stone-700">E-mail</label>
                        <input
                          type="email"
                          value={edited.email || ''}
                          onChange={(e) => setEdited({ ...edited, email: e.target.value })}
                          className="w-full rounded-xl border border-stone-300 px-3 py-2 text-sm"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-bold text-stone-700">CEP</label>
                        <input
                          type="text"
                          value={edited.endereco_cep ? formatCEP(edited.endereco_cep) : ''}
                          onChange={(e) =>
                            setEdited({ ...edited, endereco_cep: formatCEP(e.target.value) })
                          }
                          className="w-full rounded-xl border border-stone-300 px-3 py-2 text-sm"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-bold text-stone-700">Rua</label>
                        <input
                          type="text"
                          value={edited.endereco_rua || ''}
                          onChange={(e) => setEdited({ ...edited, endereco_rua: e.target.value })}
                          className="w-full rounded-xl border border-stone-300 px-3 py-2 text-sm"
                        />
                      </div>
                      <div className="grid grid-cols-2 gap-2">
                        <div>
                          <label className="mb-1 block text-xs font-bold text-stone-700">
                            Número
                          </label>
                          <input
                            type="text"
                            value={edited.endereco_numero || ''}
                            onChange={(e) =>
                              setEdited({ ...edited, endereco_numero: e.target.value })
                            }
                            className="w-full rounded-xl border border-stone-300 px-3 py-2 text-sm"
                          />
                        </div>
                        <div>
                          <label className="mb-1 block text-xs font-bold text-stone-700">
                            Bairro
                          </label>
                          <input
                            type="text"
                            value={edited.endereco_bairro || ''}
                            onChange={(e) =>
                              setEdited({ ...edited, endereco_bairro: e.target.value })
                            }
                            className="w-full rounded-xl border border-stone-300 px-3 py-2 text-sm"
                          />
                        </div>
                      </div>
                    </div>

                    <div className="rounded-2xl border border-stone-200 bg-stone-50 p-4 space-y-3">
                      <h3 className="text-xs font-extrabold uppercase tracking-wide text-stone-600">
                        Demais informações da ficha ({Object.keys(edited.dados_extras).length})
                      </h3>
                      {Object.keys(edited.dados_extras).length > 0 && (
                        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                          {Object.entries(edited.dados_extras).map(([k, v]) => (
                            <div key={k} className="flex items-center gap-1.5">
                              <span className="min-w-[100px] truncate text-xs font-bold text-stone-700" title={k}>
                                {k}:
                              </span>
                              <input
                                type="text"
                                value={v}
                                onChange={(e) =>
                                  setEdited({
                                    ...edited,
                                    dados_extras: { ...edited.dados_extras, [k]: e.target.value },
                                  })
                                }
                                className="flex-1 rounded-lg border border-stone-300 bg-white px-2.5 py-1 text-xs"
                              />
                              <button
                                type="button"
                                onClick={() => {
                                  const next = { ...edited.dados_extras }
                                  delete next[k]
                                  setEdited({ ...edited, dados_extras: next })
                                }}
                                className="rounded p-1 text-stone-400 hover:text-red-700 cursor-pointer"
                              >
                                <X className="h-3.5 w-3.5" />
                              </button>
                            </div>
                          ))}
                        </div>
                      )}

                      <div className="flex flex-wrap gap-2 pt-1">
                        <input
                          type="text"
                          placeholder="Campo (ex.: NIS)"
                          value={newExtraKey}
                          onChange={(e) => setNewExtraKey(e.target.value)}
                          className="w-36 rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-xs"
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
                            setEdited({
                              ...edited,
                              dados_extras: {
                                ...edited.dados_extras,
                                [newExtraKey.trim()]: newExtraVal.trim(),
                              },
                            })
                            setNewExtraKey('')
                            setNewExtraVal('')
                          }}
                          className="inline-flex items-center gap-1 rounded-lg border border-stone-300 bg-white px-3 py-1.5 text-xs font-bold text-stone-700 hover:bg-stone-100 cursor-pointer"
                        >
                          <Plus className="h-3.5 w-3.5" />
                          Adicionar
                        </button>
                      </div>
                    </div>
                  </div>
                )
              )}
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-stone-200 bg-stone-50 px-5 py-3.5">
          {!result ? (
            <>
              <span className="text-xs text-stone-500">
                Suporta fotos (JPG/PNG/WEBP) e PDF até 5 páginas / 10 MB.
              </span>
              <button
                type="button"
                disabled={queued.length === 0 || scanning}
                onClick={() => void handleRunScan()}
                className="inline-flex items-center gap-2 rounded-xl bg-[#1B4332] px-5 py-2.5 text-sm font-bold text-white hover:bg-[#143326] disabled:opacity-50 transition cursor-pointer"
              >
                {scanning ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Lendo documento...
                  </>
                ) : (
                  <>
                    <Sparkles className="h-4 w-4" />
                    Extrair dados da folha
                  </>
                )}
              </button>
            </>
          ) : (
            <>
              <button
                type="button"
                onClick={() => {
                  setResult(null)
                  setEdited(null)
                  setBatchStatus(null)
                }}
                className="rounded-xl border border-stone-300 bg-white px-4 py-2 text-xs font-bold text-stone-700 hover:bg-stone-100 cursor-pointer"
              >
                Escanear outra folha
              </button>
              <button
                type="button"
                onClick={handleApplyCurrent}
                className="inline-flex items-center gap-2 rounded-xl bg-[#1B4332] px-5 py-2.5 text-sm font-bold text-white hover:bg-[#143326] cursor-pointer"
              >
                <CheckCircle2 className="h-4 w-4" />
                Preencher formulário com estes dados
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
