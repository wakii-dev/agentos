/**
 * "Tạo công việc mới" — nhánh chưa-có-phiên của "Dạy việc" (tách khỏi
 * `TeachPanel` để mỗi file trong ngân sách kích thước): nhập tên + mô tả + tệp
 * mẫu (mô tả/đầu vào/đầu ra), rồi `teach_start` + đính mẫu theo slot. Gọi
 * `onStarted(session_id)` để `TeachPanel` chuyển sang phiên vừa tạo.
 *
 * State của form sống ở ĐÂY (chỉ dùng cho lúc tạo); phiên sau khi tạo do
 * `TeachPanel` + `useTeachLive` sở hữu — không state song song.
 */
import { useEffect, useState } from "react";

import {
  type OfferedFile,
  type TeachSampleSlot,
  onFilesDropped,
  teachAttachSample,
  teachPickFiles,
  teachStart,
} from "../ipc";
import { teachStartBlocker } from "../teach";
import { type TeachFileKind, TeachStartCard } from "./TeachForms";
import { TeachSessionList } from "./TeachSessionList";

/** The host picker filter a file block uses (input/output are both spreadsheets). */
const PICK_KIND: Record<TeachFileKind, "document" | "table"> = {
  document: "document",
  input: "table",
  output: "table",
};

export function TeachStartSection({
  onStarted,
  onError,
  onNote,
}: {
  onStarted: (sessionId: string) => void;
  onError: (message: string) => void;
  onNote: (message: string) => void;
}) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [documentFiles, setDocumentFiles] = useState<OfferedFile[]>([]);
  const [inputFiles, setInputFiles] = useState<OfferedFile[]>([]);
  const [outputFiles, setOutputFiles] = useState<OfferedFile[]>([]);
  const [busy, setBusy] = useState(false);

  const setFilesOf = (kind: TeachFileKind) =>
    kind === "document" ? setDocumentFiles : kind === "input" ? setInputFiles : setOutputFiles;

  const blocker = teachStartBlocker({
    hasDescription: description.trim() !== "" || documentFiles.length > 0,
    hasInputSample: inputFiles.length > 0,
    hasOutputSample: outputFiles.length > 0,
  });

  // Files the person dropped on the window land in the "input sample" block (the
  // common case for a drop); they can be removed and re-picked into another block.
  useEffect(() => {
    const pending = onFilesDropped((dropped) => setInputFiles((current) => [...current, ...dropped]));
    return () => {
      void pending.then((off) => off());
    };
  }, []);

  const pick = (kind: TeachFileKind) => {
    onError("");
    void teachPickFiles(PICK_KIND[kind])
      .then((picked) => setFilesOf(kind)((current) => [...current, ...picked]))
      .catch((e: unknown) => onError(String(e)));
  };

  const removeFile = (kind: TeachFileKind, token: string) => {
    setFilesOf(kind)((current) => current.filter((file) => file.token !== token));
  };

  const start = () => {
    if (blocker) return;
    setBusy(true);
    onError("");
    // The description document (if any) travels with the requirement; input/output
    // samples are attached by slot so they show in the draft and can be removed.
    const docTokens = documentFiles.map((file) => file.token);
    const samples: { slot: TeachSampleSlot; token: string }[] = [
      ...inputFiles.map((file) => ({ slot: "input" as const, token: file.token })),
      ...outputFiles.map((file) => ({ slot: "output" as const, token: file.token })),
    ];
    void teachStart(name, description, docTokens)
      .then(async (created) => {
        for (const sample of samples) {
          await teachAttachSample(created.session_id, sample.slot, sample.token);
        }
        if (samples.length > 0) onNote(`Đã gửi ${samples.length} tệp dữ liệu mẫu.`);
        onStarted(created.session_id);
      })
      .catch((e: unknown) => onError(String(e)))
      .finally(() => setBusy(false));
  };

  return (
    <>
      <TeachStartCard
        name={name}
        description={description}
        documentFiles={documentFiles}
        inputFiles={inputFiles}
        outputFiles={outputFiles}
        busy={busy}
        blocker={blocker}
        onName={setName}
        onDescription={setDescription}
        onPick={pick}
        onRemoveFile={removeFile}
        onStart={start}
      />
      <TeachSessionList onOpen={onStarted} />
    </>
  );
}
