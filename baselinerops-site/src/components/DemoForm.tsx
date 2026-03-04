import { FormEvent, useMemo, useRef, useState } from 'react'

type LeadFormState = 'idle' | 'submitting' | 'success' | 'error'

type LeadFormErrors = {
  fullName?: string
  workEmail?: string
  company?: string
}

type FormValues = {
  fullName: string
  workEmail: string
  company: string
  fleetSize: string
  message: string
  website: string
}

const initialValues: FormValues = {
  fullName: '',
  workEmail: '',
  company: '',
  fleetSize: '1-100',
  message: '',
  website: '',
}

function validate(form: FormValues): LeadFormErrors {
  const errors: LeadFormErrors = {}

  if (!form.fullName.trim()) {
    errors.fullName = 'Full name is required.'
  }

  const email = form.workEmail.trim()
  const emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]+$/
  if (!email) {
    errors.workEmail = 'Work email is required.'
  } else if (!emailPattern.test(email)) {
    errors.workEmail = 'Use a valid work email address.'
  }

  if (!form.company.trim()) {
    errors.company = 'Company is required.'
  }

  return errors
}

export default function DemoForm() {
  const [form, setForm] = useState<FormValues>(initialValues)
  const [errors, setErrors] = useState<LeadFormErrors>({})
  const [leadState, setLeadState] = useState<LeadFormState>('idle')
  const [submitMessage, setSubmitMessage] = useState('')
  const fullNameRef = useRef<HTMLInputElement | null>(null)
  const workEmailRef = useRef<HTMLInputElement | null>(null)
  const companyRef = useRef<HTMLInputElement | null>(null)

  const leadEndpoint = import.meta.env.VITE_LEAD_FORM_ENDPOINT ?? '/api/leads'

  const stateMessage = useMemo(() => {
    if (leadState === 'success') {
      return 'Thanks. A Baseliner specialist will reach out shortly.'
    }
    if (leadState === 'error') {
      return submitMessage || 'Something failed while submitting. Please try again.'
    }
    return ''
  }, [leadState, submitMessage])

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    const fieldErrors = validate(form)
    setErrors(fieldErrors)

    if (Object.keys(fieldErrors).length > 0) {
      setLeadState('error')
      setSubmitMessage('Please correct the highlighted fields and submit again.')
      if (fieldErrors.fullName) {
        fullNameRef.current?.focus()
      } else if (fieldErrors.workEmail) {
        workEmailRef.current?.focus()
      } else if (fieldErrors.company) {
        companyRef.current?.focus()
      }
      return
    }

    setLeadState('submitting')
    setSubmitMessage('')

    try {
      const response = await fetch(leadEndpoint, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          fullName: form.fullName.trim(),
          workEmail: form.workEmail.trim(),
          company: form.company.trim(),
          fleetSize: form.fleetSize,
          message: form.message.trim(),
          source: 'baselinerops.com',
          website: form.website.trim(),
        }),
      })

      if (!response.ok) {
        throw new Error(`Lead form failed with status ${response.status}`)
      }

      setLeadState('success')
      setErrors({})
      setForm(initialValues)
    } catch (err) {
      setLeadState('error')
      setSubmitMessage('Submission failed. You can also email sales@baselinerops.com.')
      console.error(err)
    }
  }

  return (
    <form className="lead-form" onSubmit={onSubmit} noValidate>
      <div className="field-grid">
        <label>
          Full name
          <input
            type="text"
            name="fullName"
            autoComplete="name"
            ref={fullNameRef}
            value={form.fullName}
            onChange={(event) => setForm((prev) => ({ ...prev, fullName: event.target.value }))}
            aria-invalid={errors.fullName ? 'true' : 'false'}
          />
          {errors.fullName ? <small role="alert">{errors.fullName}</small> : null}
        </label>

        <label>
          Work email
          <input
            type="email"
            name="workEmail"
            autoComplete="email"
            inputMode="email"
            spellCheck={false}
            ref={workEmailRef}
            value={form.workEmail}
            onChange={(event) => setForm((prev) => ({ ...prev, workEmail: event.target.value }))}
            aria-invalid={errors.workEmail ? 'true' : 'false'}
          />
          {errors.workEmail ? <small role="alert">{errors.workEmail}</small> : null}
        </label>

        <label>
          Company
          <input
            type="text"
            name="company"
            autoComplete="organization"
            ref={companyRef}
            value={form.company}
            onChange={(event) => setForm((prev) => ({ ...prev, company: event.target.value }))}
            aria-invalid={errors.company ? 'true' : 'false'}
          />
          {errors.company ? <small role="alert">{errors.company}</small> : null}
        </label>

        <label>
          Managed endpoints
          <select
            name="fleetSize"
            value={form.fleetSize}
            onChange={(event) => setForm((prev) => ({ ...prev, fleetSize: event.target.value }))}
          >
            <option value="1-100">1-100</option>
            <option value="101-500">101-500</option>
            <option value="501-2500">501-2500</option>
            <option value="2501+">2501+</option>
          </select>
        </label>
      </div>

      <label>
        What should we stabilize first?
        <textarea
          name="message"
          rows={4}
          autoComplete="off"
          placeholder="Drift visibility, assignment safety, remediation automation, evidence closure..."
          value={form.message}
          onChange={(event) => setForm((prev) => ({ ...prev, message: event.target.value }))}
        />
      </label>

      <label className="lead-form-honeypot" aria-hidden="true">
        Website
        <input
          type="text"
          name="website"
          tabIndex={-1}
          autoComplete="off"
          value={form.website}
          onChange={(event) => setForm((prev) => ({ ...prev, website: event.target.value }))}
        />
      </label>

      <div className="form-actions">
        <button className="button button-primary" type="submit" disabled={leadState === 'submitting'}>
          {leadState === 'submitting' ? 'Submitting…' : 'Request Demo'}
        </button>
        <p>By submitting, you agree to be contacted about Baseliner services.</p>
      </div>

      <p className="form-status" role="status" aria-live="polite">
        {stateMessage}
      </p>
    </form>
  )
}
