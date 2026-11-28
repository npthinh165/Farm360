# Farm360 V7 — UX, chấm công, bảng lương và xuất dữ liệu

## Nền tảng và dữ liệu
- Sửa trên V6. Không xóa route/module cũ; bổ sung `/people/attendance/`, `/people/payroll/` và các đường dẫn thao tác thuộc hai nhóm này. CSV cũ tiếp tục hoạt động, thêm `?format=xlsx` và `?format=pdf` cho các URL xuất dữ liệu.
- Giữ nguyên từng byte `templates/farm/layout.html`, `static/farm/layout.js` và CSS V6; chỉ nối thêm CSS riêng cho bảng chấm công. Sơ đồ giữ trạng thái V6 (hàng chú thích đã được bỏ theo yêu cầu trước đó). Mã ghim sơ đồ vẫn giữ theo V6.
- Migrations 0006 (tên cá thể, chấm công, bảng lương), 0007 (tổng tiền nhập kho chính xác). Database V6 đi kèm đã được migrate. Các bảng dữ liệu nghiệp vụ cũ và cột cũ không đổi; Django bổ sung content type, permission và migration metadata. Không ghi dữ liệu QA vào DB giao.
- Các mã kỹ thuật ẩn khỏi form và danh sách nghiệp vụ. Mã cũ được giữ trong DB; sinh mã ngầm với form mới, vẫn chấp nhận tham số mã từ client cũ để tương thích. Mã đăng nhập/khôi phục giữ lại vì là thông tin bảo mật. Tên cá thể là trường tùy chọn; nếu chưa có tên hiển thị thì dùng số hồ sơ tự sinh. Mã tham chiếu cũ vẫn lưu trong DB.
- Quay lại sử dụng đường dẫn danh sách gốc; Hủy / modal vẫn giữ URL ngữ cảnh để đóng modal hoặc quay lại form cha. Không dùng history.back().

## Chấm công và lương
- Nhân sự → Chấm công: ngày/tuần/tháng, chọn ô nhân viên, trạng thái, giờ tăng ca, ghi chú. Một bản ghi/người/ngày; không chấm ngày tương lai.
- Nhân sự → Bảng lương: một bản ghi/người/tháng. Ngày công = đủ công 1, nửa công 0,5; nghỉ phép và nghỉ không phép mặc định 0. Nếu nghỉ phép được trả lương, ghi khoản bù ở phụ cấp. Lương tháng được quy đổi theo số công chuẩn nhập trong biểu mẫu (mặc định 26); lương ngày lấy công thực tế × đơn giá. Tiền tăng ca = giờ × đơn giá tăng ca. Tổng thực nhận = lương cơ bản + tăng ca + thưởng + phụ cấp − tạm ứng − khấu trừ. Không lưu số thực nhận âm.
- Chốt trả lương ghi khoản Chi nhân công cùng giao dịch database, chỉ ghi một lần; nếu thực nhận bằng 0, không tạo khoản chi 0 đồng. Sau chốt, bảng lương và chấm công của tháng đó bị khóa. Chưa hỗ trợ luồng mở lại bảng lương đã trả; không cho đảo riêng giao dịch lương để tránh mất đồng bộ. Không bao gồm tự động tính thuế/bảo hiểm hay chuyển tiền ngân hàng.
- Chủ trang trại có toàn quyền; quản lý cần cấp quyền `attendance` hoặc `payroll` tương ứng, chỉ thấy nhân viên có khu vực giao nhau và bảng lương trong khu vực được giao. Trả lương cần thêm quyền tài chính; xuất file cần quyền export. Nhân viên không được truy cập các màn hình quản lý nhân sự/chấm công/lương. Hồ sơ tài khoản cá nhân vẫn hoạt động.

## Liên kết nghiệp vụ
- Form tạo vật tư có số lượng nhập ban đầu, đơn giá hoặc tổng tiền, checkbox tự ghi Thu chi bật sẵn; dùng ledger nhập kho, không ghi số dư trực tiếp. Chống gửi lại cùng token. Tổng tiền thực tế giữ chính xác khi đơn giá bình quân phải làm tròn. Khi nhập đơn giá và tổng cùng lúc, chúng phải khớp nhau.
- Chủ trang trại hoặc người được cấp quyền duyệt có thể duyệt ngay. Với người chưa có quyền duyệt, số liệu chỉ cập nhật sau duyệt. Giữ luồng V5/V6 cho ăn/dùng thuốc, xuất bán, phiếu điều chỉnh và kiểm tra phân quyền theo khu vực. Ghi chi phí nhân công khác có đường tắt tới phiếu chi; không nhập lại chi lương đã thanh toán.
- Combobox, thao tác nhanh modal, lọc bảng tự động, 12 mục Thiết lập, dữ liệu chuẩn khi tạo farm và bảo vệ danh mục có lịch sử được giữ lại. Vật tư mới chỉ tạo trong luồng nhập kho; xuất kho phải dùng vật tư đã tồn tại. Chủ trang trại mới tạo được phân khu gốc; quản lý được cấu hình có thể tạo khu con trong phạm vi được giao.

## Xuất file
- Nút CSV, Excel, PDF; file Excel có tiêu đề trang trại, tên báo cáo, ngày giờ xuất, header xanh, viền, căn cột, định dạng số, dòng tổng, cố định header; PDF A4 ngang, ngắt trang, header lặp. Tồn kho theo đơn vị không cộng kg/lít/con với nhau; chỉ cộng khoản thu/chi đã duyệt trong cột tiền chính thức. Báo cáo tổng hợp có dòng số bản ghi nếu không thể cộng các chỉ tiêu không đồng nhất.
- `openpyxl` và `reportlab` trong requirements.txt. PDF tìm Arial Windows, DejaVu Sans Linux hoặc Arial macOS; có thể cấu hình `FARM360_PDF_FONT` và `FARM360_PDF_FONT_BOLD` trỏ tới font Unicode cục bộ. Không đóng gói font.

## Kiểm thử
- 207/207 Django tests (196 cũ + 11 mới), system check OK, makemigrations --check không có thay đổi, SQLite integrity ok, foreign key check không lỗi.
- Server local trên DB sao chép: đăng nhập và 11 URL nghiệp vụ/xuất file HTTP 200. Đã kiểm tra cấu trúc XLSX và chữ ký PDF bằng test. Chromium bị chặn URL localhost (`ERR_BLOCKED_BY_ADMINISTRATOR`), chưa xác nhận tương tác E2E trong trình duyệt. Kiểm tra JavaScript bằng Node syntax check. Kiểm thử trên SQLite; chưa xác nhận PostgreSQL hay triển khai production.

## Chạy trên Windows PowerShell
Giải nén, mở thư mục chứa manage.py. Nếu đã nhập dữ liệu sau V6, sao lưu `db.sqlite3` của máy và dùng bản mới nhất đó thay DB kèm theo trước khi migrate.

```powershell
python -m venv .venv
if ($LASTEXITCODE -ne 0) { throw 'Loi tao moi truong' }
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Loi cai thu vien' }
if (!(Test-Path .env)) { Copy-Item .env.example .env }
& .\.venv\Scripts\python.exe manage.py migrate
if ($LASTEXITCODE -ne 0) { throw 'Loi migration' }
& .\.venv\Scripts\python.exe manage.py check
if ($LASTEXITCODE -ne 0) { throw 'Loi kiem tra Django' }
& .\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```
