// @vitest-environment jsdom
// Walks the research-study entry as a Prolific participant does: the Prolific
// link on "/", the language page, welcome, consent, guide, and the study,
// and checks that PROLIFIC_PID, STUDY_ID and SESSION_ID reach the session.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, useLocation } from 'react-router-dom'

const startSession = vi.fn()
vi.mock('./api', async (importOriginal) => {
  const real = await importOriginal()
  const pending = () => new Promise(() => {})
  return {
    ...real,
    startSession: (...args) => startSession(...args),
    issueChallenge: vi.fn(pending),
    submitChallenge: vi.fn(pending),
  }
})

const { default: App } = await import('./App')
const { LanguageProvider } = await import('./i18n/LanguageContext')

function Where() {
  const { pathname, search } = useLocation()
  return <output data-testid="where">{pathname + search}</output>
}

function renderAt(url) {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <LanguageProvider>
        <App />
        <Where />
      </LanguageProvider>
    </MemoryRouter>,
  )
}

const where = () => screen.getByTestId('where').textContent
const ENTRY = '/?PROLIFIC_PID=PID123&STUDY_ID=STUDY456&SESSION_ID=SESS789'

beforeEach(() => {
  localStorage.clear()
  sessionStorage.clear()
  startSession.mockReset()
  startSession.mockResolvedValue({
    data: { session_id: 's-1', participant_id: 'p-1', block_order: ['perceptual', 'reasoning', 'attention', 'biometric'] },
  })
  window.matchMedia ??= () => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} })
})
afterEach(cleanup)

describe('Prolific entry flow', () => {
  it('carries PROLIFIC_PID, STUDY_ID and SESSION_ID from the link into the saved session', async () => {
    renderAt(ENTRY)

    // "/" with Prolific parameters goes to the study entry, query intact.
    await screen.findByText('Choose your language')
    expect(where()).toBe('/study-entry?PROLIFIC_PID=PID123&STUDY_ID=STUDY456&SESSION_ID=SESS789')

    fireEvent.click(screen.getAllByRole('button', { name: /English/ })[0])
    await screen.findByText('Participant ID detected')
    expect(where()).toBe('/welcome?PROLIFIC_PID=PID123&STUDY_ID=STUDY456&SESSION_ID=SESS789')

    fireEvent.click(screen.getByRole('button', { name: 'Start Study' }))
    await waitFor(() => expect(where()).toBe('/consent'))
    fireEvent.click(screen.getByRole('checkbox'))
    fireEvent.click(screen.getByRole('button', { name: 'Continue' }))
    await waitFor(() => expect(where()).toBe('/guide'))

    fireEvent.click(screen.getAllByRole('button', { name: /Start 20 Challenges/ })[0])
    await waitFor(() => expect(startSession).toHaveBeenCalledTimes(1))
    expect(where()).toBe('/study')
    expect(startSession).toHaveBeenCalledWith('PID123', 'STUDY456', { prolificSessionId: 'SESS789' })
  })

  it('still sends the IDs after a reload on /study (App state lost)', async () => {
    const first = renderAt(ENTRY)
    await screen.findByText('Choose your language')
    fireEvent.click(screen.getAllByRole('button', { name: /English/ })[0])
    await screen.findByText('Participant ID detected')
    first.unmount()

    // A fresh App, as after a reload, opened directly on the study.
    localStorage.setItem('hco_study_eligible', '1')
    await act(async () => {
      renderAt('/study')
    })
    await waitFor(() => expect(startSession).toHaveBeenCalledTimes(1))
    expect(startSession).toHaveBeenCalledWith('PID123', 'STUDY456', { prolificSessionId: 'SESS789' })
  })

  it('without Prolific parameters, / is the public home page', async () => {
    renderAt('/')
    await screen.findByText('Can you prove you are human?')
    expect(where()).toBe('/')
  })
})
