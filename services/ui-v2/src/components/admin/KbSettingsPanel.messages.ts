/**
 * Bộ chữ của panel "Kho văn bản" (`KbSettingsPanel`) — tách file để panel giữ trong
 * ngân sách kích thước (spec ui-i18n-en T-7). Bảng giữ DESCRIPTOR; dịch lúc render.
 */
import { defineMessages, type MessageDescriptor } from "@/lib/i18n";

export const KB_SETTINGS_MSG = defineMessages({
  groupIngest: { id: "admin.kb-settings.group-ingest", defaultMessage: "Nạp tài liệu và FAQ", description: "Tiêu đề nhóm tham số nạp tài liệu + FAQ" },
  groupOcr: { id: "admin.kb-settings.group-ocr", defaultMessage: "Đọc PDF scan (OCR)", description: "Tiêu đề nhóm tham số OCR" },
  groupRerank: { id: "admin.kb-settings.group-rerank", defaultMessage: "Xếp hạng lại kết quả tìm kiếm", description: "Tiêu đề nhóm tham số xếp hạng lại" },
  groupAnswer: { id: "admin.kb-settings.group-answer", defaultMessage: "Câu trả lời", description: "Tiêu đề nhóm tham số câu trả lời" },
  groupRetrieval: { id: "admin.kb-settings.group-retrieval", defaultMessage: "Tìm kiếm", description: "Tiêu đề nhóm tham số tìm kiếm" },
  saved: { id: "admin.kb-settings.saved", defaultMessage: "Đã lưu “{label}”.", description: "Thông báo lưu xong; {label} = tên tham số" },
  saveError: { id: "admin.kb-settings.save-error", defaultMessage: "Không lưu được cấu hình kho văn bản.", description: "Lỗi lưu cấu hình kho văn bản" },
  title: { id: "admin.kb-settings.title", defaultMessage: "Kho văn bản", description: "Tiêu đề panel cấu hình kho văn bản" },
  intro: { id: "admin.kb-settings.intro", defaultMessage: "Tham số vận hành của kho văn bản cho toàn nền tảng. Thay đổi có hiệu lực ở lần nạp hoặc lượt hỏi kế tiếp, không cần triển khai lại, và được ghi kiểm toán. Khoá bí mật không hiển thị ở đây.", description: "Mô tả panel kho văn bản" },
  loading: { id: "admin.kb-settings.loading", defaultMessage: "Đang tải cấu hình kho văn bản…", description: "Spinner tải cấu hình" },
  loadError: { id: "admin.kb-settings.load-error", defaultMessage: "Không tải được cấu hình kho văn bản.", description: "Lỗi tải cấu hình" },
  tableCaption: { id: "admin.kb-settings.table-caption", defaultMessage: "Kho văn bản — {group}", description: "Caption bảng của một nhóm; {group} = tên nhóm" },
  colParam: { id: "admin.kb-settings.col-param", defaultMessage: "Tham số", description: "Cột tên tham số" },
  colValue: { id: "admin.kb-settings.col-value", defaultMessage: "Giá trị", description: "Cột giá trị" },
  colSource: { id: "admin.kb-settings.col-source", defaultMessage: "Nguồn", description: "Cột nguồn giá trị" },
});

const C = defineMessages({
  ingestMaxConcurrencyLabel: { id: "admin.kb-settings.ingest-max-concurrency-label", defaultMessage: "Số tài liệu nạp cùng lúc", description: "Nhãn tham số kb.ingest.max_concurrency" },
  ingestMaxConcurrencyHint: { id: "admin.kb-settings.ingest-max-concurrency-hint", defaultMessage: "Mỗi worker. Tăng quá cao dễ hết bộ nhớ.", description: "Gợi ý kb.ingest.max_concurrency (worker = tiến trình nạp, không phải nhân viên số)" },
  faqMaxPerSectionLabel: { id: "admin.kb-settings.faq-max-per-section-label", defaultMessage: "Số FAQ tối đa mỗi mục", description: "Nhãn kb.faq.max_per_section" },
  faqMaxPerSectionHint: { id: "admin.kb-settings.faq-max-per-section-hint", defaultMessage: "Số câu hỏi FAQ đề xuất từ một mục của tài liệu.", description: "Gợi ý kb.faq.max_per_section" },
  faqNearDupLabel: { id: "admin.kb-settings.faq-near-dup-label", defaultMessage: "Ngưỡng FAQ gần trùng", description: "Nhãn kb.faq.near_dup_tau" },
  faqNearDupHint: { id: "admin.kb-settings.faq-near-dup-hint", defaultMessage: "Độ giống từ mức này trở lên thì FAQ mới bị đánh dấu cần xem trùng.", description: "Gợi ý kb.faq.near_dup_tau" },
  faqPromptVariantLabel: { id: "admin.kb-settings.faq-prompt-variant-label", defaultMessage: "Mẫu câu lệnh sinh FAQ", description: "Nhãn kb.faq.prompt_variant" },
  faqPromptVariantHint: { id: "admin.kb-settings.faq-prompt-variant-hint", defaultMessage: "A = hiện tại, B = bản thời Sonnet. Chọn theo kết quả đo golden FAQ.", description: "Gợi ý kb.faq.prompt_variant" },
  faqReasoningLabel: { id: "admin.kb-settings.faq-reasoning-label", defaultMessage: "Mức suy luận khi sinh FAQ", description: "Nhãn kb.faq.reasoning_effort" },
  faqReasoningHint: { id: "admin.kb-settings.faq-reasoning-hint", defaultMessage: "none = tắt. Chỉ áp cho bước sinh FAQ, không đổi cấu hình model chung.", description: "Gợi ý kb.faq.reasoning_effort (giữ nguyên giá trị none)" },
  faqMaxTokensLabel: { id: "admin.kb-settings.faq-max-tokens-label", defaultMessage: "Giới hạn token đầu ra khi sinh FAQ", description: "Nhãn kb.faq.max_tokens" },
  faqMaxTokensHint: { id: "admin.kb-settings.faq-max-tokens-hint", defaultMessage: "Khi bật suy luận, token suy luận dùng chung giới hạn này.", description: "Gợi ý kb.faq.max_tokens" },
  faqContextLabel: { id: "admin.kb-settings.faq-context-label", defaultMessage: "Gửi ngữ cảnh mục khi sinh FAQ", description: "Nhãn kb.faq.context" },
  faqContextHint: { id: "admin.kb-settings.faq-context-hint", defaultMessage: "Tên văn bản, chuỗi tiêu đề và câu dẫn. Tắt chỉ để đo so sánh.", description: "Gợi ý kb.faq.context" },
  faqAnswerMinWordsLabel: { id: "admin.kb-settings.faq-answer-min-words-label", defaultMessage: "Số từ tối thiểu của đáp án FAQ", description: "Nhãn kb.faq.answer_min_words" },
  faqAnswerMinWordsHint: { id: "admin.kb-settings.faq-answer-min-words-hint", defaultMessage: "Đáp án ngắn hơn bị coi là chỉ có tiêu đề và không được xuất bản.", description: "Gợi ý kb.faq.answer_min_words" },
  faqGenerationModeLabel: { id: "admin.kb-settings.faq-generation-mode-label", defaultMessage: "Cách sinh FAQ", description: "Nhãn kb.faq.generation_mode" },
  faqGenerationModeHint: { id: "admin.kb-settings.faq-generation-mode-hint", defaultMessage: "single = một lượt mỗi mục (mặc định). aspect = hai lượt: liệt kê khía cạnh rồi sinh FAQ cho từng khía cạnh.", description: "Gợi ý kb.faq.generation_mode (giữ nguyên giá trị single/aspect)" },
  faqAspectKLabel: { id: "admin.kb-settings.faq-aspect-k-label", defaultMessage: "Số khía cạnh tối đa mỗi mục", description: "Nhãn kb.faq.aspect_k" },
  faqAspectKHint: { id: "admin.kb-settings.faq-aspect-k-hint", defaultMessage: "Chỉ dùng ở cách sinh aspect. Khía cạnh không có đoạn trích nguyên văn trong mục bị bỏ.", description: "Gợi ý kb.faq.aspect_k" },
  faqPerAspectLabel: { id: "admin.kb-settings.faq-per-aspect-label", defaultMessage: "Số FAQ mỗi khía cạnh", description: "Nhãn kb.faq.faqs_per_aspect" },
  faqPerAspectHint: { id: "admin.kb-settings.faq-per-aspect-hint", defaultMessage: "Chỉ dùng ở cách sinh aspect.", description: "Gợi ý kb.faq.faqs_per_aspect" },
  faqMaxPerSectionAspectLabel: { id: "admin.kb-settings.faq-max-per-section-aspect-label", defaultMessage: "Số FAQ tối đa mỗi mục (cách aspect)", description: "Nhãn kb.faq.max_per_section_aspect" },
  faqMaxPerSectionAspectHint: { id: "admin.kb-settings.faq-max-per-section-aspect-hint", defaultMessage: "Mặc định = số khía cạnh × số FAQ mỗi khía cạnh. Cách single vẫn dùng ô Số FAQ tối đa mỗi mục.", description: "Gợi ý kb.faq.max_per_section_aspect" },
  faqTierTenantsLabel: { id: "admin.kb-settings.faq-tier-tenants-label", defaultMessage: "Tenant sinh FAQ bằng model riêng (Sonnet)", description: "Nhãn kb.faq.faq_tier_tenants (tenant = pháp nhân)" },
  faqTierTenantsHint: { id: "admin.kb-settings.faq-tier-tenants-hint", defaultMessage: "Mã tenant, cách nhau dấu phẩy. Để trống = mọi tenant dùng H100. Văn bản gửi ra ngoài sau khi che PII (ADR-0084).", description: "Gợi ý kb.faq.faq_tier_tenants" },
  ocrEnabledLabel: { id: "admin.kb-settings.ocr-enabled-label", defaultMessage: "Đọc PDF scan bằng OCR", description: "Nhãn kb.ocr.enabled" },
  ocrEnabledHint: { id: "admin.kb-settings.ocr-enabled-hint", defaultMessage: "Tắt thì PDF scan bị từ chối khi nạp.", description: "Gợi ý kb.ocr.enabled" },
  ocrDpiLabel: { id: "admin.kb-settings.ocr-dpi-label", defaultMessage: "Độ phân giải ảnh trang", description: "Nhãn kb.ocr.dpi" },
  ocrDpiHint: { id: "admin.kb-settings.ocr-dpi-hint", defaultMessage: "Áp dụng cho lần nạp kế tiếp.", description: "Gợi ý kb.ocr.dpi" },
  ocrMaxPagesLabel: { id: "admin.kb-settings.ocr-max-pages-label", defaultMessage: "Số trang OCR tối đa", description: "Nhãn kb.ocr.max_pages" },
  ocrMaxPagesHint: { id: "admin.kb-settings.ocr-max-pages-hint", defaultMessage: "Tài liệu dài hơn bị từ chối, không OCR một phần.", description: "Gợi ý kb.ocr.max_pages" },
  ocrJpegLabel: { id: "admin.kb-settings.ocr-jpeg-label", defaultMessage: "Chất lượng ảnh trang (JPEG)", description: "Nhãn kb.ocr.jpeg_quality" },
  ocrJpegHint: { id: "admin.kb-settings.ocr-jpeg-hint", defaultMessage: "Cao hơn thì ảnh nặng hơn.", description: "Gợi ý kb.ocr.jpeg_quality" },
  ocrImageTokensLabel: { id: "admin.kb-settings.ocr-image-tokens-label", defaultMessage: "Mức chi tiết khi đọc ảnh", description: "Nhãn kb.ocr.image_tokens" },
  ocrImageTokensHint: { id: "admin.kb-settings.ocr-image-tokens-hint", defaultMessage: "Số token model dùng cho một ảnh thường. Cao hơn thì đọc kỹ hơn nhưng chậm hơn. 280 = như trước.", description: "Gợi ý kb.ocr.image_tokens" },
  ocrImageTokensDenseLabel: { id: "admin.kb-settings.ocr-image-tokens-dense-label", defaultMessage: "Mức chi tiết cho ảnh lớn", description: "Nhãn kb.ocr.image_tokens_dense" },
  ocrImageTokensDenseHint: { id: "admin.kb-settings.ocr-image-tokens-dense-hint", defaultMessage: "Dùng cho ảnh từ ngưỡng megapixel bên dưới trở lên.", description: "Gợi ý kb.ocr.image_tokens_dense" },
  ocrDenseMinMpLabel: { id: "admin.kb-settings.ocr-dense-min-mp-label", defaultMessage: "Ngưỡng ảnh lớn", description: "Nhãn kb.ocr.dense_min_megapixels" },
  ocrDenseMinMpHint: { id: "admin.kb-settings.ocr-dense-min-mp-hint", defaultMessage: "Ảnh có số điểm ảnh (rộng × cao) từ mức này trở lên dùng mức chi tiết cho ảnh lớn.", description: "Gợi ý kb.ocr.dense_min_megapixels" },
  ocrImageTokensRetryLabel: { id: "admin.kb-settings.ocr-image-tokens-retry-label", defaultMessage: "Mức chi tiết khi đọc lại", description: "Nhãn kb.ocr.image_tokens_retry" },
  ocrImageTokensRetryHint: { id: "admin.kb-settings.ocr-image-tokens-retry-hint", defaultMessage: "Dùng khi đọc lại một ảnh chưa đọc chắc.", description: "Gợi ý kb.ocr.image_tokens_retry" },
  rerankBackendLabel: { id: "admin.kb-settings.rerank-backend-label", defaultMessage: "Bộ xếp hạng lại", description: "Nhãn kb.rerank.backend" },
  rerankBackendHint: { id: "admin.kb-settings.rerank-backend-hint", defaultMessage: "off = tắt. Bật cần endpoint đã cấu hình khi triển khai.", description: "Gợi ý kb.rerank.backend (giữ nguyên giá trị off)" },
  rerankModelLabel: { id: "admin.kb-settings.rerank-model-label", defaultMessage: "Model xếp hạng lại", description: "Nhãn kb.rerank.model" },
  rerankModelHint: { id: "admin.kb-settings.rerank-model-hint", defaultMessage: "Để trống = model mặc định của máy chủ.", description: "Gợi ý kb.rerank.model" },
  rerankTopKLabel: { id: "admin.kb-settings.rerank-top-k-label", defaultMessage: "Số kết quả đưa đi xếp hạng", description: "Nhãn kb.rerank.top_k" },
  rerankTopKHint: { id: "admin.kb-settings.rerank-top-k-hint", defaultMessage: "Giới hạn chi phí mỗi lượt hỏi.", description: "Gợi ý kb.rerank.top_k" },
  rerankTimeoutLabel: { id: "admin.kb-settings.rerank-timeout-label", defaultMessage: "Thời gian chờ xếp hạng", description: "Nhãn kb.rerank.timeout_s" },
  rerankTimeoutHint: { id: "admin.kb-settings.rerank-timeout-hint", defaultMessage: "Quá thời gian thì giữ thứ tự cũ, không treo lượt hỏi.", description: "Gợi ý kb.rerank.timeout_s" },
  rerankMaxDocCharsLabel: { id: "admin.kb-settings.rerank-max-doc-chars-label", defaultMessage: "Độ dài tối đa mỗi đoạn", description: "Nhãn kb.rerank.max_doc_chars" },
  rerankMaxDocCharsHint: { id: "admin.kb-settings.rerank-max-doc-chars-hint", defaultMessage: "Số ký tự mỗi đoạn gửi đi xếp hạng.", description: "Gợi ý kb.rerank.max_doc_chars" },
  rerankBaseUrlLabel: { id: "admin.kb-settings.rerank-base-url-label", defaultMessage: "Endpoint xếp hạng lại", description: "Nhãn kb.rerank.base_url" },
  deployConfigured: { id: "admin.kb-settings.deploy-configured-hint", defaultMessage: "Cấu hình khi triển khai.", description: "Gợi ý chung cho tham số chỉ đổi khi triển khai" },
  conditionAuditLabel: { id: "admin.kb-settings.condition-audit-label", defaultMessage: "Kiểm điều kiện bị bỏ sót", description: "Nhãn kb.answer.condition_audit" },
  conditionAuditHint: { id: "admin.kb-settings.condition-audit-hint", defaultMessage: "Đọc lại câu trả lời đã kiểm chứng để bổ sung điều kiện.", description: "Gợi ý kb.answer.condition_audit" },
  regressionMaxLabel: { id: "admin.kb-settings.regression-max-label", defaultMessage: "Số ca kiểm chạy lại tối đa mỗi đêm", description: "Nhãn kb.regression.max_cases_per_night (ca kiểm = test case, không phải Ca làm)" },
  regressionMaxHint: { id: "admin.kb-settings.regression-max-hint", defaultMessage: "Mỗi pháp nhân chạy lại tối đa 300 câu mỗi đêm (gọi model thật). 0 = tạm dừng chạy lại hằng đêm.", description: "Gợi ý kb.regression.max_cases_per_night" },
  evidenceGateLabel: { id: "admin.kb-settings.evidence-gate-label", defaultMessage: "Dùng model quyết định ở cổng bằng chứng", description: "Nhãn kb.answer.evidence_gate_decision" },
  evidenceGateHint: { id: "admin.kb-settings.evidence-gate-hint", defaultMessage: "Tắt (mặc định, như v2) = dùng ngưỡng điểm truy xuất. Bật chỉ có tác dụng khi tier decision đã bật.", description: "Gợi ý kb.answer.evidence_gate_decision" },
  embeddingLabel: { id: "admin.kb-settings.embedding-label", defaultMessage: "Bộ tạo vector (embedding)", description: "Nhãn kb.embedding.backend" },
});

/** Dùng chung cho mọi panel cấu hình theo dòng (`KbSettingRow`): ô chọn chuỗi + tiêu đề cột. */
export const SETTINGS_SHARED_MSG = defineMessages({
  tenantField: { id: "admin.settings-shared.tenant-field", defaultMessage: "Chuỗi (tenant)", description: "Nhãn ô chọn chuỗi (pháp nhân) của panel cấu hình theo chuỗi" },
});

/** Tiêu đề cột của bảng tham số (cột cuối trống cho nút Lưu). */
export const SETTING_COLUMNS: readonly MessageDescriptor[] = [
  KB_SETTINGS_MSG.colParam, KB_SETTINGS_MSG.colValue, KB_SETTINGS_MSG.colSource,
];

export interface KbSettingCopyMsg {
  label: MessageDescriptor;
  hint: MessageDescriptor;
}

/** Nhãn + gợi ý theo việc người quản trị làm; key là định danh ổn định từ server. */
export const KB_SETTING_COPY: Record<string, KbSettingCopyMsg> = {
  "kb.ingest.max_concurrency": { label: C.ingestMaxConcurrencyLabel, hint: C.ingestMaxConcurrencyHint },
  "kb.faq.max_per_section": { label: C.faqMaxPerSectionLabel, hint: C.faqMaxPerSectionHint },
  "kb.faq.near_dup_tau": { label: C.faqNearDupLabel, hint: C.faqNearDupHint },
  "kb.faq.prompt_variant": { label: C.faqPromptVariantLabel, hint: C.faqPromptVariantHint },
  "kb.faq.reasoning_effort": { label: C.faqReasoningLabel, hint: C.faqReasoningHint },
  "kb.faq.max_tokens": { label: C.faqMaxTokensLabel, hint: C.faqMaxTokensHint },
  "kb.faq.context": { label: C.faqContextLabel, hint: C.faqContextHint },
  "kb.faq.answer_min_words": { label: C.faqAnswerMinWordsLabel, hint: C.faqAnswerMinWordsHint },
  "kb.faq.generation_mode": { label: C.faqGenerationModeLabel, hint: C.faqGenerationModeHint },
  "kb.faq.aspect_k": { label: C.faqAspectKLabel, hint: C.faqAspectKHint },
  "kb.faq.faqs_per_aspect": { label: C.faqPerAspectLabel, hint: C.faqPerAspectHint },
  "kb.faq.max_per_section_aspect": { label: C.faqMaxPerSectionAspectLabel, hint: C.faqMaxPerSectionAspectHint },
  "kb.faq.faq_tier_tenants": { label: C.faqTierTenantsLabel, hint: C.faqTierTenantsHint },
  "kb.ocr.enabled": { label: C.ocrEnabledLabel, hint: C.ocrEnabledHint },
  "kb.ocr.dpi": { label: C.ocrDpiLabel, hint: C.ocrDpiHint },
  "kb.ocr.max_pages": { label: C.ocrMaxPagesLabel, hint: C.ocrMaxPagesHint },
  "kb.ocr.jpeg_quality": { label: C.ocrJpegLabel, hint: C.ocrJpegHint },
  "kb.ocr.image_tokens": { label: C.ocrImageTokensLabel, hint: C.ocrImageTokensHint },
  "kb.ocr.image_tokens_dense": { label: C.ocrImageTokensDenseLabel, hint: C.ocrImageTokensDenseHint },
  "kb.ocr.dense_min_megapixels": { label: C.ocrDenseMinMpLabel, hint: C.ocrDenseMinMpHint },
  "kb.ocr.image_tokens_retry": { label: C.ocrImageTokensRetryLabel, hint: C.ocrImageTokensRetryHint },
  "kb.rerank.backend": { label: C.rerankBackendLabel, hint: C.rerankBackendHint },
  "kb.rerank.model": { label: C.rerankModelLabel, hint: C.rerankModelHint },
  "kb.rerank.top_k": { label: C.rerankTopKLabel, hint: C.rerankTopKHint },
  "kb.rerank.timeout_s": { label: C.rerankTimeoutLabel, hint: C.rerankTimeoutHint },
  "kb.rerank.max_doc_chars": { label: C.rerankMaxDocCharsLabel, hint: C.rerankMaxDocCharsHint },
  "kb.rerank.base_url": { label: C.rerankBaseUrlLabel, hint: C.deployConfigured },
  "kb.answer.condition_audit": { label: C.conditionAuditLabel, hint: C.conditionAuditHint },
  "kb.regression.max_cases_per_night": { label: C.regressionMaxLabel, hint: C.regressionMaxHint },
  "kb.answer.evidence_gate_decision": { label: C.evidenceGateLabel, hint: C.evidenceGateHint },
  "kb.embedding.backend": { label: C.embeddingLabel, hint: C.deployConfigured },
};
