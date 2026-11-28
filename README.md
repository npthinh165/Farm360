# Farm360 V13.2

**Cập nhật V13.2:** xem [CAP_NHAT_V13_2.md](CAP_NHAT_V13_2.md) để nâng cấp và kiểm tra các cải tiến giao diện, tên Excel. Hướng dẫn triển khai V13.1 vẫn áp dụng.

> **Triển khai Cloudflare Workers & Pages + Django trên PythonAnywhere:** đọc [HUONG_DAN_V13_1.md](HUONG_DAN_V13_1.md) trước khi upload. Bản này giữ nguyên nghiệp vụ V11.1, không phải bản port V13 Preview. Workers phục vụ static và proxy; Django và DB chạy ngoài Cloudflare.


**Farm360 – Trọn trang trại, gọn trong tay.**

Ứng dụng quản lý trang trại bằng **Python/Django**, giao diện tiếng Việt, dữ liệu lưu trong SQLite khi chạy local và cấu hình PostgreSQL cho triển khai. Đây là ứng dụng có nghiệp vụ và cơ sở dữ liệu thực; dữ liệu mẫu được ghi rõ là dữ liệu thử.

## Chạy trên Windows / VS Code – V11

Bản ZIP chứa **database SQLite demo sạch, đã migration và nạp dữ liệu**, không cần seed lại. Dùng Python 3.12 trở lên (đã kiểm thử tại đây với Python 3.13.5, Django 5.2.19). Mở thư mục có `manage.py` rồi chạy trong PowerShell:

```powershell
python -m venv .venv
if ($LASTEXITCODE -ne 0) { throw 'Loi tao moi truong Python' }
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Loi cai thu vien' }
if (!(Test-Path .env)) { Copy-Item .env.example .env }
& .\.venv\Scripts\python.exe manage.py migrate
if ($LASTEXITCODE -ne 0) { throw 'Loi migration' }
& .\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Mở <http://127.0.0.1:8000>. Chọn đăng nhập bằng tài khoản. Tất cả tài khoản dưới đây có mật khẩu `Farm360Demo!2026`.

| Tài khoản | Vai trò | Phạm vi |
|---|---|---|
| demo_owner | Chủ trang trại | Toàn bộ |
| demo_manager | Quản lý được cấp quyền duyệt | Toàn bộ chuồng, kho, duyệt đàn/kho, tài chính, lương, xuất Excel |
| demo_manager_basic | Quản lý chưa có quyền duyệt | Chuồng gà và kho, gửi duyệt |
| demo_employee | Nhân viên | Chuồng gà và kho, chăm sóc, gửi duyệt |
| demo_employee2 | Nhân viên | Ao cá, chuồng dê và kho |

**Chỉ dùng mật khẩu công khai này cho demo local, không deploy database mẫu lên Internet.** Cơ sở dữ liệu bàn giao chỉ chứa dữ liệu hư cấu, không chứa tài khoản thật từ V10. Muốn tiếp tục dữ liệu thật: sao lưu riêng database V10 và đặt `SQLITE_PATH` trỏ bản sao đó; chạy migration. Không ghi đè database thật bằng file demo.

`python manage.py seed_demo` tạo trang trại demo V11 trên database trống hoặc bổ sung vào database khác nếu không trùng định danh. Lệnh chạy lần nữa không ghi đè dữ liệu/mật khẩu. Dùng `--password` hoặc `FARM360_DEMO_PASSWORD` để đặt mật khẩu mới khi tạo lần đầu.

Nếu quên mật khẩu local, chọn **Quên mật khẩu**. Liên kết khôi phục được in trong terminal server; cấu hình SMTP trong `.env` để gửi email thực.

## Các luồng đã triển khai

- Đăng ký, đăng nhập/đăng xuất bằng POST, hồ sơ, đổi/khôi phục mật khẩu; tạo/chuyển trang trại, phân quyền theo thành viên và khu vực.
- Khu sản xuất phân cấp; danh mục loài/giống; quản lý đàn/lứa (một vật nuôi có thể là một lứa số lượng 1).
- Phiếu nhập, xuất, hao hụt, chuyển một phần hoặc toàn bộ đàn và kết thúc lứa. Bán theo đơn giá hoặc bán khoán; đàn đã bán hết tự xuất hiện tại tab Đàn đã kết thúc. Hồ sơ cá thể cũ giữ trong database phục vụ đối chiếu lịch sử, không có trang thao tác riêng.
- Giao công việc chăm sóc, ghi nhật ký theo người và đàn; chọn vật tư và lượng thực tế sử dụng, khi duyệt tự trừ tồn kho đúng một lần.
- Danh mục vật tư, nhập/xuất/tồn, lô/hạn sử dụng, kiểm đếm và điều chỉnh có xác nhận, kiểm tra số tồn đã thay đổi sau kiểm kê.
- Thu/chi, danh mục, đối tác, hàng hóa, số lượng/đơn giá, liên kết giao dịch nguồn, tách dòng tiền mua dự trữ khỏi chi phí sử dụng vật tư.
- Báo cáo sự cố, ảnh được kiểm tra và mã hóa lại, luồng xử lý; ảnh chỉ tải qua kiểm tra quyền.
- Biểu mẫu tùy chỉnh có văn bản/số/ngày/lựa chọn, đơn vị, bắt buộc, ẩn/hiện; giữ dữ liệu cũ và nhật ký thay đổi. Trường đã tạo giữ mã/kiểu/phạm vi; muốn đổi kiểu thì ẩn trường cũ và tạo trường mới.
- Dashboard từ database, báo cáo biến động/hao hụt/tồn kho/vật tư/thu chi, tìm kiếm, lọc, phân trang và xuất Excel (.xlsx) theo quyền.
- Phiếu nháp/chờ/bổ sung/xác nhận/từ chối/hủy, yêu cầu đảo giao dịch đã xác nhận, lý do và dấu vết. Không xóa giao dịch chính thức.

Tạo loài và khu nuôi trong **Thiết lập** trước khi tạo đàn. Muốn ghi cho ăn: **Chi tiết chuồng/đàn → Cho ăn / Thuốc → chọn vật tư và lượng thực dùng**. Khi duyệt, kho tự giảm và nhật ký được tạo đồng thời.

Muốn chuyển chuồng, chọn nơi đến và đàn nhận nếu có; có thể tự tạo đàn nhận khi duyệt. Đảo giao dịch phải có lý do và xác nhận; nếu có nghiệp vụ phụ thuộc, xử lý phụ thuộc trước.

## Kiến trúc

Django modular monolith: [models](farm/models.py) giữ quan hệ và ràng buộc; [permissions](farm/permissions.py) kiểm tra vai trò/phạm vi; [services](farm/services.py) thực hiện giao dịch và ghi audit; [forms](farm/forms.py) kiểm tra đầu vào; [views](farm/views.py) cung cấp giao diện; [reporting](farm/reporting.py) đối chiếu sổ giao dịch. Templates/CSS/JavaScript nằm tại [templates](templates/) và [static](static/), không phụ thuộc CDN.

`Operation` dùng chung vòng đời phê duyệt cho đàn/kho/tài chính. Hiệu lực được ghi thành biến động có dấu; đảo giao dịch tạo bản ghi mới. PostgreSQL khóa hàng khi cập nhật; SQLite dùng giao dịch `IMMEDIATE` để tuần tự hóa các ghi liên quan. Không dùng localStorage làm database.

Thông tin xác thực Django được băm. CSRF, escape template, ORM, kiểm tra quyền server, session hết hạn sau 25–30 phút không hoạt động, HTTPS/secure cookie khi `DEBUG=false`. Secret local được tạo ngẫu nhiên trong `.local-secret`; production bắt buộc cấu hình riêng. Database, secret, media, bản sao lưu và venv được loại khỏi Git.

## Kiểm thử

```powershell
& .\.venv\Scripts\python.exe manage.py check
& .\.venv\Scripts\python.exe manage.py test farm.tests
& .\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
```

Kiểm thử HTTP trên bản sao database demo đi kèm (không thay đổi dữ liệu nguồn):

```powershell
& .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
& .\.venv\Scripts\python.exe scripts/qa_demo_v11.py
```

Xem [bàn giao và kết quả V11](CAP_NHAT_V11.md), `docs/qa-v11-http.json`, `docs/qa-v11-tests.txt`. Script `browser_check.py` là kiểm thử lịch sử phiên bản cũ, không dùng cho bộ demo V11. Chromium ở môi trường thực hiện bị chặn localhost; kiểm tra kết xuất/JS offline không phải E2E trực tiếp.

## Sao lưu / khôi phục

```powershell
& .\.venv\Scripts\python.exe manage.py backup_database --output backups
& .\.venv\Scripts\python.exe manage.py verify_backup backups\farm360-THOI-GIAN.zip --destination backups\restored.sqlite3
```

Archive chứa snapshot SQLite nhất quán, media và SHA-256 manifest. Lệnh kiểm tra khôi phục vào bản sao riêng, kiểm tra checksum, toàn vẹn, khóa ngoại và đối chiếu số lượng đàn, tồn kho và cấp phát; không ghi đè database đang dùng. Để phục hồi vận hành: dừng server, giữ bản hiện tại, kiểm tra bản sao mới, cấu hình `SQLITE_PATH` đến bản phục hồi, phục hồi media từ archive vào thư mục media riêng đã kiểm tra, rồi khởi động lại. Lịch sao lưu hằng ngày và nơi lưu độc lập phải được cấu hình trên máy/hạ tầng thực; xem [triển khai và khôi phục](docs/deployment.md).

## Phạm vi và giới hạn

Đối chiếu đầy đủ 71 FR và 45 NFR tại [bảng yêu cầu](docs/requirements.md); xem [thiết kế từ ZIP](docs/design.md). Tập trung P1. Chưa triển khai nghiệp vụ P2/P3 chuyên sâu: sinh trưởng/sinh sản/thú y/môi trường riêng, tách/gộp đàn đầy đủ, lịch nhiệm vụ/ca trực, phân bổ chi phí chung, phân tích lãi/lỗ chuyên sâu và 2FA. Các chức năng này không hiển thị như đã hoạt động.

Đã kiểm chứng local SQLite, HTTP thật và kết xuất Chromium offline cho V11. Chưa chứng nhận PostgreSQL thực tế, Firefox/Safari/iOS/Android, 30 người ghi đồng thời trên dữ liệu lớn, khảo sát 80% người dùng, SLA, RPO/RTO hoặc sao lưu ngoài máy. Django cần máy chủ Python và database có lưu trữ bền vững; không triển khai backend này trực tiếp lên Cloudflare Pages.


### Farm360 V8
Chỉ xuất Excel (.xlsx). Lịch sử nhập/xuất/kiểm kê kho nằm tại `/inventory/transactions/`. Hồ sơ nhân sự không cần tài khoản đăng nhập; có thể bổ sung tài khoản sau. Xem `CAP_NHAT_V8.md` trước khi nâng cấp dữ liệu.
