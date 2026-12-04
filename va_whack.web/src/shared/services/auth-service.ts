/** @format */

import apiClient from '../utils/api-client.util';

export const AuthService = {
	requestPasswordReset: (email: string) => apiClient.post('/auth/password-reset/request', { email }),
	completePasswordReset: (email: string, code: string, password: string, challenge: string, username?: string) =>
		apiClient.post('/auth/password-reset/complete', { email, code, password, challenge, username }),
	/**
	 * Registers a player and signs them in.
	 *
	 * There is no PIN to confirm any more, so the account is usable at once and this returns the same token
	 * shape as login. The separate verify call it used to need is gone.
	 */
	registerPlayer: async (name: string, username: string, password: string, email: string, age_group: string) => {
		const response = await apiClient.post('/players/register', { name, username, password, email, age_group });
		return response;
	},

	/** Signs in with a username and password. Replaces the request-a-PIN then exchange-the-PIN pair. */
	login: async (username: string, password: string) => {
		const response = await apiClient.post('/auth/token', { username, password });
		return response;
	},
};
