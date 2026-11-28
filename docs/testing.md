# Kiểm thử Farm360

Cập nhật **24/11/2026**. Môi trường: Windows, Python 3.14.7, Django 5.2, SQLite; trình duyệt Edge/Chromium cài sẵn. Chỉ dùng dữ liệu thử. Các kết quả sau không chứng nhận hạ tầng production.

## Kết quả đã chạy

| Kiểm tra | Kết quả |
|---|---|
| `manage.py check` | Không phát hiện lỗi |
| `makemigrations --check --dry-run` | Không có thay đổi model chưa có migration |
| `manage.py test farm.tests` | **140 tests đạt**, 11,041 giây |
| Giao diện ứng dụng | **25 lượt kiểm tra đạt**: 5 trang × 5 chiều rộng, không tràn ngang |
| Đăng nhập và logo mới | 5 chiều rộng đều hiển thị ảnh/slogan, không tràn ngang |
| Luồng nghiệp vụ trên trình duyệt | Nhân viên gửi hao hụt → Manager xác nhận → Owner đảo phiếu; CSV tải thành công |
| Menu/lọc mobile | Mở/đóng, phím Escape và tìm kiếm theo mã lứa hoạt động |
| JavaScript | Không có lỗi `pageerror` trong kịch bản |
| Sao lưu/khôi phục | Tạo archive và phục hồi bản sao đạt checksum, toàn vẹn, FK, sổ đàn, tồn kho, cấp phát |
| Tải đọc đồng thời | 30 luồng, 120 GET có đăng nhập; tất cả HTTP 200; P95 **1,652 giây**, lớn nhất 2,3781 giây |

Một cảnh báo Django trong bài kiểm thử backup báo rằng override `DATABASES` có thể gây hành vi bất ngờ. Bài thử dùng tệp SQLite riêng và kiểm tra command backup; cả bài thử và lần sao lưu/khôi phục dữ liệu local thực đều đạt. Không có test bị bỏ qua hoặc thất bại trong lần chạy cuối.

## Chạy lại

Từ thư mục dự án, sau khi cài dependency:

```powershell
& .\.venv\Scripts\python.exe manage.py check
& .\.venv\Scripts\python.exe manage.py test farm.tests --verbosity 1
& .\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
```

Django tạo database kiểm thử riêng. Fixture không phải tài khoản production. [Bộ tests](../farm/tests/) gồm model, quyền, service, HTTP, báo cáo và backup.

Kiểm thử trình duyệt cần server local và dữ liệu tạo bằng `seed_demo`. Script sử dụng trình duyệt Edge trong một profile tạm, tạo một phiếu hao hụt thử rồi đảo lại để giữ số lượng. Lịch sử các phiếu thử được giữ lại. Không chạy script trên dữ liệu sản xuất.

```powershell
& .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
$env:FARM360_DEMO_PASSWORD = 'mat-khau-duoc-in-khi-seed'
& .\.venv\Scripts\python.exe scripts/browser_check.py
& .\.venv\Scripts\python.exe scripts/load_smoke.py
```

Có thể đặt `BROWSER_EXECUTABLE` tới trình duyệt tương thích Chromium đã cài. `FARM360_URL` mặc định là `http://127.0.0.1:8000`.

## Nghiệp vụ đã đối chiếu

- Tài khoản: đăng ký tạo cơ sở, đăng nhập/đăng xuất, đổi/khôi phục mật khẩu, hồ sơ và tạo nhân sự.
- Quyền backend: ID trực tiếp, khóa ngoại giả mạo, nhiều cơ sở, khu cha/con, phạm vi Manager/Employee, thu chi và export bị chặn khi thiếu quyền.
- Đàn/cá thể: số nguyên không âm, cá thể không cộng hai lần, nhập/xuất/hao hụt, chuyển nguyên tử, đóng lứa, rollback khi sai đối tượng.
- Phê duyệt: phiếu chưa duyệt không đổi số chính thức; duyệt lại không tác động lần hai; từ chối/bổ sung, điều chỉnh có lý do và giữ bản gốc.
- Kho/chăm sóc: bình quân giá vốn, cấp phát khác tiêu thụ, không giảm kho hai lần, không dùng vượt lượng cấp, kiểm kê lưu số hệ thống và phát hiện tồn thay đổi.
- Tài chính: kiểm tra lượng × giá, nguồn mua/bán, chống ghi tiền trùng, tách dòng tiền mua dự trữ khỏi chi phí vật tư dùng.
- Biểu mẫu: kiểu số/ngày/lựa chọn, trường bắt buộc, phạm vi loài, giữ dữ liệu đã ẩn và lịch sử cấu hình.
- Báo cáo: số đã xác nhận, giao dịch chuyển đến phạm vi được xem, ngày đảo phiếu, số lượng ban đầu chỉ xuất hiện từ ngày bắt đầu lứa; CSV có BOM và chống công thức.
- Sự cố: tải ảnh PNG, chuyển JPEG, hiển thị trong chi tiết; đăng xuất hoặc đổi sang khu khác không lấy được ảnh.
- Phiên đăng nhập: GET lặp lại không tạo thao tác ghi database không cần thiết; thời hạn không hoạt động 25–30 phút.

## Responsive và nhận diện

Đã kiểm tra tại **360, 390, 768, 1024, 1440 px** cho dashboard, danh sách đàn, form hao hụt, báo cáo, form nhân sự và đăng nhập. Bảng chuyển thành các dòng có nhãn trên điện thoại; input tối thiểu 16 px, thao tác chính khoảng 44 px; menu có focus, Escape và vùng nền đóng menu.

Bằng chứng: [kết quả layout và luồng](./browser-results.json), [ảnh desktop](./screenshots/dashboard-desktop.png), [dashboard 390 px](./screenshots/dashboard-390.png), [đăng nhập với logo mới](./screenshots/login-1440.png), [đăng nhập mobile](./screenshots/login-360.png), [nhân viên gửi hao hụt](./screenshots/employee-loss-mobile.png).

Logo được dùng từ tệp người dùng cung cấp, giữ nguyên ảnh nguồn. Slogan chính thức: **Farm360 – Trọn trang trại, gọn trong tay.**

## Hiệu năng và khôi phục

[Smoke test tải đọc](./load-results.json) dùng 30 luồng HTTP, 120 GET dashboard/danh sách/báo cáo, dữ liệu demo nhỏ và Django development server. P95 ban đầu khoảng 3,89 giây. Sau khi tránh ghi phiên ở mọi GET và chỉ gia hạn theo nhịp 5 phút, P95 đạt 1,652 giây. Đây là phép thử đọc đồng thời, chưa đại diện 30 nhân viên nhập liệu/phê duyệt cùng lúc hoặc SLA trên mạng thật.

Đã chạy `backup_database`, rồi `verify_backup` trên archive mới ngày 24/11/2026. Công cụ phục hồi vào bản sao độc lập, không ghi đè database đang chạy; đối chiếu checksum, khóa ngoại, số đàn, tồn kho và lượng dùng từ cấp phát đều đạt. Chưa cài lịch sao lưu tự động, lưu ngoài máy hoặc đo RPO/RTO vận hành. Hướng dẫn tại [triển khai](./deployment.md).

## Những kiểm chứng còn lại

- PostgreSQL thực, khóa hàng và các phê duyệt tranh chấp đồng thời.
- Dữ liệu hàng chục nghìn giao dịch; P95 thao tác ghi, báo cáo tháng/năm theo quy mô mục tiêu.
- Firefox/Safari, điện thoại Android/iOS thật, bàn phím ảo và mạng yếu.
- Khảo sát mục tiêu 80% người dùng hoàn thành tác vụ; đánh giá tiếp cận bằng trình đọc màn hình.
- SMTP gửi thư thật, HTTPS/reverse proxy, kiểm thử bảo mật chuyên sâu, vận hành liên tục và sao lưu ngoài máy.

Các FR P2/P3 chưa hoàn thiện được ghi rõ tại [ma trận yêu cầu](./requirements.md), không trình bày trên giao diện như module đã hoạt động.