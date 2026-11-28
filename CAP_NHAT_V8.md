# Farm360 V8 — Báo cáo thay đổi và QA

## 1. Phạm vi và quyết định thiết kế

Bản nền: Farm360 V7. Giữ phong cách giao diện, CSS hiện hữu, sơ đồ trang trại và các phân hệ không thuộc phạm vi loại bỏ. Các ngoại lệ theo yêu cầu V8: gỡ CRUD hồ sơ cá thể, bỏ PDF/CSV, chuyển nghiệp vụ kho ra khỏi Nhập/Xuất đàn. Không xóa hồ sơ lịch sử đã phát sinh giao dịch.

- Vật nuôi chỉ còn Chuồng và khu nuôi, Danh sách đàn / lứa, Sơ đồ trang trại. Nút thêm đàn ở danh sách đàn hoặc chi tiết chuồng; tại chuồng, chọn sẵn khu. Đàn một con được tạo như đàn bình thường.
- Gỡ registry CRUD, form, tab, hành động, route `/animals/` và lựa chọn cá thể trong giao dịch mới. Giữ model Animal và khóa ngoại lịch sử nội bộ để bảo toàn dữ liệu, không mở lại CRUD. Migration chuyển toàn bộ batch sang `herd`; 2/4 đàn cũ thay đổi mode, không thay đổi số lượng. 6 hồ sơ cá thể cũ vẫn lưu trong DB, không tự tách thành 6 đàn vì có thể đếm hai lần hoặc làm lệch lịch sử. Nếu cần quản lý riêng từng con, tạo đàn số lượng 1 với quy trình chuyển đàn phù hợp. Sơ đồ giữ bố cục; màu tự động không suy đoán giới tính từ hồ sơ cá thể cũ, có thể chọn phân loại ghim thủ công như trước.
- Nhập/Xuất đàn chỉ hiển thị nghiệp vụ vật nuôi. Kho có danh sách giao dịch riêng `/inventory/transactions/` và trang chọn nghiệp vụ `/inventory/transactions/new/`. Đường dẫn giao dịch cũ còn dùng được; `?group=stock` điều hướng tới danh sách kho. `/record/` là điểm ghi nhận nhanh tổng hợp từ dashboard; không phải tab lồng trong Nhập/Xuất đàn.
- Chỉ xuất .xlsx ở giao diện nghiệp vụ; loại bỏ xử lý CSV/PDF, giữ Excel định dạng V7. Định dạng cũ bị từ chối HTTP 400. Sao lưu dữ liệu kỹ thuật không phải báo cáo Excel, giữ nguyên.
- Hồ sơ quản lý/nhân viên có thể không có tài khoản. Họ vẫn có thể được gán khu, chấm công và lập/trả lương. Có thể tạo tài khoản về sau qua chỉnh sửa. Chủ trang trại phải có tài khoản; không có tài khoản thì không có quyền đăng nhập. Không xóa hay thay đổi tài khoản đã có. 
- Quay lại theo cấp bậc; tham số nguồn nội bộ được kiểm tra, bỏ phần lồng ghép, giữ bộ lọc hợp lệ. Sau lưu trang chi tiết không trỏ ngược vào form sửa. Fallback danh sách đàn là `/livestock/`; khu mở từ sơ đồ có thể quay lại sơ đồ.
- Giữ nguyên kiểm soát xác nhận giao dịch, khóa bảng lương đã trả và lịch sử; không bổ sung xóa tùy ý bản ghi đã xác nhận. Các hành động ngừng sử dụng/đóng hoặc điều chỉnh theo nghiệp vụ vẫn áp dụng.

## 2. Danh sách file thay đổi theo hạng mục

Tên dưới đây tính từ thư mục `Farm360/`. Một số file dùng chung cho nhiều hạng mục.

| Hạng mục | File chỉnh sửa hoặc bổ sung |
|---|---|
| Điều hướng Vật nuôi, bỏ CRUD cá thể | `farm/urls.py`, `farm/views.py`, `farm/forms.py`, `farm/context.py`, `farm/livestock_ui.py`, `farm/ui.py`, `farm/screens.py`, `farm/services.py`, `templates/farm/livestock.html`, `templates/farm/detail.html`, `templates/farm/list.html`, `templates/farm/form.html`, `templates/farm/layout.html`, `static/farm/layout.js` |
| Tách giao dịch kho | `farm/urls.py`, `farm/views.py`, `farm/context.py`, `farm/forms.py`, `farm/services.py`, `farm/inline_catalog.py`, `templates/base.html`, `templates/farm/dashboard.html`, `templates/farm/list.html`, `templates/farm/form.html` |
| Chỉ xuất Excel | `farm/exports.py`, `farm/views.py`, `farm/report_ui.py`, `templates/farm/list.html`, `templates/farm/reports.html`, `templates/farm/payroll.html`, `requirements.txt` |
| Hồ sơ nhân sự độc lập | `farm/models.py`, `farm/forms.py`, `farm/views.py`, `farm/account_security.py`, `farm/payroll.py`, `farm/permissions.py`, `farm/screens.py`, `templates/farm/form.html`, `templates/farm/detail.html`, `templates/farm/payroll.html` |
| Migration và dữ liệu | `farm/migrations/0008_optional_staff_and_herd.py` (mới), `farm/migrations/0009_owner_account_constraint.py` (mới), `db.sqlite3`, `farm/management/commands/seed_demo.py`, `farm/management/commands/seed_uiux_qa.py` |
| Quay lại, bộ lọc, form và phiên trang trại | `farm/presentation.py`, `farm/views.py`, `farm/screens.py`, `farm/context.py`, `farm/forms.py`, `farm/ui.py`, `static/farm/ux-v5.js`, `static/farm/layout.js`, `templates/base.html`, `templates/farm/detail.html`, `templates/farm/form.html`, `templates/farm/list.html`, `templates/farm/layout.html`, `templates/farm/onboarding.html`, `templates/farm/payroll.html`, `templates/registration/access.html` |
| QA và tài liệu | `farm/tests/test_http.py`, `farm/tests/test_ui_v3.py`, `farm/tests/test_ux_v7.py`, `farm/tests/test_ux_v8.py` (mới), `scripts/browser_check.py`, `README.md`, `CAP_NHAT_V8.md` (mới), `docs/qa-v8-http.json`, `docs/qa-v8-render.json`, `docs/qa-v8-tests.txt` (mới) |

## 3. Lỗi/phát hiện bổ sung và cách xử lý

| Phát hiện | Khắc phục |
|---|---|
| Hồ sơ cá thể lịch sử có thể ngăn giảm số lượng đàn | Chuyển mode sang herd; giao dịch số lượng không phụ thuộc hồ sơ cá thể cũ, vẫn giữ khóa ngoại phục vụ lịch sử. |
| Dashboard và menu cũ có thể dẫn vào giao dịch kho lẫn với đàn | Tách menu và danh sách; giữ điểm ghi nhận nhanh tổng hợp riêng, phân loại số phiếu chờ duyệt. |
| Xuất vật tư thông thường bị yêu cầu chọn đàn | Bỏ điều kiện bắt buộc cho xuất kho thông thường; giữ yêu cầu đàn khi ghi nhận chăm sóc. |
| Quyền ghi kho và quyền cấu hình bị sử dụng không nhất quán | Đồng bộ quyền stock_write ở form vật tư và tạo nhanh danh mục vật tư. |
| Nút quay lại, nguồn điều hướng lồng nhau và phân trang làm mất đường dẫn gốc | Chuẩn hóa nguồn nội bộ, giới hạn trang cha hợp lệ, loại tham số lồng và giữ query bộ lọc. |
| Tab trình duyệt cũ có thể gửi form sau khi người dùng chuyển trang trại ở tab khác | Gửi dấu ngữ cảnh trang trại cùng form và request sửa sơ đồ; kiểm tra backend, từ chối ngữ cảnh không khớp. CSRF và kiểm tra phạm vi đối tượng vẫn giữ nguyên. |
| ID điền sẵn từ GET quá lớn hoặc ký tự số không hợp lệ có thể gây lỗi | Kiểm tra trước khi truy vấn; bỏ prefill không hợp lệ. |
| Ô số có thể hiển thị số 0 dư khi nhập | Chuẩn hóa số nhập khi rời ô; giữ validation backend và giá trị số 0 hợp lệ. |
| Lệnh tạo demo còn sinh hồ sơ cá thể và mode mixed/individual | Chuyển demo/fixture mới về herd, dùng loại khu chuẩn; kiểm tra seed trên DB trống. |
| Script QA cũ còn tìm nút lọc, định dạng xuất đã bỏ | Cập nhật selector và kỳ vọng cho cơ chế tự lọc, Excel, trạng thái hiện tại. |

## 4. Kết quả kiểm thử thực tế

- `python manage.py test`: 221/221 đạt với cấu hình mặc định (18,750 giây trong môi trường thử). Gồm 207 bài kiểm thử kế thừa, với các kỳ vọng cũ liên quan tính năng đã chủ động loại bỏ được cập nhật; 14 bài hồi quy mới. Không phải toàn bộ 207 test được giữ nguyên nội dung.
- `manage.py check`: không phát hiện vấn đề. `makemigrations --check --dry-run`: không phát hiện migration thiếu. Migration 0008/0009 chạy trên bản sao V7 và DB mới; SQLite integrity_check OK, foreign_key_check không có lỗi. Đối chiếu các cột gốc của 23 bảng nghiệp vụ: 22 bảng không đổi, bảng batch chỉ thay 2 mode. 6 hồ sơ Animal, 22 giao dịch Operation và 6 Membership cũ còn nguyên.
- Seed demo chạy được trên DB mới, tạo 4 đàn herd, không sinh Animal. Không đưa dữ liệu thử bổ sung vào database giao cho người dùng.
- HTTP trực tiếp qua Django local: 3 vai trò × 32 lượt = 96 lượt, 74 HTTP 200, 19 HTTP 403 theo quyền, 3 HTTP 404 do route cá thể đã bỏ. Không có 5xx. Đăng nhập qua CSRF thật; kiểm thử hồi quy có POST từ trang trại cũ và request CSRF không hợp lệ.
- Chromium: 14 màn hình HTML thực do Django trả về, mỗi màn hình ở 390 và 1440 px = 28 lần kết xuất; không thấy lỗi JavaScript page error hoặc tràn ngang toàn trang. Kiểm tra cú pháp JS bằng Node đạt. Trình duyệt bị chính sách môi trường chặn kết nối localhost, nên kết xuất qua HTML và tài nguyên nội tuyến, không phải E2E trực tiếp. Không xác nhận tất cả click, modal, upload và kéo thả trên trình duyệt thật.
- Chi tiết kết quả: `docs/qa-v8-http.json`, `docs/qa-v8-render.json`, `docs/qa-v8-tests.txt`.

## 5. Giới hạn và triển khai

Chưa kiểm thử PostgreSQL production, tải đồng thời, tất cả tổ hợp quyền và toàn bộ tương tác trình duyệt trực tiếp; không khẳng định mọi lỗi đều đã được loại bỏ. Server thử nghiệm local được dùng để kiểm tra, không deploy website của người dùng. Mã nguồn tài liệu/báo cáo cũ được giữ nguyên như tư liệu tham chiếu; báo cáo môn học cần cập nhật mô tả cá thể, định dạng xuất và mô hình nhân sự để khớp V8. Bản ZIP không chứa môi trường ảo, bí mật local, DB QA. Nếu có dữ liệu mới hơn V7, sao lưu và dùng DB mới nhất của người dùng trước khi migrate; không chạy seed_demo trên dữ liệu thật.
