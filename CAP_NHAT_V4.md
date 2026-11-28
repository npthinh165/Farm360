# Farm360 – cập nhật V4

## Các thay đổi
- Thu chi có route `/finance/`, `/finance/new/`, `/finance/<id>/` và `/finance/<id>/edit/`. Mục Hoạt động không chứa phiếu thu chi; đường dẫn cũ vẫn tương thích. Xuất CSV riêng `/export/finance/`.
- Menu Vật nuôi mở trực tiếp `/livestock/`, gồm thẻ khu nuôi, thẻ cá thể đang nuôi, các liên kết tới danh sách đàn/cá thể hiện có. Số lượng khu được tính từ các đàn chưa kết thúc thuộc khu trực tiếp, không cộng trùng các khu con. Nhật ký chăm sóc cá thể hiển thị rõ là nhật ký cấp đàn (schema hiện tại không có nhật ký riêng từng cá thể).
- Sơ đồ `/livestock/layout/`: một ghim mỗi khu nuôi, số lượng lấy từ dữ liệu đàn thực tế, tọa độ chuẩn hóa 0..1, góc xoay từng bước 90 độ. Ảnh JPG/PNG/WebP tối đa 5 MB được xử lý thành JPEG và lưu DB theo trang trại. Bỏ ảnh không xóa ghim; bỏ ghim không xóa khu nuôi. Chủ trang trại chỉnh sửa; quản lý và nhân viên chỉ xem ghim trong khu vực được phân công. Ảnh mặt bằng dùng chung cho thành viên trang trại.
- Nếu không đủ dữ liệu giới tính gia cầm thì màu mặc định là chưa rõ. Chủ trại có thể chọn màu giới tính cho ghim (không thay đổi dữ liệu đàn). Chuồng trống và vật nuôi khác có màu riêng.
- Migration `0004_farmlayout_layoutpin` bổ sung hai bảng, không thay đổi cấu trúc bảng nghiệp vụ hiện có. Database SQLite gốc được giữ lại và đã áp dụng migration trong bản đóng gói.

## Chạy trên Windows (PowerShell)
```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver
```
Mở http://127.0.0.1:8000/ và đăng nhập tài khoản đang có. Nếu cập nhật thư mục cũ, sao lưu `db.sqlite3`, giữ cấu hình `.env` của bạn và chạy migrate. Không dùng database của file ZIP để ghi đè dữ liệu mới hơn trên máy bạn.

## Kiểm thử
`python manage.py check` và `python manage.py test farm.tests` (178 test đều đạt trong môi trường SQLite); `node --check static/farm/layout.js` đạt. Môi trường kiểm thử chặn trình duyệt kết nối máy chủ HTTP, nên kiểm thử backend bằng Django test client; ảnh xem trước dùng dữ liệu demo riêng, không phải dữ liệu trang trại thật.

Bản đóng gói không có `.venv`, cache Python, `.env`, `.local-secret`, backup cũ và thư mục reference; cài lại thư viện theo requirements. Không triển khai lên máy chủ/website đang hoạt động.
