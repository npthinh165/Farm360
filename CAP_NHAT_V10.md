# Farm360 V10 — Sửa nghiệp vụ và kiểm thử hồi quy

## 1. Các thay đổi

- Điều hướng: thêm trang trại quay lại Thiết lập; thêm chuồng/ao từ Vật nuôi quay về Vật nuôi. Không dùng lịch sử trình duyệt để quay lại biểu mẫu đã lưu.
- Biểu mẫu: hiển thị đầy đủ trường ẩn, CSRF và mã chống gửi lặp; lỗi validation được hiển thị. Sửa nhóm checkbox nhiều lựa chọn cho phân công khu vực và công việc.
- Đàn/lứa: sửa ngày bắt đầu trong giới hạn lịch sử nghiệp vụ (không được sau giao dịch, nhật ký, sự cố hoặc nhiệm vụ đã ghi nhận). Số lượng đã phát sinh giao dịch vẫn được quản lý qua sổ nghiệp vụ.
- Giao việc: chọn nhiều chủ trang trại, quản lý và nhân viên đang hoạt động trong phạm vi được cấp; nhập tên mới mỗi dòng để tạo hồ sơ nhân viên không có tài khoản. Chủ trang trại giao việc cho người chưa có phạm vi chuồng sẽ bổ sung phạm vi này, có hướng dẫn trên form.
- Chăm sóc: không yêu cầu chọn phiếu cấp phát. Chọn vật tư đang có, hiển thị tồn kho và đơn vị từ dữ liệu thực, nhập lượng sử dụng. Khi duyệt, trừ kho và tạo nhật ký một lần trong cùng giao dịch. Người có quyền duyệt có thể duyệt ngay; người khác gửi duyệt. Giữ timestamp của nhật ký. Không sửa trực tiếp số lượng của nhật ký đã hạch toán; dùng xóa/hoàn nguyên rồi ghi nhận lại.
- Thu chi, chuyển chuồng, kho: sửa trường ẩn chống gửi lặp, so sánh dữ liệu khi gửi lại phiếu và kiểm kê; không buộc nhập lại tồn kho hiện tại. Kiểm kê vẫn yêu cầu số lượng đếm thực tế. Bảo toàn các giao dịch đã ghi sổ.
- Lương: tổng thực nhận mới làm tròn lên đến đồng, hiển thị phân cách hàng nghìn bằng dấu chấm; số ngày công/giờ tăng ca giữ phần lẻ có ý nghĩa. Không tự tính lại bảng lương đã trả.
- Xóa: thêm quyền `delete_records` cho quản lý; chủ trang trại có quyền, nhân viên không được xóa theo mặc định. Xóa bản ghi không có ràng buộc; bản ghi có lịch sử lưu trữ/ngừng hoạt động nếu đáp ứng điều kiện. Phiếu chưa duyệt được hủy, phiếu đã duyệt đảo giao dịch và các khoản thu chi liên kết trong một giao dịch; chặn nếu số dư hoặc quyền không hợp lệ. Bảng lương chưa trả và chấm công của kỳ chưa trả có thể xóa. Không xóa riêng khoản lương đã trả, phiếu điều chỉnh hoặc khoản thu chi tự sinh; xử lý ở nghiệp vụ nguồn. Không xóa cả trang trại hay chủ sở hữu trong V10. Danh mục đã có dữ liệu và đàn đang nuôi phải xử lý ràng buộc trước khi xóa.

## 2. File thay đổi

| File | Nội dung |
|---|---|
| farm/forms.py | Ngày đàn, form chăm sóc, nhóm checkbox và phân quyền xóa |
| farm/models.py | Thời gian chăm sóc trong giao dịch, trạng thái lưu trữ đàn và công việc |
| farm/migrations/0013_v10_care_timestamp.py, 0014_v10_archives.py | Migration thêm trường, không xóa dữ liệu cũ |
| farm/services.py | Lưu, duyệt, chống gửi lặp, hoàn nguyên giao dịch, nhật ký và kho |
| farm/views.py | Điều hướng, xử lý chăm sóc và xóa theo quyền |
| farm/tasks.py | Giao việc nhiều người, tạo hồ sơ, lưu trữ công việc |
| farm/permissions.py, farm/urls.py | Quyền xóa và endpoint POST |
| farm/payroll.py, farm/templatetags/farm_numbers.py | Làm tròn lương, hiển thị số, xóa kỳ chưa thanh toán |
| farm/livestock_ui.py, farm/screens.py, farm/ui.py | Nút xóa, dữ liệu lưu trữ, thông tin tồn kho |
| templates/farm/form.html, templates/partials/field.html | Trường ẩn, thông báo lỗi, checkbox |
| templates/farm/detail.html, templates/farm/livestock.html, templates/farm/payroll.html | Nút xóa, nhãn và định dạng |
| static/farm/app.js | Hiện tồn kho và đơn vị theo vật tư, bỏ logic chọn phiếu cấp phát |
| farm/tests/test_ux_v10.py | 10 kiểm thử hồi quy mới |
| db.sqlite3 | Áp dụng hai migration mới; giữ nguyên các giá trị cũ |

## 3. Kiểm thử và phạm vi

- Bộ 228 test kế thừa chạy đạt hai lần trong quá trình sửa; 10 test hồi quy V10 chạy đạt riêng hai lần. Kết quả lần chạy toàn bộ cuối cùng: 238/238 đạt, chi tiết ở `docs/qa-v10-tests.txt`.
- Test mới: back links, CSRF và các trường ẩn từ HTML thực, lưu và gửi duyệt phiếu nháp, ngày đàn, chọn chủ/quản lý và thêm nhân viên, trừ kho và timestamp, nhân viên gửi duyệt, đảo giao dịch kho và thu chi, quyền xóa đàn/biểu mẫu, xóa lương/chấm công chưa thanh toán.
- Django check không lỗi; makemigrations --check không phát hiện migration thiếu. So sánh 33 bảng trước/sau migration (toàn bộ cột cũ, trừ bảng quản lý migration và sqlite_sequence): không khác biệt. SQLite integrity_check ok; foreign_key_check rỗng.
- Server thử nghiệm SQLite phản hồi HTTP. 44 lần kết xuất màn hình desktop/mobile trên Chromium với HTML thực và CSS/JS cục bộ, không lỗi page error ghi nhận. 6 payload lấy từ thao tác trên HTML trình duyệt được gửi bằng HTTP thực, đều trả 302. Xem `docs/qa-v10-browser.json`.
- Giới hạn: Chromium bị chặn truy cập localhost trực tiếp; kiểm thử browser này không phải E2E đầy đủ. Không kiểm thử tải đồng thời/PostgreSQL production. Chưa triển khai production. Không cam kết không còn lỗi. Dữ liệu thử riêng không được đóng gói.
- Giữ nguyên file template/JS riêng của sơ đồ trang trại. Không đổi màu sắc tổng thể.

## 4. Chạy trên Windows

Sao lưu database đang dùng trước khi thay mã nguồn. Nếu có dữ liệu mới hơn bản ZIP, giữ database mới nhất và chạy migration. Không cần seed_demo.

```powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Loi cai thu vien' }
if (!(Test-Path .env)) { Copy-Item .env.example .env }
& .\.venv\Scripts\python.exe manage.py migrate
if ($LASTEXITCODE -ne 0) { throw 'Loi migration' }
& .\.venv\Scripts\python.exe manage.py check
if ($LASTEXITCODE -ne 0) { throw 'Loi kiem tra he thong' }
& .\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```
