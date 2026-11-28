# Farm360 V11.1 — Bản vá lưu và duyệt

## Nguyên nhân đã xác nhận
Biểu mẫu có hai nút `name="action"`. Trong DOM của Chromium, `form.action` trả về `[object RadioNodeList]` thay vì địa chỉ gửi. JavaScript V11 đã dùng giá trị này trong `fetch()`, tạo URL sai. Phản hồi 404 hoặc 403 bị gộp chung thành thông báo lỗi phiên đăng nhập/quyền, gây hiểu nhầm. Lỗi nằm ở tầng trình duyệt, không phải chỉ do phiên đăng nhập.

## Thay đổi
- `static/farm/app.js`: đọc thuộc tính HTML bằng `getAttribute('action')`, giữ nguyên query, gửi đúng `action` của nút; phân biệt lỗi 403/404 và CSRF; không báo lưu thành công khi bị chuyển tới trang đăng nhập/đổi mật khẩu.
- `templates/farm/form.html`: đặt URL gửi tường minh bằng `request.get_full_path`, bỏ vòng lặp trùng trường ẩn (partial `form_errors.html` đã kết xuất các trường này).
- `templates/base.html`: thêm `?v=11.1` vào URL JavaScript để tránh cache bản cũ.
- `farm/errors.py`: trả JSON thông báo chính xác cho AJAX bị từ chối. Không bỏ CSRF, không nới phân quyền.
- `farm/tests/test_save_hotfix.py`: 4 test hồi quy (duyệt modal, CSRF sai, sai trang trại, URL không tồn tại).
- `scripts/qa_browser_save_hotfix.py`: 7 thao tác trên HTML Django và JavaScript thật trong Chromium, chuyển FormData sang Django Client có kiểm CSRF trên bản sao database demo. Kiểm tra chuyển chuồng một phần/toàn bộ, bán khoán, ghi thu, nhập kho, lưu nháp và gửi duyệt với nhân viên; đối chiếu số dư. Đây không phải kiểm thử E2E qua mạng vì Chromium chặn URL localhost.

## Kết quả
- Django: 247/247 test, không lỗi System Check.
- Chromium + FormData + Django: 7/7 giao dịch thành công; xác nhận lỗi DOM cũ.
- Không có migration mới. Database bàn giao V11 giữ nguyên từng byte. Dữ liệu dùng trong kiểm thử được tạo trên bản sao riêng.

## Cài bản vá nhỏ (khuyến nghị nếu đã nhập dữ liệu)
1. Dừng server bằng Ctrl+C; sao lưu db.sqlite3.
2. Giải nén Farm360_V11_1_Hotfix.zip trực tiếp vào thư mục chứa manage.py, chọn ghi đè các file trùng. ZIP vá không chứa database.
3. Khởi động lại bằng `& .\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000`.
4. Nhấn Ctrl+F5 trên trang chính, mở lại biểu mẫu và thử lưu. Không chạy seed_demo hoặc thay database.
5. Nếu còn lỗi, gửi thông báo mới và dòng POST trong terminal server. Nếu lỗi quyền hoặc CSRF thật, không tắt cơ chế bảo mật.

Bản đầy đủ Farm360_V11_1.zip vẫn chứa demo V11. Chỉ dùng khi cần giải nén lại toàn bộ; không chép database demo đè lên dữ liệu cá nhân.
