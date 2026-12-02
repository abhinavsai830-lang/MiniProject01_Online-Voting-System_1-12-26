import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { CircleAlert, Upload } from 'lucide-react'
import {
  getApiErrorMessage,
  importVoterCsv,
  previewVoterCsv,
  type VoterImportPreview,
} from '../services/api'

interface CsvVoterImportProps {
  electionId: string
  disabled: boolean
}

function CsvVoterImport({ electionId, disabled }: CsvVoterImportProps) {
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<VoterImportPreview | null>(null)
  const [success, setSuccess] = useState('')
  const previewMutation = useMutation({
    mutationFn: (selectedFile: File) => previewVoterCsv(electionId, selectedFile),
    onSuccess: (result) => {
      setPreview(result)
      setSuccess('')
    },
  })
  const importMutation = useMutation({
    mutationFn: (selectedFile: File) => importVoterCsv(electionId, selectedFile),
    onSuccess: (result) => {
      setSuccess(
        `Imported ${result.imported_count}; reactivated ${result.reactivated_count}; already eligible ${result.already_assigned_count}.`,
      )
      setPreview(null)
      setFile(null)
      previewMutation.reset()
    },
  })

  const error = previewMutation.error ?? importMutation.error

  return (
    <section className="csv-import-panel" aria-label="CSV voter import">
      <h3>Import eligible voters</h3>
      <p className="muted-copy">
        Upload a UTF-8 CSV with one <code>email</code> column. Voters must already
        have signed in and be active organization voters.
      </p>
      <label className="csv-file-input">
        Voter CSV
        <input
          type="file"
          accept=".csv,text/csv"
          disabled={disabled || previewMutation.isPending || importMutation.isPending}
          onChange={(event) => {
            setFile(event.target.files?.[0] ?? null)
            setPreview(null)
            setSuccess('')
            previewMutation.reset()
            importMutation.reset()
          }}
        />
      </label>
      <div className="management-actions">
        <button
          className="button button-secondary"
          type="button"
          disabled={!file || disabled || previewMutation.isPending || importMutation.isPending}
          onClick={() => file && previewMutation.mutate(file)}
        >
          <Upload size={15} /> {previewMutation.isPending ? 'Checking CSV…' : 'Preview import'}
        </button>
        <button
          className="button button-primary"
          type="button"
          disabled={
            !file ||
            !preview ||
            preview.invalid_count > 0 ||
            disabled ||
            previewMutation.isPending ||
            importMutation.isPending
          }
          onClick={() => file && importMutation.mutate(file)}
        >
          {importMutation.isPending ? 'Importing…' : 'Confirm import'}
        </button>
      </div>
      {error && (
        <p className="form-error" role="alert">
          <CircleAlert size={15} /> {getApiErrorMessage(error)}
        </p>
      )}
      {success && <p className="workspace-notice" role="status">{success}</p>}
      {preview && (
        <div className="csv-preview" aria-label="Voter import preview">
          <p>
            {preview.ready_count} ready · {preview.already_assigned_count} already eligible ·{' '}
            {preview.invalid_count} invalid
          </p>
          <ul>
            {preview.rows.map((row) => (
              <li key={row.row_number} className={`csv-row csv-row-${row.status}`}>
                <span>Row {row.row_number}: {row.email ?? '(empty email)'}</span>
                <strong>{row.status.replace('_', ' ')}</strong>
                {row.message && <small>{row.message}</small>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}

export default CsvVoterImport
