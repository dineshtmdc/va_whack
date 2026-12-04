import { useState, type FormEvent } from 'react';
import { AuthService } from '../../shared/services/auth-service';

interface Props {
	onBack: () => void;
	onComplete: (username: string) => void;
}

export const PasswordReset = ({ onBack, onComplete }: Props) => {
	const [email, setEmail] = useState('');
	const [sent, setSent] = useState(false);
	const [code, setCode] = useState('');
	const [username, setUsername] = useState('');
	const [password, setPassword] = useState('');
	const [confirmation, setConfirmation] = useState('');
	const [busy, setBusy] = useState(false);
	const [message, setMessage] = useState('');
	const [error, setError] = useState('');

	const showError = (error: unknown) => {
		const detail = (error as { response?: { data?: { detail?: string | { msg: string }[] } } }).response?.data?.detail;
		setError(Array.isArray(detail) ? detail.map((item) => item.msg).join(' ') : detail || 'Unable to reset your password. Please try again.');
	};

	const requestCode = async () => {
		if (busy) return;
		setBusy(true);
		setError('');
		setMessage('');
		try {
			const response = await AuthService.requestPasswordReset(email.trim());
			setMessage(response.data.message);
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
			setError('Use at least 8 characters and no more than 72 UTF-8 bytes for your password.');
			return;
		}
		if (password !== confirmation) {
			setError('Passwords do not match.');
			return;
		}
		setBusy(true);
		try {
			const response = await AuthService.completePasswordReset(email.trim(), code, password, username.trim() || undefined);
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
				<h1 className='text-2xl font-bold text-gray-800'>Reset password or set up an existing account</h1>
				<p>Use the email address you registered with. If you previously signed in using email PINs, you can choose a username and password here. Your results and history will be kept.</p>
				{message && <p role='status' className='p-3 bg-blue-50 rounded'>{message}</p>}
				{error && <p role='alert' className='p-3 bg-red-50 text-red-700 rounded'>{error}</p>}
				<form onSubmit={submit} className='space-y-4'>
					<div>
						<label htmlFor='reset-email'>Registered email</label>
						<input id='reset-email' type='email' autoComplete='email' value={email} onChange={(event) => setEmail(event.target.value)} required readOnly={sent} disabled={busy} className={inputClass} />
					</div>
					{sent && <>
						<div>
							<label htmlFor='reset-code'>Six-digit reset code</label>
							<input id='reset-code' inputMode='numeric' autoComplete='one-time-code' pattern='[0-9]{6}' maxLength={6} value={code} onChange={(event) => setCode(event.target.value.replace(/\D/g, ''))} required disabled={busy} className={inputClass} />
							<p className='text-sm text-gray-600'>Expires in 15 minutes. Use the code from your latest reset email.</p>
						</div>
						<div>
							<label htmlFor='reset-username'>Choose a username (only for previous PIN-only accounts)</label>
							<input id='reset-username' autoComplete='username' maxLength={100} value={username} onChange={(event) => setUsername(event.target.value)} disabled={busy} className={inputClass} />
							<p className='text-sm text-gray-600'>If you already have a username, it stays unchanged and will be shown after reset.</p>
						</div>
						<div>
							<label htmlFor='reset-password'>New password</label>
							<input id='reset-password' type='password' autoComplete='new-password' required value={password} onChange={(event) => setPassword(event.target.value)} disabled={busy} className={inputClass} />
						</div>
						<div>
							<label htmlFor='reset-confirm'>Confirm new password</label>
							<input id='reset-confirm' type='password' autoComplete='new-password' required value={confirmation} onChange={(event) => setConfirmation(event.target.value)} disabled={busy} className={inputClass} />
						</div>
					</>}
					<button type='submit' disabled={busy} className='w-full bg-green-700 text-white py-2 rounded font-semibold disabled:opacity-50'>{busy ? 'Please wait…' : sent ? 'Save password' : 'Send reset code'}</button>
				</form>
				{sent && <div className='flex justify-between gap-4'>
					<button type='button' disabled={busy} onClick={requestCode} className='text-blue-700 underline disabled:opacity-50'>Resend code</button>
					<button type='button' disabled={busy} onClick={() => { setSent(false); setCode(''); setPassword(''); setConfirmation(''); setMessage(''); setError(''); }} className='text-blue-700 underline'>Use another email</button>
				</div>}
				<button type='button' disabled={busy} onClick={onBack} className='text-blue-700 underline'>Back to login</button>
			</div>
		</div>
	);
};
