import type { User } from "firebase/auth";
import {
  collection,
  doc,
  getDoc,
  limit,
  onSnapshot,
  orderBy,
  query,
  serverTimestamp,
  setDoc,
  updateDoc,
  where,
  writeBatch,
  type Timestamp,
  type Unsubscribe,
} from "firebase/firestore";
import { t } from "@/lib/i18n";
import { db, handleFirestoreError, OperationType } from "@/lib/firebase";
import { baDevSyncMsgs } from "./deskLogicMessages";

export type TeamRole = "ba" | "dev" | "pm" | "qa";
export type ThreadStatus = "open" | "waiting_info" | "resolved";
export type MessageKind = "chat" | "question" | "decision";
export type QuestionSeverity = "none" | "blocker" | "non_blocker";
export type ResolutionStatus = "na" | "open" | "resolved";
export type ResolutionOption = "" | "A" | "B" | "custom";

export const TEAM_ROLES: Array<{ id: TeamRole; label: string }> = [
  { id: "ba", label: "BA" },
  { id: "dev", label: "DEV" },
  { id: "pm", label: "PM" },
  { id: "qa", label: "QA" },
];

export const MAX_THREAD_MEMBERS = 20;
export const THREAD_LIST_LIMIT = 30;
export const MESSAGE_LIST_LIMIT = 50;

export interface UserPublicProfile {
  uid: string;
  displayName: string;
  role: TeamRole;
  photoURL: string;
  createdAt?: Timestamp | null;
  updatedAt?: Timestamp | null;
}

export interface BaDevThread {
  id: string;
  title: string;
  jiraKey: string;
  ownerId: string;
  memberUids: string[];
  status: ThreadStatus;
  openBlockerCount: number;
  decisionCount: number;
  lastMessagePreview: string;
  createdAt?: Timestamp | null;
  updatedAt?: Timestamp | null;
}

export interface BaDevMessage {
  id: string;
  threadId: string;
  senderUid: string;
  senderName: string;
  senderRole: TeamRole;
  kind: MessageKind;
  body: string;
  severity: QuestionSeverity;
  optionA: string;
  optionB: string;
  resolutionStatus: ResolutionStatus;
  selectedOption: ResolutionOption;
  decisionNote: string;
  resolvedByUid: string;
  resolvedByName: string;
  createdAt?: Timestamp | null;
  updatedAt?: Timestamp | null;
}

export interface BaDevDeskSummary {
  threadCount: number;
  openBlockers: number;
  decisionCount: number;
}

const JIRA_KEY_RE = /^[A-Z][A-Z0-9_]{0,14}-[0-9]{1,8}$/;
const VALID_ID_RE = /^[a-zA-Z0-9_-]{4,64}$/;
const ROLE_SET = new Set<TeamRole>(["ba", "dev", "pm", "qa"]);

export function sanitizeText(raw: string, maxLen: number): string {
  return raw.replace(/\s+/g, " ").trim().slice(0, maxLen);
}

export function sanitizeMultilineText(raw: string, maxLen: number): string {
  return raw.trim().slice(0, maxLen);
}

export function sanitizeJiraKey(raw: string): string {
  const upper = raw.trim().toUpperCase().slice(0, 32);
  if (!upper) return "";
  return JIRA_KEY_RE.test(upper) ? upper : "";
}

export function isValidJiraKeyInput(raw: string): boolean {
  const upper = raw.trim().toUpperCase();
  return upper === "" || JIRA_KEY_RE.test(upper);
}

export function sanitizeHttpsOrEmpty(raw?: string | null): string {
  const trimmed = (raw ?? "").trim().slice(0, 500);
  if (!trimmed) return "";
  return trimmed.startsWith("https://") ? trimmed : "";
}

export function sanitizeRole(raw?: string | null): TeamRole {
  return raw && ROLE_SET.has(raw as TeamRole) ? (raw as TeamRole) : "dev";
}

export function isValidFirestoreId(id: string): boolean {
  return VALID_ID_RE.test(id);
}

export function buildRandomDocId(prefix: string): string {
  const cleanPrefix = prefix.replace(/[^a-zA-Z0-9_-]/g, "").slice(0, 8) || "id";
  const ts = Date.now().toString(36);
  const rand =
    typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
      ? crypto.randomUUID().replace(/-/g, "").slice(0, 10)
      : Math.floor(Math.random() * 1e9).toString(36);
  return `${cleanPrefix}_${ts}_${rand}`.slice(0, 64);
}

export function buildDisplayName(user: User, fallback?: string): string {
  const raw = user.displayName || fallback || user.email?.split("@")[0] || t(baDevSyncMsgs.memberFallback);
  return sanitizeText(raw, 80) || t(baDevSyncMsgs.memberFallback);
}

export function summarizeThreads(threads: BaDevThread[]): BaDevDeskSummary {
  let openBlockers = 0;
  let decisionCount = 0;
  for (const t of threads) {
    openBlockers += Math.max(0, t.openBlockerCount || 0);
    decisionCount += Math.max(0, t.decisionCount || 0);
  }
  return {
    threadCount: threads.length,
    openBlockers,
    decisionCount,
  };
}

export function sortThreadsByUpdatedDesc(threads: BaDevThread[]): BaDevThread[] {
  return [...threads].sort((a, b) => {
    const ta = a.updatedAt?.toMillis?.() ?? 0;
    const tb = b.updatedAt?.toMillis?.() ?? 0;
    return tb - ta;
  });
}

export function formatBaDevTimestamp(ts?: Timestamp | null): string {
  if (!ts || typeof ts.toDate !== "function") return t(baDevSyncMsgs.justNow);
  const d = ts.toDate();
  return d.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" });
}

export function formatDecisionContextForBot(thread: BaDevThread, message: BaDevMessage): string {
  const header = thread.jiraKey ? `[${thread.jiraKey}] ${thread.title}` : thread.title;
  if (message.kind === "question") {
    const chosen =
      message.selectedOption === "A" && message.optionA
        ? `Option A: ${message.optionA}`
        : message.selectedOption === "B" && message.optionB
          ? `Option B: ${message.optionB}`
          : t(baDevSyncMsgs.customPick);
    return [
      t(baDevSyncMsgs.ctxHeaderQ, { header }),
      t(baDevSyncMsgs.ctxQuestionLine, {
        sev: message.severity === "blocker" ? "Blocker" : "Non-blocker",
        body: message.body,
      }),
      t(baDevSyncMsgs.ctxChosenLine, { chosen }),
      t(baDevSyncMsgs.ctxNoteLine, { note: message.decisionNote }),
      t(baDevSyncMsgs.ctxResolverLine, { name: message.resolvedByName || message.senderName }),
      t(baDevSyncMsgs.ctxApplyCriteria),
    ].join("\n");
  }
  return [
    t(baDevSyncMsgs.ctxHeaderDec, { header }),
    t(baDevSyncMsgs.ctxBodyLine, { body: message.body }),
    message.decisionNote ? t(baDevSyncMsgs.ctxSimpleNote, { note: message.decisionNote }) : "",
    t(baDevSyncMsgs.ctxRecorderLine, { name: message.resolvedByName || message.senderName }),
    t(baDevSyncMsgs.ctxApplyTask),
  ]
    .filter(Boolean)
    .join("\n");
}

export function formatAnyMessageForAi(thread: BaDevThread, message: BaDevMessage): string {
  if (message.kind === "decision" || (message.kind === "question" && message.resolutionStatus === "resolved")) {
    return formatDecisionContextForBot(thread, message);
  }
  const header = thread.jiraKey ? `[${thread.jiraKey}] ${thread.title}` : thread.title;
  const senderLabel = `${message.senderName} (${message.senderRole.toUpperCase()})`;
  if (message.kind === "question") {
    return [
      t(baDevSyncMsgs.fwdQHeader, { header, sender: senderLabel }),
      message.body,
      message.optionA ? `- Option A: ${message.optionA}` : "",
      message.optionB ? `- Option B: ${message.optionB}` : "",
      t(baDevSyncMsgs.fwdQAsk),
    ]
      .filter(Boolean)
      .join("\n");
  }
  return [
    t(baDevSyncMsgs.fwdMsgHeader, { header, sender: senderLabel }),
    message.body,
  ].join("\n");
}

function getLocalRoleKey(uid: string): string {
  return `agentos.badev.role.${uid}`;
}

export function loadSavedRole(uid: string): TeamRole {
  try {
    return sanitizeRole(window.localStorage.getItem(getLocalRoleKey(uid)));
  } catch {
    return "dev";
  }
}

export function saveSavedRole(uid: string, role: TeamRole): void {
  try {
    window.localStorage.setItem(getLocalRoleKey(uid), role);
  } catch {
    /* ignore storage quota */
  }
}

export async function syncUserProfiles(user: User, preferredRole?: TeamRole): Promise<UserPublicProfile> {
  const publicPath = `users/${user.uid}`;
  const privatePath = `users/${user.uid}/private/info`;
  const publicRef = doc(db, "users", user.uid);
  const privateRef = doc(db, "users", user.uid, "private", "info");
  const displayName = buildDisplayName(user);
  const photoURL = sanitizeHttpsOrEmpty(user.photoURL);
  const role = sanitizeRole(preferredRole ?? loadSavedRole(user.uid));

  let resolvedProfile: UserPublicProfile = {
    uid: user.uid,
    displayName,
    role,
    photoURL,
  };

  try {
    const snap = await getDoc(publicRef);
    if (!snap.exists()) {
      await setDoc(publicRef, {
        uid: user.uid,
        displayName,
        role,
        photoURL,
        createdAt: serverTimestamp(),
        updatedAt: serverTimestamp(),
      });
    } else {
      const existing = snap.data() as Partial<UserPublicProfile>;
      const nextRole = preferredRole ? sanitizeRole(preferredRole) : sanitizeRole(existing.role);
      const nextName = sanitizeText(existing.displayName || displayName, 80) || displayName;
      resolvedProfile = {
        uid: user.uid,
        displayName: nextName,
        role: nextRole,
        photoURL: photoURL || sanitizeHttpsOrEmpty(existing.photoURL),
      };
      if (preferredRole || existing.photoURL !== resolvedProfile.photoURL) {
        await updateDoc(publicRef, {
          displayName: resolvedProfile.displayName,
          role: resolvedProfile.role,
          photoURL: resolvedProfile.photoURL,
          updatedAt: serverTimestamp(),
        });
      }
    }
    saveSavedRole(user.uid, resolvedProfile.role);
  } catch (err) {
    handleFirestoreError(err, OperationType.WRITE, publicPath);
  }

  if (user.email) {
    try {
      const privSnap = await getDoc(privateRef);
      if (!privSnap.exists()) {
        await setDoc(privateRef, {
          uid: user.uid,
          email: user.email,
          createdAt: serverTimestamp(),
          updatedAt: serverTimestamp(),
        });
      } else if (privSnap.data()?.email !== user.email) {
        await updateDoc(privateRef, {
          email: user.email,
          updatedAt: serverTimestamp(),
        });
      }
    } catch (err) {
      handleFirestoreError(err, OperationType.WRITE, privatePath);
    }
  }

  return resolvedProfile;
}

export async function updateUserRole(user: User, profile: UserPublicProfile, role: TeamRole): Promise<UserPublicProfile> {
  const path = `users/${user.uid}`;
  try {
    await updateDoc(doc(db, "users", user.uid), {
      displayName: sanitizeText(profile.displayName || buildDisplayName(user), 80),
      role: sanitizeRole(role),
      photoURL: sanitizeHttpsOrEmpty(profile.photoURL || user.photoURL),
      updatedAt: serverTimestamp(),
    });
    saveSavedRole(user.uid, role);
    return { ...profile, role };
  } catch (err) {
    handleFirestoreError(err, OperationType.UPDATE, path);
  }
}

export async function fetchUserPublicProfile(uid: string): Promise<UserPublicProfile | null> {
  const cleanUid = uid.trim();
  if (!cleanUid || cleanUid.length > 128) return null;
  const path = `users/${cleanUid}`;
  try {
    const snap = await getDoc(doc(db, "users", cleanUid));
    if (!snap.exists()) return null;
    const d = snap.data() as UserPublicProfile;
    return {
      uid: d.uid,
      displayName: sanitizeText(d.displayName, 80),
      role: sanitizeRole(d.role),
      photoURL: sanitizeHttpsOrEmpty(d.photoURL),
    };
  } catch (err) {
    handleFirestoreError(err, OperationType.GET, path);
  }
}

export async function createBaDevThread(opts: {
  user: User;
  title: string;
  jiraKey?: string;
}): Promise<string> {
  const cleanTitle = sanitizeText(opts.title, 120);
  if (!cleanTitle) throw new Error(t(baDevSyncMsgs.errNeedTitle));
  if (opts.jiraKey && !isValidJiraKeyInput(opts.jiraKey)) {
    throw new Error(t(baDevSyncMsgs.errInvalidJira));
  }
  const cleanJira = sanitizeJiraKey(opts.jiraKey ?? "");
  const threadId = buildRandomDocId("thr");
  const path = `threads/${threadId}`;
  try {
    await setDoc(doc(db, "threads", threadId), {
      id: threadId,
      title: cleanTitle,
      jiraKey: cleanJira,
      ownerId: opts.user.uid,
      memberUids: [opts.user.uid],
      status: "open" as ThreadStatus,
      openBlockerCount: 0,
      decisionCount: 0,
      lastMessagePreview: sanitizeText(t(baDevSyncMsgs.newThreadPreview, { title: cleanTitle }), 160),
      createdAt: serverTimestamp(),
      updatedAt: serverTimestamp(),
    });
    return threadId;
  } catch (err) {
    handleFirestoreError(err, OperationType.CREATE, path);
  }
}

export async function addThreadMember(thread: BaDevThread, memberUid: string): Promise<void> {
  const cleanUid = memberUid.trim();
  if (!cleanUid || cleanUid.length > 128) {
    throw new Error(t(baDevSyncMsgs.errInvalidUid));
  }
  if (thread.memberUids.includes(cleanUid)) {
    throw new Error(t(baDevSyncMsgs.errMemberExists));
  }
  if (thread.memberUids.length >= MAX_THREAD_MEMBERS) {
    throw new Error(t(baDevSyncMsgs.errMaxMembers, { max: MAX_THREAD_MEMBERS }));
  }
  const path = `threads/${thread.id}`;
  try {
    await updateDoc(doc(db, "threads", thread.id), {
      memberUids: [...thread.memberUids, cleanUid],
      updatedAt: serverTimestamp(),
    });
  } catch (err) {
    handleFirestoreError(err, OperationType.UPDATE, path);
  }
}

export async function removeThreadMember(thread: BaDevThread, memberUid: string): Promise<void> {
  if (memberUid === thread.ownerId) {
    throw new Error(t(baDevSyncMsgs.errRemoveOwner));
  }
  const nextMembers = thread.memberUids.filter((id) => id !== memberUid);
  const path = `threads/${thread.id}`;
  try {
    await updateDoc(doc(db, "threads", thread.id), {
      memberUids: nextMembers,
      updatedAt: serverTimestamp(),
    });
  } catch (err) {
    handleFirestoreError(err, OperationType.UPDATE, path);
  }
}

export async function updateThreadStatus(
  thread: BaDevThread,
  status: ThreadStatus,
  actorName: string,
): Promise<void> {
  if (status === "resolved" && thread.openBlockerCount > 0) {
    throw new Error(t(baDevSyncMsgs.errOpenBlockers));
  }
  const label =
    status === "resolved"
      ? t(baDevSyncMsgs.stResolvedPreview, { actor: actorName })
      : status === "waiting_info"
        ? t(baDevSyncMsgs.stWaitingPreview, { actor: actorName })
        : t(baDevSyncMsgs.stReopenPreview, { actor: actorName });
  const path = `threads/${thread.id}`;
  try {
    await updateDoc(doc(db, "threads", thread.id), {
      status,
      lastMessagePreview: sanitizeText(label, 160),
      updatedAt: serverTimestamp(),
    });
  } catch (err) {
    handleFirestoreError(err, OperationType.UPDATE, path);
  }
}

export async function sendBaDevChatMessage(opts: {
  thread: BaDevThread;
  user: User;
  profile: UserPublicProfile;
  body: string;
}): Promise<string> {
  const cleanBody = sanitizeMultilineText(opts.body, 2000);
  if (!cleanBody) throw new Error(t(baDevSyncMsgs.errEmptyMsg));
  const msgId = buildRandomDocId("msg");
  const path = `threads/${opts.thread.id}/messages/${msgId}`;
  try {
    const batch = writeBatch(db);
    batch.set(doc(db, "threads", opts.thread.id, "messages", msgId), {
      id: msgId,
      threadId: opts.thread.id,
      senderUid: opts.user.uid,
      senderName: sanitizeText(opts.profile.displayName, 80) || t(baDevSyncMsgs.memberFallback),
      senderRole: sanitizeRole(opts.profile.role),
      kind: "chat" as MessageKind,
      body: cleanBody,
      severity: "none" as QuestionSeverity,
      optionA: "",
      optionB: "",
      resolutionStatus: "na" as ResolutionStatus,
      selectedOption: "" as ResolutionOption,
      decisionNote: "",
      resolvedByUid: "",
      resolvedByName: "",
      createdAt: serverTimestamp(),
      updatedAt: serverTimestamp(),
    });
    batch.update(doc(db, "threads", opts.thread.id), {
      lastMessagePreview: sanitizeText(`${opts.profile.displayName}: ${cleanBody}`, 160),
      updatedAt: serverTimestamp(),
    });
    await batch.commit();
    return msgId;
  } catch (err) {
    handleFirestoreError(err, OperationType.WRITE, path);
  }
}

export async function sendBaDevQuestion(opts: {
  thread: BaDevThread;
  user: User;
  profile: UserPublicProfile;
  body: string;
  severity: "blocker" | "non_blocker";
  optionA?: string;
  optionB?: string;
}): Promise<string> {
  const cleanBody = sanitizeMultilineText(opts.body, 2000);
  if (!cleanBody) throw new Error(t(baDevSyncMsgs.errEmptyQ));
  const optA = sanitizeText(opts.optionA ?? "", 200);
  const optB = sanitizeText(opts.optionB ?? "", 200);
  const msgId = buildRandomDocId("qst");
  const path = `threads/${opts.thread.id}/messages/${msgId}`;
  const isBlocker = opts.severity === "blocker";
  const nextBlockerCount = isBlocker ? Math.min(500, opts.thread.openBlockerCount + 1) : opts.thread.openBlockerCount;
  const nextStatus: ThreadStatus = isBlocker ? "waiting_info" : opts.thread.status;
  try {
    const batch = writeBatch(db);
    batch.set(doc(db, "threads", opts.thread.id, "messages", msgId), {
      id: msgId,
      threadId: opts.thread.id,
      senderUid: opts.user.uid,
      senderName: sanitizeText(opts.profile.displayName, 80) || t(baDevSyncMsgs.memberFallback),
      senderRole: sanitizeRole(opts.profile.role),
      kind: "question" as MessageKind,
      body: cleanBody,
      severity: opts.severity,
      optionA: optA,
      optionB: optB,
      resolutionStatus: "open" as ResolutionStatus,
      selectedOption: "" as ResolutionOption,
      decisionNote: "",
      resolvedByUid: "",
      resolvedByName: "",
      createdAt: serverTimestamp(),
      updatedAt: serverTimestamp(),
    });
    batch.update(doc(db, "threads", opts.thread.id), {
      status: nextStatus,
      openBlockerCount: nextBlockerCount,
      lastMessagePreview: sanitizeText(`[Q&A ${isBlocker ? "Blocker" : "Note"}] ${cleanBody}`, 160),
      updatedAt: serverTimestamp(),
    });
    await batch.commit();
    return msgId;
  } catch (err) {
    handleFirestoreError(err, OperationType.WRITE, path);
  }
}

export async function resolveBaDevQuestion(opts: {
  thread: BaDevThread;
  message: BaDevMessage;
  user: User;
  profile: UserPublicProfile;
  selectedOption: ResolutionOption;
  decisionNote: string;
}): Promise<void> {
  const cleanNote = sanitizeMultilineText(opts.decisionNote, 600);
  if (!cleanNote) throw new Error(t(baDevSyncMsgs.errEmptyDecisionNote));
  const path = `threads/${opts.thread.id}/messages/${opts.message.id}`;
  const wasBlocker = opts.message.severity === "blocker";
  const nextBlockerCount = wasBlocker
    ? Math.max(0, opts.thread.openBlockerCount - 1)
    : opts.thread.openBlockerCount;
  const nextDecisionCount = Math.min(500, opts.thread.decisionCount + 1);
  const nextStatus: ThreadStatus = nextBlockerCount === 0 ? "open" : "waiting_info";
  try {
    const batch = writeBatch(db);
    batch.update(doc(db, "threads", opts.thread.id, "messages", opts.message.id), {
      resolutionStatus: "resolved" as ResolutionStatus,
      selectedOption: opts.selectedOption,
      decisionNote: cleanNote,
      resolvedByUid: opts.user.uid,
      resolvedByName: sanitizeText(opts.profile.displayName, 80) || t(baDevSyncMsgs.memberFallback),
      updatedAt: serverTimestamp(),
    });
    batch.update(doc(db, "threads", opts.thread.id), {
      status: nextStatus,
      openBlockerCount: nextBlockerCount,
      decisionCount: nextDecisionCount,
      lastMessagePreview: sanitizeText(t(baDevSyncMsgs.resolvedPrefix, { note: cleanNote }), 160),
      updatedAt: serverTimestamp(),
    });
    await batch.commit();
  } catch (err) {
    handleFirestoreError(err, OperationType.UPDATE, path);
  }
}

export async function sendBaDevDecision(opts: {
  thread: BaDevThread;
  user: User;
  profile: UserPublicProfile;
  body: string;
  decisionNote: string;
}): Promise<string> {
  const cleanBody = sanitizeMultilineText(opts.body, 2000);
  const cleanNote = sanitizeMultilineText(opts.decisionNote || opts.body, 600);
  if (!cleanBody || !cleanNote) throw new Error(t(baDevSyncMsgs.errEmptyDecision));
  const msgId = buildRandomDocId("dec");
  const path = `threads/${opts.thread.id}/messages/${msgId}`;
  const nextDecisionCount = Math.min(500, opts.thread.decisionCount + 1);
  try {
    const batch = writeBatch(db);
    batch.set(doc(db, "threads", opts.thread.id, "messages", msgId), {
      id: msgId,
      threadId: opts.thread.id,
      senderUid: opts.user.uid,
      senderName: sanitizeText(opts.profile.displayName, 80) || t(baDevSyncMsgs.memberFallback),
      senderRole: sanitizeRole(opts.profile.role),
      kind: "decision" as MessageKind,
      body: cleanBody,
      severity: "none" as QuestionSeverity,
      optionA: "",
      optionB: "",
      resolutionStatus: "resolved" as ResolutionStatus,
      selectedOption: "" as ResolutionOption,
      decisionNote: cleanNote,
      resolvedByUid: opts.user.uid,
      resolvedByName: sanitizeText(opts.profile.displayName, 80) || t(baDevSyncMsgs.memberFallback),
      createdAt: serverTimestamp(),
      updatedAt: serverTimestamp(),
    });
    batch.update(doc(db, "threads", opts.thread.id), {
      decisionCount: nextDecisionCount,
      lastMessagePreview: sanitizeText(`[Decision] ${cleanBody}`, 160),
      updatedAt: serverTimestamp(),
    });
    await batch.commit();
    return msgId;
  } catch (err) {
    handleFirestoreError(err, OperationType.WRITE, path);
  }
}

export function subscribeUserThreads(
  uid: string,
  onNext: (threads: BaDevThread[]) => void,
  onError: (err: unknown) => void,
): Unsubscribe {
  const path = "threads";
  // Avoid requiring a composite index on fresh Firestore databases; sort client-side.
  const q = query(
    collection(db, "threads"),
    where("memberUids", "array-contains", uid),
    limit(THREAD_LIST_LIMIT),
  );
  return onSnapshot(
    q,
    (snap) => {
      const list = snap.docs.map((d) => d.data() as BaDevThread);
      onNext(sortThreadsByUpdatedDesc(list));
    },
    (error) => {
      onError(error);
      try {
        handleFirestoreError(error, OperationType.LIST, path);
      } catch {
        // Error already forwarded to UI state via onError and logged as JSON.
      }
    },
  );
}

export function subscribeThreadMessages(
  threadId: string,
  onNext: (messages: BaDevMessage[]) => void,
  onError: (err: unknown) => void,
): Unsubscribe {
  const path = `threads/${threadId}/messages`;
  const q = query(
    collection(db, "threads", threadId, "messages"),
    orderBy("createdAt", "asc"),
    limit(MESSAGE_LIST_LIMIT),
  );
  return onSnapshot(
    q,
    (snap) => {
      onNext(snap.docs.map((d) => d.data() as BaDevMessage));
    },
    (error) => {
      onError(error);
      try {
        handleFirestoreError(error, OperationType.LIST, path);
      } catch {
        // Error already forwarded to UI state via onError and logged as JSON.
      }
    },
  );
}
