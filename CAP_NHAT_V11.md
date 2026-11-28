# Farm360 V11 – Bàn giao và báo cáo QA

## 1. Phạm vi nâng cấp
- Xuất bán có hai phương thức: số lượng tính tiền × đơn giá, hoặc tổng tiền chốt trực tiếp. Số con giảm đàn là trường riêng; có thể ước tính hoặc chọn toàn bộ đàn. Bán khoán không bắt nhập đơn giá, doanh thu giữ đúng tổng tiền đã chốt.
- Danh sách đàn đang nuôi không chứa đàn đã xuất bán hết. Tab Đàn đã kết thúc (`/batches/?tab=history`) hỗ trợ tìm kiếm, lọc chuồng, loài, thời gian bán cuối/kết thúc và xuất Excel theo bộ lọc. Chi tiết có nhật ký chăm sóc, công việc, sự cố, biến động đàn/kho, thu chi theo quyền. Không xóa dữ liệu lịch sử; nếu đảo phiếu bán hợp lệ và số dư dương, đàn trở lại danh sách đang nuôi (trừ đàn đã kết thúc chính thức hoặc lưu trữ riêng). Đàn mới số lượng 0 chưa từng bán không bị tự động đưa vào lịch sử.
- Phân biệt chi phí sản xuất trực tiếp đã ghi nhận, vật tư thực tế tiêu hao và dòng tiền thu chi; không tự phân bổ chi phí dùng chung hoặc khẳng định lợi nhuận toàn vòng đời khi chưa ghi đủ dữ liệu.
- Giữ các phân hệ V10; template và JavaScript riêng của sơ đồ không thay đổi.

## 2. Database bàn giao
Database SQLite sạch, tạo bằng migration và lệnh seed_demo V11, chỉ có dữ liệu hư cấu của trang trại An Nhiên. Không có tài khoản thật từ V10; không ghi đè database thật bằng database demo. Dữ liệu kiểm thử thay đổi được thực hiện trên bản sao và không đưa vào file giao.

Mật khẩu chung: `Farm360Demo!2026` (phân biệt hoa thường). Chỉ dùng local.

| Tên đăng nhập | Vai trò / phạm vi |
|---|---|
| demo_owner | Chủ trang trại, toàn quyền |
| demo_manager | Quản lý có quyền duyệt đàn, kho; tài chính, nhân sự/chấm công/lương theo quyền, xuất Excel |
| demo_manager_basic | Quản lý chưa có quyền duyệt, khu gà/kho |
| demo_employee | Nhân viên chăm sóc gà/kho |
| demo_employee2 | Nhân viên chăm sóc cá/dê/kho |

Có thêm hồ sơ nhân viên thời vụ không có tài khoản. 8 khu/chuồng/ao/kho, 8 ghim sơ đồ (không có ảnh nền tải lên), 7 đàn/lứa (5 đang nuôi, 2 đã bán hết), 7 vật tư, 7 công việc, 7 nhật ký, 4 sự cố, 290 bản ghi chấm công, 10 bảng lương (5 đã trả), 57 phiếu nghiệp vụ và tài chính gồm cả các phiếu nháp/chờ duyệt. Các số liệu trên là snapshot demo tại ngày tạo, không phải dữ liệu thật.

| Đàn đang nuôi | Số con |
|---|---:|
| Gà A1 | 22.375 |
| Gà A2 | 7.700 |
| Gà chuyển sang A4 | 2.500 |
| Cá B1 | 44.780 |
| Dê C1 | 180 |

Hai đàn lịch sử: gà A3 bán 13.250 kg × 57.000 đ = 755.250.000 đ, giảm 6.260 con; cá B2 bán khoán 358.000.000 đ, giảm 11.900 con. Tồn cám gà 49.750 kg, thức ăn cá 21.600 kg, thuốc 196 chai, vitamin 145 lọ, bao 1.177 bao, trấu 28 tấn, cỏ khô 3.940 kg. Tổng thu đã duyệt 1.163.650.000 đ, tổng chi đã duyệt 1.188.121.386 đ (toàn bộ dữ liệu, không áp bộ lọc thời gian). Chênh lệch dòng tiền không đồng nghĩa lợi nhuận.

## 3. Chạy ứng dụng và kiểm thử lại
Mở thư mục chứa manage.py. Xem README.md để chạy bằng PowerShell. Không cần seed lại; seed_demo chạy lại không ghi đè dữ liệu hoặc mật khẩu đã tồn tại. Để nâng cấp dữ liệu thật: sao lưu DB V10 riêng, trỏ biến SQLITE_PATH tới bản sao rồi migrate. Migration 0015 đã thử thành công trên bản sao V10.

- `python manage.py test --noinput`: 243/243 test đạt, gồm 238 kế thừa và 5 test V11 dùng chính seed_demo.
- `python -m pip install -r requirements-dev.txt` rồi `python scripts/qa_demo_v11.py`: 204 lượt kiểm tra HTTP trên bản sao database bàn giao (179 GET, 25 POST, chưa kể POST đăng nhập), kiểm thử 5 tài khoản; xác nhận 403/404 đúng kỳ vọng; đọc các token CSRF/idempotency từ HTML, tạo/sửa/xóa chuồng, đàn, sự cố; hai phương thức xuất bán; quản lý không quyền duyệt; đảo bán/nhập kho; chăm sóc; trả lương; xuất Excel; đối chiếu mọi số dư đàn và kho với sổ giao dịch, kiểm tra thu liên kết và khóa ngoại. Kịch bản dùng bản sao tạm, không thay đổi DB giao.
- Django check và makemigrations --check --dry-run: không lỗi, không thiếu migration. SQLite integrity_check = ok, foreign_key_check không có bản ghi lỗi.
- Chromium: kết xuất 15 trang ở 1440px và 390px (30 màn hình), không thấy lỗi JS hoặc tràn ngang toàn trang. Bấm lựa chọn hai phương thức bán, nhập dữ liệu, kiểm tra preview tổng tiền, ẩn/hiện trường và FormData, checkValidity trên cả hai kích thước: đạt. Chạy trên HTML Django kết xuất với CSS/JS nội tuyến vì Chromium chặn localhost (ERR_BLOCKED_BY_ADMINISTRATOR). HTTP thật được kiểm tra riêng; đây chưa phải E2E trình duyệt nối server. Không khẳng định tất cả lỗi đã được loại bỏ. Chưa kiểm thử production, PostgreSQL, đồng thời hoặc Windows thực tế.
- Nhật ký: docs/qa-v11-tests.txt, docs/qa-v11-http.json, docs/qa-v11-render.json.

## 4. Lỗi phát hiện và sửa
1. Form và dịch vụ duyệt bán theo đơn giá bắt buộc giá, có nguy cơ ghi đè tổng bán khoán: thêm trường sale_method, validation theo phương thức, đồng bộ tạo khoản thu và chống ghi trùng.
2. Bán hết đàn vẫn xuất hiện trong bảng điều hành: phân loại theo số dư và phiếu bán có hiệu lực. Giữ lịch sử và xử lý đảo phiếu.
3. Test mới phát hiện đàn đã bán hết vẫn xuất hiện trong bộ lọc đàn đang nuôi: sửa queryset lọc và các lựa chọn form nghiệp vụ; chạy lại bộ test, đạt.
4. Danh sách và Excel cần thống nhất bộ lọc lịch sử, chi tiết cần quay lại lịch sử và ẩn thao tác vận hành đối với đàn đã kết thúc: sửa các view, template, export và quyền hiển thị tài chính.
5. Kịch bản Chromium ban đầu dùng locator bấm input radio bị lớp nhãn che; đổi kịch bản sang thao tác bấm nhãn như người dùng thật. Không phải lỗi backend. Chạy lại kiểm tra UI đạt.

## 5. File chính thay đổi
- farm/models.py, farm/forms.py, farm/services.py, farm/migrations/0015_v11_sale_method.py: lưu, validate và duyệt hai phương thức tính tiền, khoản thu liên kết.
- farm/batch_history.py, farm/views.py, farm/screens.py, farm/livestock_ui.py, farm/exports.py, farm/ui.py, farm/tasks.py: phân loại vòng đời, hiển thị, lọc, xuất và điều hướng.
- templates/partials/field.html, templates/partials/filters.html, templates/farm/livestock.html, static/farm/app.js, static/farm/app.css: biểu mẫu, tab lịch sử, preview tổng tiền.
- farm/management/commands/seed_demo.py, db.sqlite3: demo mới.
- farm/tests/test_ux_v11.py, scripts/qa_demo_v11.py, requirements-dev.txt, docs/qa-v11-*, README.md: kiểm thử và hướng dẫn.
