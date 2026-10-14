# Hướng dẫn vào hệ thống test — Thêm host trên Windows & macOS

> Để mở được **https://agentops.test**, máy của bạn cần biết hệ thống test nằm ở đâu.
> Bạn chỉ cần thêm **3 dòng** vào file `hosts`. Làm 1 lần, dùng mãi.

---

## Bước 0 — Server test ở đâu

Hệ thống test chạy tại IP **`172.30.39.2`**.

> Lưu ý: máy bạn và máy server phải **cùng mạng** (cùng WiFi/LAN hoặc VPN công ty).

3 dòng cần thêm (copy nguyên xi):

```
172.30.39.2   agentops.test
172.30.39.2   keycloak.test
172.30.39.2   s3.agentops.test
```

---

## 🪟 Trên Windows

1. Bấm phím **Windows**, gõ `Notepad`.
2. **Chuột phải** vào Notepad → **Run as administrator** (chạy bằng quyền quản trị — bắt buộc, nếu không sẽ không lưu được).
3. Trong Notepad: **File → Open**, dán đường dẫn này vào ô tên file rồi Enter:
   ```
   C:\Windows\System32\drivers\etc\hosts
   ```
   (Nếu không thấy file, đổi bộ lọc ở góc phải dưới từ *Text Documents* sang **All Files**.)
4. Kéo xuống cuối file, thêm 3 dòng:
   ```
   172.30.39.2   agentops.test
   172.30.39.2   keycloak.test
   172.30.39.2   s3.agentops.test
   ```
5. **File → Save** (Ctrl + S).
6. Mở trình duyệt, vào **https://agentops.test**.

---

## 🍎 Trên macOS

1. Mở **Terminal** (Spotlight `Cmd + Space` → gõ `Terminal`).
2. Gõ lệnh sau rồi Enter (sẽ hỏi mật khẩu máy — gõ vào, màn hình không hiện ký tự là bình thường):
   ```bash
   sudo nano /etc/hosts
   ```
3. Dùng phím mũi tên kéo xuống cuối file, thêm 3 dòng:
   ```
   172.30.39.2   agentops.test
   172.30.39.2   keycloak.test
   172.30.39.2   s3.agentops.test
   ```
4. Lưu lại: bấm **Ctrl + O** → **Enter** → thoát **Ctrl + X**.
5. (Tuỳ chọn) Xoá cache DNS cho chắc:
   ```bash
   sudo dscacheutil -flushcache; sudo killall -HUP mDNSResponder
   ```
6. Mở trình duyệt, vào **https://agentops.test**.

---

## Đăng nhập

Mở **https://agentops.test** và đăng nhập bằng một trong các account test dưới đây. **Mọi mật khẩu đều là `demo`.**

| Username | Mật khẩu | Chain (tenant) | Vai trò |
|---|---|---|---|
| `finance.lead` | `demo` | fptshop | Tax lead + operator — **nên dùng để test chính**, đi được hết luồng |
| `finance.approver` | `demo` | fptshop | Người phê duyệt |
| `finance.auditor` | `demo` | fptshop | Kiểm toán (chỉ xem) |
| `workflow.publisher` | `demo` | fptshop | Xuất bản workflow |
| `builder.finance` | `demo` | fptshop | Builder mảng finance |
| `builder.tax` | `demo` | fptshop | Builder mảng tax |
| `admin.platform` | `demo` | **long_chau** | Platform admin — test cô lập đa tenant |

> **Vào nhanh nhất:** đăng nhập `finance.lead` / `demo` rồi đi luồng `/teams/new`.
> Dùng `admin.platform` (tenant khác — `long_chau`) để thử cô lập tenant: sẽ không thấy dữ liệu của `fptshop`.

---

## Gặp lỗi? · Troubleshooting

| Hiện tượng | Cách xử lý |
|---|---|
| Trình duyệt báo **"không bảo mật / Your connection is not private"** | Bình thường với chứng chỉ nội bộ. Bấm **Advanced → Proceed to agentops.test**. |
| Trang **không tải được / timeout** | Kiểm tra: (1) gõ đúng 3 dòng chưa, (2) máy bạn và server **cùng mạng/VPN** chưa, (3) ping thử: `ping 172.30.39.2`. |
| Windows **không cho lưu** file hosts | Bạn chưa mở Notepad bằng **Run as administrator**. Mở lại đúng cách. |
| Đã thêm nhưng vẫn vào trang cũ | Xoá cache DNS (macOS xem Bước 5) hoặc khởi động lại trình duyệt. |
| Đăng nhập chuyển sang **keycloak.test** rồi lỗi | Thiếu dòng `keycloak.test` trong file hosts — thêm lại cho đủ 3 dòng. |

---

## Gỡ bỏ (khi không cần nữa)

Mở lại file `hosts` như trên, **xoá 3 dòng** đã thêm, lưu lại.
