import { useState, type FormEvent } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { Gift, Loader2, Lock, ShieldCheck } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { ApiError } from '../lib/api'

export function LoginPage() {
  const { user, login } = useAuth()
  const navigate = useNavigate()

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  if (user) {
    return <Navigate to="/painel" replace />
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    setSubmitting(true)
    try {
      await login(email.trim(), password)
      navigate('/painel', { replace: true })
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message)
      } else {
        setError('Não foi possível conectar ao servidor.')
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="min-h-screen bg-[#FAF9F6] flex flex-col justify-center px-4 py-10">
      <div className="mx-auto w-full max-w-md">
        <div className="rounded-3xl border border-stone-200 bg-white p-6 shadow-sm sm:p-8">
          <div className="mb-6 flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-[#1B4332] text-white">
              <Gift className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-xl font-extrabold text-stone-900">Natal Missionário</h1>
              <p className="text-xs text-stone-500">Portal exclusivo da equipe de voluntários</p>
            </div>
          </div>

          {error && (
            <div
              role="alert"
              className="mb-4 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm font-medium text-red-800"
            >
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label htmlFor="login-email" className="mb-1.5 block text-sm font-semibold text-stone-800">
                E-mail
              </label>
              <input
                id="login-email"
                type="email"
                autoComplete="email"
                placeholder="voluntario@natalmissionario.org"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                className="w-full min-h-[48px] rounded-xl border border-stone-300 bg-white px-4 py-3 text-base text-stone-900 focus:border-[#1B4332] focus:outline-none focus:ring-2 focus:ring-[#1B4332]/20"
              />
            </div>

            <div>
              <label htmlFor="login-pass" className="mb-1.5 block text-sm font-semibold text-stone-800">
                Senha
              </label>
              <input
                id="login-pass"
                type="password"
                autoComplete="current-password"
                placeholder="••••••••"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                className="w-full min-h-[48px] rounded-xl border border-stone-300 bg-white px-4 py-3 text-base text-stone-900 focus:border-[#1B4332] focus:outline-none focus:ring-2 focus:ring-[#1B4332]/20"
              />
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="mt-2 flex w-full min-h-[48px] items-center justify-center gap-2 rounded-xl bg-[#1B4332] px-5 py-3 text-base font-bold text-white hover:bg-[#143326] disabled:opacity-60 transition cursor-pointer"
            >
              {submitting ? (
                <>
                  <Loader2 className="h-5 w-5 animate-spin" />
                  Entrando...
                </>
              ) : (
                <>
                  <Lock className="h-4 w-4" />
                  Entrar no painel
                </>
              )}
            </button>
          </form>

          <div className="mt-6 flex items-center justify-center gap-1.5 border-t border-stone-200 pt-4 text-center text-xs text-stone-500">
            <ShieldCheck className="h-4 w-4 text-[#1B4332]" />
            Cadastros realizados exclusivamente pelos voluntários autorizados.
          </div>
        </div>
      </div>
    </div>
  )
}
