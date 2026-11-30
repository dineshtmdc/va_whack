import { useCallback, useEffect, useState } from 'react';
import apiClient from '../../shared/utils/api-client.util';

export const ReportEmailConfirmation = () => {
	const [status, setStatus] = useState<{ email: string; verified: boolean } | null>(null);
	const [code, setCode] = useState('');
	const [busy, setBusy] = useState(false);
	const [message, setMessage] = useState('');

	const showError = useCallback((error: unknown) => {
		const detail = (error as { response?: { data?: { detail?: unknown } } }).response?.data?.detail;
		setMessage(typeof detail === 'string' ? detail : 'Could not confirm your report email. Please try again.');
	}, []);

	const loadStatus = useCallback(async () => {
		setBusy(true);
		try {
			const response = await apiClient.get('/players/report-email');
			setStatus(response.data);
			setMessage('');
		} catch (error) {
			showError(error);
		} finally {
			setBusy(false);
		}
	}, [showError]);

	useEffect(() => { void loadStatus(); }, [loadStatus]);

	const submit = async (confirm: boolean) => {
		if (busy) return;
		setBusy(true);
		setMessage('');
		try {
			const response = await apiClient.post(
				confirm ? '/players/report-email/confirm' : '/players/report-email/request-confirmation',
				confirm ? { code } : undefined,
			);
			setMessage(response.data.message);
			if (confirm) setStatus((current) => current ? { ...current, verified: true } : current);
		} catch (error) {
			showError(error);
		} finally {
			setBusy(false);
		}
	};

	return (
		<section className='my-4 p-4 bg-white rounded border border-gray-200' aria-label='Report email confirmation'>
			<h2 className='font-semibold'>Report email</h2>
			{status ? <p>{status.email} — {status.verified ? 'Confirmed' : 'Confirmation required'}</p> : <p>Loading report email…</p>}
			{status && !status.verified && (
				<>
					<p className='my-2 text-sm'>Confirm this address before emailing reports. You can sign in and play without confirming it.</p>
					<button type='button' disabled={busy} onClick={() => submit(false)} className='px-3 py-2 rounded bg-blue-700 text-white disabled:opacity-50'>Send confirmation code</button>
					<form className='mt-3 flex flex-wrap items-center gap-2' onSubmit={(event) => { event.preventDefault(); void submit(true); }}>
						<label htmlFor='report-email-code'>Six-digit code</label>
						<input id='report-email-code' inputMode='numeric' autoComplete='one-time-code' pattern='[0-9]{6}' maxLength={6} required value={code} onChange={(event) => setCode(event.target.value.replace(/\D/g, ''))} className='border rounded p-2' />
						<button type='submit' disabled={busy || code.length !== 6} className='px-3 py-2 rounded bg-green-700 text-white disabled:opacity-50'>Confirm email</button>
					</form>
				</>
			)}
			{message && <p className='mt-2' role='status'>{message}</p>}
			{!status && !busy && <button onClick={loadStatus} className='underline'>Retry</button>}
		</section>
	);
};
