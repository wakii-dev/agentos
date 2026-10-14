/**
 * BUG #1: Vietnamese diacritics must be transliterated to ASCII when slugging,
 * never deleted. FE mirror of services/tests/test_text_utils.py.
 */
import { describe, expect, it } from 'vitest';
import { slugifyVi, stripAccentsVi } from './slug';

describe('slugifyVi', () => {
  it('transliterates the user-reported symptom string', () => {
    // Must NOT become h_th_ng_bi_fptshop with dropped vowels.
    expect(slugifyVi('Hệ thống bị FPTShop')).toBe('he_thong_bi_fptshop');
  });

  it('maps đ/Đ (which NFKD does not decompose) to d/D', () => {
    expect(slugifyVi('Đối soát Ví')).toBe('doi_soat_vi');
    expect(slugifyVi('Đơn vị')).toBe('don_vi');
    expect(slugifyVi('ĐỐI SOÁT')).toBe('doi_soat');
  });

  it('handles the full vowel set', () => {
    expect(slugifyVi('ăâêôơư áàảãạ')).toBe('aaeoou_aaaaa');
  });

  it('leaves pure-ascii unchanged', () => {
    expect(slugifyVi('FS_L_DSTax_L2')).toBe('fs_l_dstax_l2');
    expect(slugifyVi('alepay')).toBe('alepay');
  });

  it('is idempotent', () => {
    const once = slugifyVi('Đối soát Ví');
    expect(slugifyVi(once)).toBe(once);
    expect(slugifyVi('he_thong_bi_fptshop')).toBe('he_thong_bi_fptshop');
  });

  it('collapses punctuation/whitespace and trims edges', () => {
    expect(slugifyVi('  Cổng  thanh-toán!! ')).toBe('cong_thanh_toan');
  });

  it('returns fallback when empty', () => {
    expect(slugifyVi('')).toBe('');
    expect(slugifyVi('', 'portal')).toBe('portal');
    expect(slugifyVi('---', 'agent')).toBe('agent');
    expect(slugifyVi('!!!')).toBe('');
  });

  it('matches the StepEditor runtime-param use', () => {
    // {{runtime.<slug>}} must carry a readable transliteration, not gaps.
    expect(`{{runtime.${slugifyVi('Kỳ báo cáo')}}}`).toBe('{{runtime.ky_bao_cao}}');
  });
});

describe('stripAccentsVi', () => {
  it('preserves letters, never drops them', () => {
    expect(stripAccentsVi('Hệ thống bị FPTShop')).toBe('He thong bi FPTShop');
    expect(stripAccentsVi('Đối soát Ví')).toBe('Doi soat Vi');
  });

  it('leaves pure-ascii unchanged', () => {
    expect(stripAccentsVi('Report FRT 2026')).toBe('Report FRT 2026');
    expect(stripAccentsVi('')).toBe('');
  });
});
