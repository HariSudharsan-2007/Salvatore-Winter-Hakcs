/** Cognito SRP sign-in (the web app client allows SRP only). The session is kept by the Cognito library. */
import {
  AuthenticationDetails,
  CognitoUser,
  CognitoUserPool,
  type CognitoUserSession,
} from "amazon-cognito-identity-js";

let pool: CognitoUserPool | null = null;

function userPool(): CognitoUserPool {
  const UserPoolId = import.meta.env.VITE_USER_POOL_ID;
  const ClientId = import.meta.env.VITE_USER_POOL_CLIENT_ID;
  if (!UserPoolId || !ClientId) throw new Error("Sign-in is not configured for this build.");
  pool ??= new CognitoUserPool({ UserPoolId, ClientId });
  return pool;
}

export function signIn(email: string, password: string): Promise<void> {
  const user = new CognitoUser({ Username: email, Pool: userPool() });
  return new Promise((resolve, reject) => {
    user.authenticateUser(new AuthenticationDetails({ Username: email, Password: password }), {
      onSuccess: () => resolve(),
      onFailure: (err) => reject(err),
      newPasswordRequired: () => reject(new Error("This account still needs a permanent password.")),
    });
  });
}

/** Current ID token, refreshed by the library when expired; null when signed out. */
export function getIdToken(): Promise<string | null> {
  if (!import.meta.env.VITE_USER_POOL_ID) return Promise.resolve(null);
  const user = userPool().getCurrentUser();
  if (!user) return Promise.resolve(null);
  return new Promise((resolve) => {
    user.getSession((err: Error | null, session: CognitoUserSession | null) =>
      resolve(!err && session?.isValid() ? session.getIdToken().getJwtToken() : null),
    );
  });
}

export function signOut(): void {
  userPool().getCurrentUser()?.signOut();
}
