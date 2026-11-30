/** @format */

import type { IUserDetails } from '..';

export interface IUser {
	id: string;
	name: string;
	email: string;
}

export interface IAuthContext {
	user: IUserDetails | null;
	token: string | null;
	login: (user: IUserDetails, token: string) => void;
	logout: () => void;
}

export interface ILoginPayload {
	username: string;
	password: string;
}

export interface IRegisterPayload {
	name: string;
	username: string;
	password: string;
	email: string;
	age_group: string;
}
