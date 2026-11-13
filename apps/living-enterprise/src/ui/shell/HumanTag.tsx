/** The warm tag that marks a human colleague beside digital workers, everywhere they appear. */
import { defineMessages, t } from "@/i18n";

const MSG = defineMessages({
  tag: { vi: "Nhân viên", en: "Employee" },
});

export function HumanTag() {
  return <span data-testid="human-tag" className="inline-flex whitespace-nowrap rounded-full bg-human/15 px-1.5 text-[10px] font-medium leading-4 text-human">{t(MSG.tag)}</span>;
}
