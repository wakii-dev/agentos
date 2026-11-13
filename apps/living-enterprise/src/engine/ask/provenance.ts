/**
 * The "Nguồn" line of an answer that used the assumption table (R-32): "Bảng giả định bản n, ngày", in both
 * languages, from the one shared copy (ui/common/provenanceLabels.ts) so it reads exactly like every other tag.
 */
import type { AssumptionSet } from "@/domain/types";
import type { Message } from "@/i18n";
import { PROVENANCE_COPY } from "@/ui/common/provenanceLabels";
import { fill } from "./format";

export function assumedSourceMessage(set: Pick<AssumptionSet, "version" | "savedAt">): Message {
  return fill(PROVENANCE_COPY.assumedSource, { version: String(set.version), date: set.savedAt });
}

export function assumedTagMessage(set: Pick<AssumptionSet, "version" | "savedAt">): Message {
  return fill(PROVENANCE_COPY.assumed, { version: String(set.version), date: set.savedAt });
}
