# Security Specification — BA ↔ DEV Live Desk (Firestore)

## 1. Access Control Invariants
1. **Default Deny:** Unmatched paths deny all reads and writes (`allow read, write: if false;`).
2. **Verified Authentication Required for Writes:** Every write requires `request.auth != null && request.auth.token.email_verified == true`.
3. **No Blanket Public Reads:** No collection allows `allow read: if true;` or `allow list: if isSignedIn();`.
4. **PII Isolation:** Verified `email` is stored exclusively at `/users/{userId}/private/info`, readable/writable only by `owner` (`request.auth.uid == userId`) or `admin` (`wakii759512@gmail.com` with verified email). Public `/users/{userId}` holds only `uid`, `displayName`, `role`, `photoURL`, timestamps, and allows `get` only (no `list`).
5. **Thread Membership Isolation:** `/threads/{threadId}` and `/threads/{threadId}/messages/{messageId}` are readable/writable exclusively by UIDs present in `threads/{threadId}.memberUids` (max 20) or `admin`. Only `ownerId` can add or remove `memberUids` (and `ownerId` can never be removed).
6. **Immutable Audit Trail (Decision Log):** Messages cannot be deleted (`allow delete: if false;`). Chat and Decision messages cannot be updated. Only an `open` `question` card may transition **once** to `resolved` by a verified thread member, locking `resolutionStatus`, `selectedOption`, `decisionNote`, `resolvedByUid`, `resolvedByName`, and `updatedAt`. All other fields are immutable.
7. **Server Timestamps & Bounded Deltas:** All `createdAt` / `updatedAt` must equal `request.time`. On non-owner thread updates, `openBlockerCount` may change by at most ±1 and `decisionCount` by 0 or +1.
8. **Strict Schema Enforcement:** Every create and update invokes standalone `isValid*()` helpers validating `hasAll`, `hasOnly`, exact types, enum values, regex patterns, and length limits matching `firebase-blueprint.json`.
9. **Owner-Only Desk OS Sync (`/users/{userId}/deskState/workspace`):** Only the verified owner (`request.auth.uid == userId && email_verified == true`) or admin may read (`get`), create, update, or delete the singleton `workspace` doc. `allow list: if false;`, `uid` and `createdAt` are immutable, `homeConfig.widgets <= 24`, `customWidgets <= 24`, `panels <= 18`, `taskChatPresets <= 12`, `quickPrompts <= 30`, `todos <= 50`, `notes <= 10000`, `pinnedBotIds <= 20`, `pinnedRepos <= 20`, `botDomainOverrides <= 50`, `deskScope` in `['personal', 'all']`, and strictly bounded `userPrefs`.
10. **Owner-Only Immutable Cloud Backups (`/users/{userId}/deskBackups/{backupId}`):** Only the verified owner or admin may `get`/`list` (bounded client queries); only the verified owner may `create` (with `isValidId(backupId)`, `uid == userId`, `reason` in `['auto', 'preset', 'manual']`, `createdAt == updatedAt == request.time`, and full `hasValidDeskConfigFields` validation) or `delete` (for retention pruning). Updates are denied (`allow update: if false;`).

## 2. Dirty Dozen Attack Payloads (Rule Audit Targets)
1. Unauthenticated read/list of `/threads` or `/users`.
2. Signed-in user listing `/users` to harvest profiles or reading `/users/{otherUid}/private/info`.
3. Non-member reading or writing `/threads/{threadId}` or `/threads/{threadId}/messages/{msgId}`.
4. Thread member attempting to inject themselves as `ownerId` or add/remove `memberUids`.
5. Thread owner attempting to remove themselves from `memberUids`.
6. Member creating a thread with `openBlockerCount > 0`, `decisionCount > 0`, or extra spoofed UIDs in `memberUids`.
7. Spoofing `senderUid` or `resolvedByUid` on message creation/resolution.
8. Injecting `javascript:` URI into `UserPublic.photoURL`.
9. Injecting invalid Jira key format or >120-char title or >2000-char message body.
10. Re-opening or modifying an already `resolved` Q&A card or editing a `chat`/`decision` message body.
11. Attempting to delete messages from the Decision Log.
12. Passing client-forged `createdAt`/`updatedAt` timestamps instead of `request.time` or inflating `openBlockerCount` by +100.
13. Writing `/users/{otherUid}/deskState/workspace`, using an arbitrary `stateId != 'workspace'`, listing `deskState`, or exceeding bounded `homeConfig.widgets` / `customWidgets` / `panels` limits.
14. Reading/listing/deleting another user's `/users/{otherUid}/deskBackups`, mutating an existing immutable backup (`update`), injecting an invalid `backupId`, or creating a backup with forged timestamps or invalid `reason`.
15. Reading, listing, updating, or deleting another user's `/users/{otherUid}/workspaceTickets`, `workspaceTasks`, `workspaceGates`, or `botChats`, mutating an immutable `kind == 'decision'` record in `workspaceGates`, or exceeding length/enum bounds.
