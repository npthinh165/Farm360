# Farm360 V9 – Cập nhật nghiệp vụ thực tế

## Thay đổi
- Nhân sự: chủ trang trại xóa hồ sơ quản lý/nhân viên chưa có tài khoản và lịch sử; nếu đã có tài khoản, chấm công, bảng lương hoặc công việc thì ngừng hoạt động và thu hồi quyền truy cập trang trại. Danh sách mặc định hiện người đang hoạt động; có thể lọc hồ sơ đã ngừng.
- Chuồng/ao: bỏ nhập và hiển thị phân khu, giữ quan hệ cha cũ trong database để không vô tình mở rộng hoặc thu hẹp phạm vi quyền. Không sửa sơ đồ trang trại, CSS cũ hoặc layout.js.
- Quyền: chủ trang trại luôn duyệt được; quản lý phải có quyền tương ứng. Migration 0012 chuyển quyền duyệt mặc định của quản lý hiện có thành quyền được cấp tường minh để không làm mất quyền cũ. Có thể bỏ chọn quyền trong Nhân sự. Nhân viên không duyệt. Phiếu nháp, cần bổ sung và cần duyệt có thể được người có quyền duyệt trực tiếp. Phiếu đã duyệt không áp dụng lại.
- Xuất bán: số con giảm đàn tách khỏi lượng tính tiền và đơn vị (con/kg/tạ/tấn hoặc tự nhập). Đàn lớn: chọn số con ước tính hoặc toàn bộ đàn; không tự suy ra số con từ cân nặng nếu chưa có căn cứ. Hao hụt và chuyển chuồng hỗ trợ lựa chọn tương tự. Báo ốm có số con ảnh hưởng tùy chọn, không tự làm giảm đàn. Chuyển chuồng chọn nơi đến, có thể tạo đàn nhận mới nếu không chọn đàn có sẵn.
- Công việc chăm sóc: Hoạt động > Công việc chăm sóc. Chọn ngày, đàn, công việc và tích nhiều nhân viên được phân công tại chuồng. Nhân viên có tài khoản thấy công việc được giao, ghi sử dụng vật tư hoặc nhật ký khác. Vật tư trừ đúng một lần khi phiếu được duyệt; nhật ký liên kết công việc, người ghi, vật tư. Hoàn thành công việc khi có nhật ký và không còn phiếu vật tư chưa duyệt. Nhân sự không tài khoản cần người có quyền ghi hộ.
- Thu chi: danh mục lọc theo loại thu/chi đã chọn, đơn vị nhập tự do và gợi ý lại từ dữ liệu đã lưu; số tiền có thể tính từ số lượng và đơn giá; lấy chuồng từ đàn. Nếu thu/chi không gắn đàn và có nhiều khu vực, vẫn cần chọn khu vực ghi nhận để bảo toàn cơ chế phạm vi dữ liệu.
- Ghi chú tùy chọn, có ghi chú vật tư. Tiền và số hiển thị trên web theo nhóm nghìn dấu chấm, dấu phẩy thập phân. Cập nhật parser báo cáo/Excel tương ứng. Excel vẫn lưu số dạng số để tính toán; cách hiển thị dấu phân cách còn phụ thuộc thiết lập vùng của Excel.
- Việt hóa các nhãn nghiệp vụ và tên trạng thái/loại chuồng, thay các mã audit kỹ thuật bằng nhãn tiếng Việt ở danh sách. Không dịch tên riêng, đơn vị hoặc nội dung người dùng đã nhập. Không khẳng định mọi chuỗi tiếng Anh trong giao diện cũ đã được rà hết.

## Tệp chính
- farm/models.py, forms.py, services.py, views.py, permissions.py, inline_catalog.py, ui.py, context.py, tasks.py, urls.py, report_ui.py, exports.py
- templates/farm/tasks.html, form.html, detail.html, list.html; templates/partials/field.html; static/farm/app.js
- farm/migrations/0010_ux_v9_tasks_units.py, 0011_ux_v9_incident.py, 0012_preserve_manager_approval.py
- farm/tests/test_ux_v9.py, test_ui_v3.py, test_ux_v5.py, factories.py; các lệnh seed demo/QA.

## Kiểm thử và giới hạn
- Django check, migration, kiểm tra không còn migration thiếu, SQLite integrity_check và foreign_key_check: đạt.
- 228 test Django, trong đó 7 test mới V9. Một số test cũ được cập nhật theo yêu cầu mới (bỏ phân khu, ghi chú tùy chọn, định dạng số, đơn vị thu chi, quyền quản lý).
- Server local chạy trên bản sao database, HTTP GET /accounts/login/ trả 200. Chromium bị chặn ERR_BLOCKED_BY_ADMINISTRATOR khi truy cập localhost; chưa xác nhận E2E trình duyệt. Node kiểm tra cú pháp app.js đạt.
- Không có tài khoản kiểm thử mới trong database giao. Không deploy production. Sao lưu DB đang dùng trước khi nâng cấp; không chạy seed_demo nếu đã có dữ liệu.
