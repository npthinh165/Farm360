# Farm360 V6 — điều hướng Quay lại và sơ đồ

Dựa trên ZIP V5, chỉ thay đổi lớp trình bày và điều hướng:
- Bỏ hàng chú thích màu trên trang `/livestock/layout/`. Giữ nguyên màu ghim, dữ liệu, ảnh nền, xoay/kéo/thêm/xóa ghim và toàn bộ chức năng của trang.
- Nút Quay lại ưu tiên mục trước đó trong lịch sử trình duyệt cùng website, bao gồm URL bộ lọc/phân trang; không tạo một mục lịch sử mới mỗi lần quay lại. Trình duyệt hỗ trợ Navigation API sử dụng trực tiếp mục lịch sử; trình duyệt cũ sử dụng history.back và lưu referrer trong history.state. Khi không có lịch sử phù hợp, sử dụng href cũ làm đích dự phòng. Không điều hướng ngược đến trang xác thực nhạy cảm, API hoặc website bên ngoài.
- Giữ nguyên nút Hủy, các đường dẫn đăng nhập/khôi phục, và hành vi đóng modal thao tác nhanh (return_to). Lưu và duyệt tiếp tục theo quy tắc V5.
- Tìm kiếm/lọc tự động dùng replaceState giữ nguyên history.state để không làm mất nguồn điều hướng.
- Không thay đổi route, backend, migrations, database hay phân quyền.

Kiểm tra: Django check thành công, makemigrations --check không có thay đổi, 196/196 Django tests đạt, 14/14 bài kiểm tra logic JavaScript với API trình duyệt mô phỏng (node scripts/test_navigation_v6.cjs). Ảnh xem trước sơ đồ được kết xuất từ HTML Django bằng Chromium. Chromium bị chặn truy cập URL HTTP/HTTPS thử nghiệm nên chưa kiểm thử quay lại đầu cuối trên máy chủ live.

Nếu đã sử dụng V5 trên máy, sao lưu và giữ lại db.sqlite3, .env, thư mục media nếu có. Không cần seed lại dữ liệu. Có thể chỉ chép các file thay đổi vào thư mục V5, hoặc giải nén ZIP V6 và sử dụng database của mình.
