# Triển khai và khôi phục Farm360

## Kiến trúc

Farm360 là ứng dụng Django chạy trên máy chủ Python, dùng PostgreSQL cho môi trường triển khai. Django Templates render HTML tại máy chủ; các nghiệp vụ, validation, xác nhận và phân quyền nằm ở Python. Không cần Node hoặc một dịch vụ frontend riêng.

- Máy chủ ứng dụng: Waitress trên Windows hoặc nền tảng hỗ trợ WSGI.
- Reverse proxy: Caddy/Nginx/IIS có HTTPS, phục vụ static đã collect; chuyển yêu cầu nghiệp vụ đến WSGI.
- Database: PostgreSQL với tài khoản riêng của ứng dụng và bản sao lưu độc lập.
- Media: đĩa bền vững, không nằm trong thư mục tạm của nền tảng. Ảnh sự cố phải đi qua view kiểm tra quyền; không công khai thư mục media bằng reverse proxy.
- Thư điện tử: SMTP cho đặt lại mật khẩu. Backend console chỉ dành cho local/kiểm thử.

Cloudflare Pages không trực tiếp vận hành Django WSGI. Có thể dùng DNS/proxy Cloudflare phía trước máy chủ Python; phải giữ backend, PostgreSQL, static và media trên hạ tầng có lưu trữ phù hợp.

## Chuẩn bị cấu hình

Dùng [mẫu cấu hình](../.env.example), tạo `.env` riêng trên máy chủ và không đưa mật khẩu/secret vào Git.

```dotenv
DEBUG=false
SECRET_KEY=<chuỗi ngẫu nhiên riêng tối thiểu 50 ký tự>
ALLOWED_HOSTS=farm.example.vn
CSRF_TRUSTED_ORIGINS=https://farm.example.vn
# Chỉ bật nếu reverse proxy loại bỏ và tự đặt X-Forwarded-Proto.
TRUST_PROXY_HEADERS=true
DATABASE_URL=postgresql://farm360:<mật-khẩu-đã-URL-encode>@db.example.vn:5432/farm360
DB_SSLMODE=require
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.example.vn
EMAIL_PORT=587
EMAIL_USE_TLS=true
EMAIL_HOST_USER=<tài khoản SMTP>
EMAIL_HOST_PASSWORD=<mật khẩu SMTP>
DEFAULT_FROM_EMAIL=Farm360 <noreply@farm.example.vn>
```

Phải cấu hình HTTPS và chuyển tiếp scheme chính xác khi dùng reverse proxy. Chỉ tin `X-Forwarded-Proto` khi proxy loại bỏ header từ client và tự đặt header đó; không mở cổng WSGI công khai. Cấu hình Django `SECURE_PROXY_SSL_HEADER` theo hạ tầng và `CSRF_TRUSTED_ORIGINS` khi cần nhiều origin hợp lệ. Nếu thiếu bước này, `SECURE_SSL_REDIRECT` có thể tạo vòng lặp qua proxy.

Kiểm tra file cấu hình đang dùng trước khi triển khai; không thay các domain ví dụ bằng wildcard. Dịch vụ dùng tài khoản hệ điều hành riêng với quyền truy cập tối thiểu.

## Các lệnh triển khai PowerShell

Từ thư mục dự án, sau khi cài Python 3.12 trở lên:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py collectstatic --noinput
.\.venv\Scripts\python.exe manage.py check --deploy
.\.venv\Scripts\waitress-serve.exe --listen=127.0.0.1:8000 config.wsgi:application
```

Chạy Waitress dưới Windows Service hoặc trình quản lý tiến trình để tự khởi động lại. Không dùng Django `runserver` cho môi trường công khai. Reverse proxy phục vụ đường dẫn `/static/` từ thư mục `staticfiles/`; URL ảnh sự cố vẫn chuyển tới Django để kiểm tra phiên và phạm vi người dùng.

Đăng ký tài khoản Owner đầu tiên qua giao diện. Không chạy seed demo trên database sản xuất có dữ liệu thực. Khi cập nhật phiên bản, tạo bản sao lưu, chạy kiểm thử trên staging, áp dụng migration và kiểm tra đăng nhập/đọc/ghi/phê duyệt bằng tài khoản kiểm thử trong cơ sở riêng.

## Chính sách sao lưu

Mục tiêu nguồn NFR-LT: ít nhất một lần/ngày, RPO không quá 24 giờ, RTO không quá 8 giờ, diễn tập khôi phục tối thiểu mỗi quý. Các giá trị này là mục tiêu vận hành; hướng dẫn không chứng minh chúng đã đạt.

Sao lưu database và media trong cùng cửa sổ thời gian nhất quán. Lưu bản sao ngoài ổ đang chạy ứng dụng; mã hóa và giới hạn truy cập theo tài khoản vận hành. Không cho nhân viên tải bản dump toàn hệ thống từ giao diện, vì nó có thể chứa dữ liệu nhiều trang trại.

PostgreSQL dùng công cụ chính thức và mật khẩu qua `.pgpass`/kho bí mật, tránh đưa mật khẩu vào dòng lệnh:

```powershell
pg_dump --format=custom --file=D:\Farm360Backups\farm360-YYYY-MM-DD.dump --host=<db-host> --username=farm360 --dbname=farm360
```

Lập lịch hằng ngày bằng Windows Task Scheduler, dùng tài khoản chuyên trách. Theo dõi mã thoát và cảnh báo khi thất bại; giữ ít nhất 7 bản ngày, 4 bản tuần, 12 bản tháng tùy dung lượng/chính sách. Hồ sơ chăn nuôi cần giữ tối thiểu một năm sau kết thúc chu kỳ trong phạm vi quy định được báo cáo dẫn chiếu.

Với SQLite local, dùng lệnh sao lưu được cung cấp trong dự án hoặc SQLite backup API; không sao chép tùy tiện tệp đang có ghi giao dịch. Bản sao local trên cùng đĩa không đáp ứng yêu cầu vị trí độc lập.

## Diễn tập khôi phục

1. Chọn bản sao và kiểm tra checksum, thời điểm, kết quả tác vụ sao lưu, phiên bản mã nguồn/migration.
2. Tạo database khôi phục mới, không ghi đè database đang hoạt động; dừng ghi nếu thực hiện chuyển đổi dịch vụ thật.
3. Phục hồi PostgreSQL bằng `pg_restore --dbname=<database-moi> --no-owner <backup.dump>`, phục hồi media và cấu hình riêng.
4. Chạy migration cần thiết trên bản khôi phục, `manage.py check`, kiểm thử đăng nhập và phạm vi các vai trò.
5. Đối chiếu số đàn, tồn kho, tổng thu chi, số giao dịch, liên kết phiếu cấp phát/tiêu thụ, nhật ký duyệt và ảnh. Kiểm tra giao dịch mới nhất trước sao lưu.
6. Ghi thời điểm bắt đầu/kết thúc và độ trễ dữ liệu để đánh giá RTO/RPO. Chỉ chuyển lưu lượng sau khi kiểm tra đạt.
7. Giữ database cũ ở chế độ chỉ đọc theo chính sách đến khi hoàn tất đối chiếu; lưu biên bản diễn tập.

## Giới hạn cần kiểm chứng

SQLite local không thay thế kiểm thử cạnh tranh trên PostgreSQL. Cần thử tối thiểu 30 người dùng đồng thời, dữ liệu hàng chục nghìn giao dịch và các lần phê duyệt tranh chấp trên hạ tầng triển khai. Các chỉ tiêu 95% trang dưới 3 giây, ghi dưới 2 giây và báo cáo dưới 10 giây chưa được suy ra từ kiểm thử đơn vị.

## Lệnh backup và kiểm tra SQLite local

```powershell
& .\.venv\Scripts\python.exe manage.py backup_database --output backups
& .\.venv\Scripts\python.exe manage.py verify_backup backups\farm360-THOI-GIAN.zip
# Tùy chọn lưu database khôi phục tại một đường dẫn chưa tồn tại:
& .\.venv\Scripts\python.exe manage.py verify_backup backups\farm360-THOI-GIAN.zip --destination backups\restored.sqlite3
```

Archive chứa database, media và SHA-256 manifest. Database được snapshot bằng SQLite backup API; media được đọc sau snapshot. Khi cần bộ phục hồi database/media đúng cùng thời điểm, tạm dừng thao tác ghi trong cửa sổ sao lưu. Không dùng `Copy-Item` để sao chép database đang có giao dịch ghi.

Lệnh kiểm tra đối chiếu sổ giao dịch đã xác nhận với số đàn/tồn kho, kiểm tra cấp phát/tiêu thụ, checksum, toàn vẹn và khóa ngoại. Muốn chuyển ứng dụng sang bản phục hồi: dừng server, giữ bản hiện tại, kiểm tra tệp mới, cấu hình `SQLITE_PATH` và media đã phục hồi, rồi mở lại. Archive không bao gồm secret/SMTP/cấu hình máy chủ; lưu chúng theo chính sách riêng. Tệp media phải luôn được phục vụ qua view kiểm tra quyền.

Kết quả local ngày 24/11/2026 tại [kiểm thử](./testing.md). Phiên đăng nhập được gia hạn tối đa mỗi 5 phút; hết hạn sau 25–30 phút không hoạt động, giảm ghi phiên trong tải đọc.