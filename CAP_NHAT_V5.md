# Farm360 V5 — Cập nhật UX trên nền V4

## Phạm vi giữ nguyên
- Giữ toàn bộ URL và module V4, thêm route POST xóa danh mục chưa được sử dụng.
- `templates/farm/layout.html` và `static/farm/layout.js` giữ nguyên từng byte; không thay đổi bố cục, màu, chú thích, ghim hoặc dữ liệu của `/livestock/layout/`.
- Giữ nguyên CSS V4, chỉ bổ sung các selector cho form, danh sách, thanh thao tác nhanh và accordion.
- SQLite đi kèm là bản sao database V4 đã chạy migration 0005. So sánh tất cả bảng/cột cũ trước và sau migration cho kết quả giống nhau (ngoại trừ bảng lịch sử migration). Không đưa dữ liệu kiểm thử/demo mới vào bản sao này.

## Các thay đổi
1. Loài, giống, vật tư và phân khu sử dụng combobox có gợi ý. Danh mục mới được tạo trong transaction của form; nếu form không hợp lệ, danh mục không được lưu. Các quyền tạo danh mục vẫn theo quyền cấu hình hiện có. Vật tư mới được tạo tại luồng nhập kho, cần khu kho, đơn vị và nhóm vật tư; xuất kho sử dụng vật tư tồn tại. Khu nuôi hỗ trợ tự gợi ý mã, loại khu bằng nút chọn nhanh và phân khu mới ngay tại form. Form đàn mở thẳng, giữ đường dẫn chọn loài qua `?choose=1`.
2. Chi tiết khu nuôi/đàn có bốn nút mở modal cùng hệ thống form và endpoint cũ; báo ốm chuyển đổi giữa báo sự cố và hao hụt. Người có quyền duyệt có thể chọn “Lưu và duyệt ngay”; nhân viên vẫn gửi duyệt. Checkbox nhập kho tự ghi phiếu chi bật mặc định. Xuất bán có đơn giá dương sinh khoản thu. Phiếu xuất kho có hoạt động cho ăn/dùng thuốc sẽ ghi nhật ký chăm sóc khi được duyệt, không trừ kho lần hai. Trường tùy chỉnh chăm sóc được lưu theo form. Bản ghi tài chính liên kết dùng mã nguồn giao dịch và giá trị chính xác; mua vật tư dự trữ không tính lại chi phí sản xuất. Các quy tắc điều chỉnh và đảo giao dịch cũ vẫn áp dụng (điều chỉnh khoản thu/chi liên kết trước khi đảo nguồn; đối chiếu nhật ký sử dụng trước khi đảo xuất kho). Không có model tồn kho sản phẩm thu hoạch riêng trong V4: bán vật nuôi giảm số lượng đàn; bán trứng/sữa/sản phẩm khác ghi thu riêng, không tự giảm số con.
3. Trang trại tạo từ đăng ký hoặc thêm trang trại được nạp 7 loài, giống mẫu và danh mục thu chi. Không tự nạp lại vào trang trại hiện có, không sinh đàn, vật tư hoặc số dư giả. Có thể chỉnh sửa, xóa danh mục chưa phát sinh, ngừng sử dụng danh mục đã có liên kết lịch sử. Trang thiết lập chủ trang trại giữ đủ 12 liên kết, 3 liên kết kỹ thuật đặt trong accordion cuối trang.
4. Tìm kiếm tự cập nhật sau 350 ms, bộ lọc tự chạy khi thay đổi. Cơ chế lọc/phân trang/xuất CSV và URL truy vấn được giữ.

## Kiểm thử
- Django check: 0 vấn đề; makemigrations --check --dry-run: không có migration thiếu.
- 196/196 test Django đạt (178 test V4 + 18 test V5).
- SQLite: migration 0005 chạy thành công cả DB mới và DB V4; integrity_check = ok; foreign_key_check không lỗi.
- Server thử nghiệm cục bộ khởi động; GET /accounts/login/ trả HTTP 200.
- Chromium: kết xuất HTML thực tế từ Django, kiểm tra combobox, chọn nhanh, gợi ý mã, modal mở/đóng, checkbox, accordion, lọc mô phỏng và responsive 390px. Không có lỗi JS trong bài kiểm thử này. Môi trường chặn trình duyệt kết nối trực tiếp localhost (ERR_BLOCKED_BY_ADMINISTRATOR); chưa kiểm thử E2E trình duyệt qua server thật. Backend được kiểm tra độc lập bằng Django Client.
- Chưa deploy lên máy chủ/website đang hoạt động. Không thay đổi máy tính người dùng.

## Khởi chạy Windows PowerShell
Mở thư mục `Farm360` chứa `manage.py`. Python 3.13 đang có trên máy dùng `python`, không dùng `py`.

```powershell
python -m venv .venv
if ($LASTEXITCODE -ne 0) { throw 'Không tạo được môi trường Python' }
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Cài thư viện thất bại' }
if (!(Test-Path .env)) { Copy-Item .env.example .env }
& .\.venv\Scripts\python.exe manage.py migrate
if ($LASTEXITCODE -ne 0) { throw 'Migration thất bại' }
& .\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Truy cập http://127.0.0.1:8000/. Có thể chạy `manage.py seed_demo` trên database thử nghiệm riêng nếu cần, không bắt buộc. Sao lưu database đang sử dụng trước khi thay code nếu đã nhập thêm dữ liệu sau V4; không ghi đè database đang dùng bằng bản đóng gói nếu cần giữ dữ liệu mới.
