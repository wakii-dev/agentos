import { test as setup } from "@playwright/test";
import { HR_USERS, loginAs } from "./helpers/kb";
import { HR_AUTH_STATE } from "./helpers/kbUat";

/**
 * Đăng nhập THẬT qua `/login` MỘT lần cho mỗi vai HR của chuỗi duyệt rồi lưu `storageState`
 * — cùng khuôn với `auth.setup.ts` (project `kb-auth`), cho lane `kb-uat`.
 *
 * Vì sao không đăng nhập trong `beforeEach`: core giới hạn 10 lần đăng nhập/phút cho mỗi
 * tài khoản (`routes_auth._LOGIN_PER_USERNAME_RPM`, đếm cả lần đúng). Lane này chạy ngay
 * trước `kb_admin` (cũng dùng `hr.lead`) nên mỗi lần đăng nhập thừa ở đây làm lane kia nhận
 * "Đăng nhập sai quá nhiều lần" — một lỗi giữa hai lane, không phải lỗi sản phẩm.
 */
for (const [role, user] of Object.entries(HR_USERS)) {
  setup(`đăng nhập ${user.username} (vai HR ${role})`, async ({ page }) => {
    await loginAs(page, user);
    await page.context().storageState({ path: HR_AUTH_STATE[role as keyof typeof HR_USERS] });
  });
}
