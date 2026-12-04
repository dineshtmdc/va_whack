import { useState, type FormEvent } from 'react';
import { labels, useUIStore } from '../../shared';
import { AuthService } from '../../shared/services/auth-service';

interface Props {
	onBack: () => void;
	onComplete: (username: string) => void;
}

export const PasswordReset = ({ onBack, onComplete }: Props) => {
	const lang = useUIStore((s) => s.lang);
	const toggleLang = useUIStore((s) => s.toggleLang);
	const t = labels[lang].recovery;
	const [challenge, setChallenge] = useState('');
	const [reference, setReference] = useState('');
	const [email, setEmail] = useState('');
	const [sent, setSent] = useState(false);
	const [code, setCode] = useState('');
	const [username, setUsername] = useState('');
	const [password, setPassword] = useState('');
	const [confirmation, setConfirmation] = useState('');
	const [busy, setBusy] = useState(false);
	const [message, setMessage] = useState('');
	const [error, setError] = useState<keyof typeof t | ''>('');

	const showError = (error: unknown) => {
		const response = (error as { response?: { status?: number; data?: { detail?: unknown } } }).response;
		const detail = response?.data?.detail;
		if (response?.status === 429) setError('rateLimited');
		else if (detail === 'Invalid or expired reset code') setError('invalidCode');
		else if (detail === 'Choose a username for your existing account') setError('usernameRequired');
		else if (typeof detail === 'string' && detail.startsWith('Username already taken')) setError('usernameTaken');
		else setError('failure');
	};

	const requestCode = async () => {
		if (busy) return;
		setBusy(true);
		setError('');
		setMessage('');
		try {
			const response = await AuthService.requestPasswordReset(email.trim());
			setMessage('sent');
			setChallenge(response.data.challenge);
			setReference(response.data.reference);
			setCode('');
			setSent(true);
		} catch (error) {
			showError(error);
		} finally {
			setBusy(false);
		}
	};

	const submit = async (event: FormEvent) => {
		event.preventDefault();
		if (busy) return;
		if (!sent) return requestCode();
		setError('');
		if (Array.from(password).length < 8 || new TextEncoder().encode(password).length > 72) {
			setError('passwordLength');
			return;
		}
		if (password !== confirmation) {
			setError('mismatch');
			return;
		}
		setBusy(true);
		try {
			const response = await AuthService.completePasswordReset(email.trim(), code.trim(), password, challenge, username.trim() || undefined);
			onComplete(response.data.username);
		} catch (error) {
			showError(error);
		} finally {
			setBusy(false);
		}
	};

	const inputClass = 'w-full border border-gray-300 rounded-md px-3 py-2';
	return (
		<div className='min-h-screen bg-gray-100 flex items-center justify-center p-4'>
			<div className='bg-white shadow-xl rounded-xl border border-gray-200 p-8 w-full max-w-xl space-y-4'>
				<button type='button' onClick={toggleLang} className='text-blue-700 underline'>{labels[lang].langToggle}</button>
				<h1 className='text-2xl font-bold text-gray-800'>{t.title}</h1>
				<p>{t.intro}</p>
				{message && <p role='status' className='p-3 bg-blue-50 rounded'>{t.sent}</p>}
				{error && <p role='alert' className='p-3 bg-red-50 text-red-700 rounded'>{t[error]}</p>}
				<form onSubmit={submit} className='space-y-4'>
					<div>
						<label htmlFor='reset-email'>{t.email}</label>
						<input id='reset-email' type='email' autoComplete='email' value={email} onChange={(event) => setEmail(event.target.value)} required readOnly={sent} disabled={busy} className={inputClass} />
					</div>
					{sent && <>
						<p>{t.reference}: <strong>{reference}</strong></p>
						<div>
							<label htmlFor='reset-code'>{t.code}</label>
							<input id='reset-code' autoComplete='one-time-code' autoCapitalize='none' spellCheck={false} pattern='[A-Za-z0-9_-]{32}' maxLength={32} value={code} onChange={(event) => setCode(event.target.value.trim())} required disabled={busy} className={inputClass} />
							<p className='text-sm text-gray-600'>{t.codeHint}</p>
						</div>
						<div>
							<label htmlFor='reset-username'>{t.username}</label>
							<input id='reset-username' autoComplete='username' maxLength={100} value={username} onChange={(event) => setUsername(event.target.value)} disabled={busy} className={inputClass} />
							<p className='text-sm text-gray-600'>{t.usernameHint}</p>
						</div>
						<div>
							<label htmlFor='reset-password'>{t.password}</label>
							<input id='reset-password' type='password' autoComplete='new-password' required value={password} onChange={(event) => setPassword(event.target.value)} disabled={busy} className={inputClass} />
						</div>
						<div>
							<label htmlFor='reset-confirm'>{t.confirm}</label>
							<input id='reset-confirm' type='password' autoComplete='new-password' required value={confirmation} onChange={(event) => setConfirmation(event.target.value)} disabled={busy} className={inputClass} />
						</div>
					</>}
					<button type='submit' disabled={busy} className='w-full bg-green-700 text-white py-2 rounded font-semibold disabled:opacity-50'>{busy ? t.wait : sent ? t.save : t.send}</button>
				</form>
				{sent && <div className='flex justify-between gap-4'>
					<button type='button' disabled={busy} onClick={requestCode} className='text-blue-700 underline disabled:opacity-50'>{t.resend}</button>
					<button type='button' disabled={busy} onClick={() => { setSent(false); setCode(''); setPassword(''); setConfirmation(''); setMessage(''); setError(''); }} className='text-blue-700 underline'>{t.otherEmail}</button>
				</div>}
				<button type='button' disabled={busy} onClick={onBack} className='text-blue-700 underline'>{t.back}</button>
			</div>
		</div>
	);
};
