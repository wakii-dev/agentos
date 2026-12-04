/**
 * Bề mặt cảm ứng: trang chat nhúng trong WebView của app di động (`src/embed/`). Portal web không
 * bao giờ bật cờ này, nên mặc định `false` giữ nguyên giao diện web.
 *
 * Khi bật, ô của thẻ form dùng điều khiển gốc của hệ điều hành (ô ngày `type="date"` thay lịch tự
 * vẽ, vì popover bị cắt trong vùng cuộn và gõ `dd/mm/yyyy` khó trên bàn phím điện thoại) và nút
 * gửi của thẻ rộng hết hàng. Cỡ chữ 16px + chiều cao tối thiểu 44px đặt bằng lớp ở gốc trang nhúng.
 */
import { createContext, useContext } from "react";

export const TouchSurfaceContext = createContext(false);

export function useTouchSurface(): boolean {
  return useContext(TouchSurfaceContext);
}
