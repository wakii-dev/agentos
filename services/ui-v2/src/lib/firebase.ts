import { getApp, getApps, initializeApp } from "firebase/app";
import {
  browserPopupRedirectResolver,
  getAuth,
  GoogleAuthProvider,
  onAuthStateChanged,
  signInWithPopup,
  signOut as firebaseSignOut,
  type User,
} from "firebase/auth";
import { doc, getDocFromServer, getFirestore } from "firebase/firestore";
import { defineMessages, t } from "@/lib/i18n";
import firebaseConfig from "../../../../firebase-applet-config.json";

const fbMsgs = defineMessages({
  errMeetToken: {
    id: "shell.firebase.err-meet-token",
    defaultMessage: "Không nhận được quyền truy cập Google Meet. Vui lòng thử đăng nhập lại.",
    description: "Lỗi khi không nhận được Google Meet OAuth token",
  },
});

export const WORKSPACE_SCOPES = [
  "https://www.googleapis.com/auth/meetings.space.created",
] as const;

const app = getApps().length > 0 ? getApp() : initializeApp(firebaseConfig);

const PROVISIONED_DB_ID = "ai-studio-agentos-092948bd-8752-413f-bb67-03b22149b723";
const firestoreDatabaseId =
  (firebaseConfig as { firestoreDatabaseId?: string }).firestoreDatabaseId || PROVISIONED_DB_ID;

export const db = getFirestore(app, firestoreDatabaseId);
export const auth = getAuth(app);
export const googleProvider = new GoogleAuthProvider();
for (const scope of WORKSPACE_SCOPES) {
  googleProvider.addScope(scope);
}
googleProvider.setCustomParameters({ prompt: "select_account" });

// Keep Google Workspace access token strictly in memory (never localStorage/sessionStorage).
let cachedAccessToken: string | null = null;
let isSigningIn = false;

// Clear cached token automatically whenever the user signs out.
onAuthStateChanged(auth, (user) => {
  if (!user && !isSigningIn) {
    cachedAccessToken = null;
  }
});

export function getGoogleAccessToken(): string | null {
  return cachedAccessToken;
}

export function clearGoogleAccessToken(): void {
  cachedAccessToken = null;
}

export enum OperationType {
  CREATE = "create",
  UPDATE = "update",
  DELETE = "delete",
  LIST = "list",
  GET = "get",
  WRITE = "write",
}

export interface FirestoreErrorInfo {
  error: string;
  operationType: OperationType;
  path: string | null;
  authInfo: {
    userId: string | undefined;
    email: string | null | undefined;
    emailVerified: boolean | undefined;
    isAnonymous: boolean | undefined;
    tenantId: string | null | undefined;
    providerInfo: Array<{
      providerId: string;
      displayName: string | null;
      email: string | null;
      photoUrl: string | null;
    }>;
  };
}

export function handleFirestoreError(
  error: unknown,
  operationType: OperationType,
  path: string | null,
): never {
  const errInfo: FirestoreErrorInfo = {
    error: error instanceof Error ? error.message : String(error),
    authInfo: {
      userId: auth.currentUser?.uid,
      email: auth.currentUser?.email,
      emailVerified: auth.currentUser?.emailVerified,
      isAnonymous: auth.currentUser?.isAnonymous,
      tenantId: auth.currentUser?.tenantId,
      providerInfo:
        auth.currentUser?.providerData.map((provider) => ({
          providerId: provider.providerId,
          displayName: provider.displayName,
          email: provider.email,
          photoUrl: provider.photoURL,
        })) ?? [],
    },
    operationType,
    path,
  };
  console.error("Firestore Error: ", JSON.stringify(errInfo));
  throw new Error(JSON.stringify(errInfo));
}

export async function signInWithGoogleDesk(): Promise<User> {
  isSigningIn = true;
  try {
    const cred = await signInWithPopup(auth, googleProvider, browserPopupRedirectResolver);
    const oauthCred = GoogleAuthProvider.credentialFromResult(cred);
    if (oauthCred?.accessToken) {
      cachedAccessToken = oauthCred.accessToken;
    }
    return cred.user;
  } finally {
    isSigningIn = false;
  }
}

export async function authorizeGoogleMeetToken(): Promise<string> {
  isSigningIn = true;
  try {
    const cred = await signInWithPopup(auth, googleProvider, browserPopupRedirectResolver);
    const oauthCred = GoogleAuthProvider.credentialFromResult(cred);
    if (!oauthCred?.accessToken) {
      throw new Error(t(fbMsgs.errMeetToken));
    }
    cachedAccessToken = oauthCred.accessToken;
    return cachedAccessToken;
  } finally {
    isSigningIn = false;
  }
}

export async function signOutDesk(): Promise<void> {
  cachedAccessToken = null;
  await firebaseSignOut(auth);
}

let connectionCheckPromise: Promise<boolean> | null = null;

/**
 * Verifies connectivity to the provisioned Firestore database once per session.
 * Returns true if reachable (even when doc doesn't exist), false if offline/misconfigured.
 */
export function testConnection(): Promise<boolean> {
  if (connectionCheckPromise) return connectionCheckPromise;
  connectionCheckPromise = (async () => {
    try {
      await getDocFromServer(doc(db, "test", "connection"));
      return true;
    } catch (error) {
      const msg = error instanceof Error ? error.message : String(error);
      if (msg.includes("the client is offline")) {
        console.error("Please check your Firebase configuration.");
        return false;
      }
      // Permission-denied when signed out still proves the server is reachable.
      return true;
    }
  })();
  return connectionCheckPromise;
}

export { firebaseConfig };
