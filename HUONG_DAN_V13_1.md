# Farm360 V13.1 — Full Django + Cloudflare Workers (hybrid)

## Đọc trước khi triển khai

Bản này lấy **V11.1** làm nền, không lấy bản V13 Preview. Toàn bộ template, CSS, JavaScript, URL, model, migration và dịch vụ nghiệp vụ V11.1 được giữ nguyên. Các thay đổi nằm ở lớp triển khai và kiểm thử; lệnh seed demo được bảo vệ thêm trong môi trường cloud.

**Workers & Pages chạy Worker reverse proxy và Static Assets; PythonAnywhere Beginner chạy Django, SQLite, media.** Không dùng Zero Trust, VPS, Docker, D1, R2 hay tên miền trả phí. Đây KHÔNG phải backend Django chạy hoàn toàn bên trong Cloudflare. Cloudflare D1/Durable Objects backend cho Django hiện không hỗ trợ transaction; Farm360 cần atomic/rollback. Không đánh đổi an toàn giao dịch lấy một bản port chưa đủ chức năng.

PythonAnywhere Free: 1 web app, 1 web worker, 512 MiB lưu trữ, ứng dụng có hạn 1 tháng (bấm gia hạn trước khi hết hạn). Không bảo đảm SLA 24/7; thích hợp trình diễn và thử nghiệm. Gói miễn phí có giới hạn kết nối ra ngoài. Email khôi phục cần cấu hình SMTP riêng. Workers Free có giới hạn request/CPU. Chính sách có thể thay đổi. Không có thẻ thanh toán hoặc tài khoản thực tế được dùng trong quá trình tạo file này.

**Chưa deploy thực tế trên tài khoản Cloudflare/PythonAnywhere; chưa chạy Wrangler trên môi trường Cloudflare.** Kiểm thử Node dùng fetch/asset binding giả lập, kiểm thử Django dùng test client, không phải E2E mạng thật.

## A. Chạy local (Windows, VS Code)

Giải nén vào thư mục mới. Mở thư mục `Farm360` có `manage.py` và `wrangler.jsonc`. Không chép đè database trang trại thật. Nếu muốn chạy local, Python 3.13, PowerShell:

```powershell
py -3.13 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe manage.py migrate
& .\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Mở http://127.0.0.1:8000. SQLite demo kèm file ZIP dùng `demo_owner`, `demo_manager`, `demo_manager_basic`, `demo_employee`, `demo_employee2`; mật khẩu local chung `Farm360Demo!2026`. **Mật khẩu này chỉ dành cho demo local.** Không upload db.sqlite3 thật lên GitHub hoặc đưa database demo mật khẩu mặc định ra Internet.

## B. Publish repo GitHub (VS Code)

1. `Ctrl+Shift+G` → Publish to GitHub → Private repository; tên gợi ý `Farm360-V13.1`. Nếu đã có repo, khuyến nghị repo mới để tránh ảnh hưởng V11.1.
2. Kiểm tra `.gitignore` có hiệu lực: không có `.venv`, `.env`, `.local-secret`, `db.sqlite3`, `media`, `backups`, `node_modules`, `.dev.vars`. Nếu repo cũ đã track những file này, `.gitignore` không tự xóa chúng; không dùng repo đó nếu có bí mật/data thật. Không commit token.
3. Đảm bảo nhánh `main`, thư mục gốc repo chứa `wrangler.jsonc`, `manage.py`, `static`.

## C. Tạo Worker trước (Cloudflare Free)

1. Đăng nhập https://dash.cloudflare.com/ → Workers & Pages → Create application → Import a Git repository (Connect to GitHub). Chọn repository ở B; dùng tên Worker `farm360-v13-1` trùng `name` trong `wrangler.jsonc`.
2. Cài đặt Build: Production branch `main`; Root directory `/`; Build command để trống; Deploy command `npx wrangler deploy`. Cloudflare cài dependencies từ package.json. Nếu giao diện yêu cầu build command, dùng `npm test`. Không chọn Pages vì Worker cần xử lý POST, cookie và proxy. Không tạo D1/R2.
3. Deploy lần đầu. Vì chưa cài origin và secret, Worker sẽ trả 503; đây là trạng thái mong đợi. Ghi lại URL thật, ví dụ `https://farm360-v13-1.my-account.workers.dev` (thay `my-account` bằng subdomain thực của bạn).
4. Nếu tạo qua CLI thay vì Dashboard: Node.js 22+, mở terminal VS Code ở gốc repo: `npm install`, `npx wrangler login`, `npm run deploy`. Kết nối GitHub sau tại Worker → Settings → Builds. Chỉ chọn một cách tạo Worker.

## D. Cài backend miễn phí PythonAnywhere

1. Tạo Beginner account ở https://www.pythonanywhere.com/ (chọn Free). Ghi tên username và hostname thực; ví dụ `myuser.pythonanywhere.com`, hoặc `.eu.pythonanywhere.com` nếu tài khoản EU.
2. Vào Consoles → Bash. Clone repo, thay USERNAME GitHub và tên repo thật:

```bash
cd ~
git clone https://github.com/USERNAME/Farm360-V13.1.git Farm360
cd ~/Farm360
python3.13 -m venv ~/.virtualenvs/farm360
source ~/.virtualenvs/farm360/bin/activate
pip install --no-cache-dir -r requirements-cloud.txt
```

Repo private: khi Git yêu cầu xác thực HTTPS, dùng username GitHub và token fine-grained có quyền Contents: Read trên đúng repo (nhập ở prompt mật khẩu, không chèn vào URL). Có thể dùng deploy key read-only SSH theo hướng dẫn PythonAnywhere. Không lưu PAT trong file cấu hình. Nếu PythonAnywhere không cung cấp 3.13, dùng 3.12 đồng nhất cả virtualenv và Web app (Django 5.2 hỗ trợ Python 3.12). Nếu clone gặp lỗi, xem https://help.pythonanywhere.com/pages/ExternalVCS/; có thể upload ZIP mã nguồn bằng Files và unzip, nhưng để cập nhật qua git cần clone repo đúng cách.

3. Tạo config riêng (thay đúng hai hostname thật, không có `https://`):

```bash
python scripts/setup_cloud.py --public-host farm360-v13-1.my-account.workers.dev --origin-host myuser.pythonanywhere.com
```

Script chỉ tạo `~/farm360-data/production.env` lần đầu, không ghi đè. Sinh hai bí mật ngẫu nhiên. DB online nằm ở `~/farm360-data/db.sqlite3`, ảnh tại `~/farm360-data/media/`; nằm ngoài repo, không bị xóa khi git pull. `SECRET_KEY` không đưa vào Cloudflare. Chỉ copy `FARM360_PROXY_SECRET` từ file riêng, bằng Files tab (không gửi cho người khác).

4. Tạo database và kiểm tra (không dùng bản DB local mặc định):

```bash
export DJANGO_SETTINGS_MODULE=config.cloud_settings
python manage.py migrate --noinput
python manage.py check --deploy
```

5. Nếu cần demo riêng online, tạo một mật khẩu đủ mạnh, không dùng mật khẩu demo local. Lệnh dưới không ghi mật khẩu vào shell history:

```bash
read -rs -p 'Mat khau demo online (toi thieu 10 ky tu): ' FARM360_DEMO_PASSWORD; echo
export FARM360_DEMO_PASSWORD
python manage.py seed_demo
unset FARM360_DEMO_PASSWORD
```

Đăng nhập với năm tên demo nêu ở A và mật khẩu vừa đặt. Lệnh seed không ghi đè trang trại có sẵn. Nếu sử dụng thật, bỏ qua seed và đăng ký chủ trang trại trên website. Không chia sẻ mật khẩu demo public vì người dùng có quyền quản lý dữ liệu demo.

6. PythonAnywhere → Web → Add a new web app → chọn hostname miễn phí → Manual configuration → Python 3.13 (hoặc 3.12 nếu đã dùng ở trên). Tại Web tab:
   - Source code: `/home/MYUSER/Farm360` (thay MYUSER bằng tài khoản PythonAnywhere)
   - Working directory: `/home/MYUSER/Farm360`
   - Virtualenv: `/home/MYUSER/.virtualenvs/farm360`
   - Bấm đường dẫn WSGI configuration file. Xóa nội dung mẫu, dán toàn bộ nội dung `deploy/pythonanywhere_wsgi.py`, Save.
   - Bật Force HTTPS nếu có. Không cần Static Files mapping: `/static/` được phục vụ bởi Worker. **Không map `media/` ra ngoài**, ảnh sự cố được Django kiểm tra quyền rồi mới trả về.
   - Nhấn Reload. Mở trực tiếp hostname PythonAnywhere sẽ thấy 403 vì origin yêu cầu khóa Worker; đây là trạng thái đúng.

## E. Nối Cloudflare với backend

Cloudflare → Workers & Pages → `farm360-v13-1` → Settings → Variables and Secrets. Thêm 3 biến runtime (không phải build variables):

| Name | Type | Value ví dụ |
|---|---|---|
| `ORIGIN_URL` | Text | `https://myuser.pythonanywhere.com` |
| `PUBLIC_HOST` | Text | `farm360-v13-1.my-account.workers.dev` |
| `PROXY_SECRET` | Secret | giá trị `FARM360_PROXY_SECRET` trong `~/farm360-data/production.env` |

Deploy thay đổi; nếu dùng CLI thay cho dashboard, lưu từng biến dưới dạng secret bằng `npx wrangler secret put ORIGIN_URL`, `npx wrangler secret put PUBLIC_HOST`, `npx wrangler secret put PROXY_SECRET` rồi paste giá trị ở prompt. Worker và origin phải trùng hostname/token; nếu nhập sai sẽ báo 421, 403 hoặc 503. Không để token vào wrangler.jsonc hay GitHub.

Kiểm tra `https://<PUBLIC_HOST>/__farm360_health/`: mong đợi `{"status":"ok","version":"13.1","database":"reachable"}`. Sau đó mở `/accounts/login/` và đăng nhập. Nếu chưa seed, dùng đăng ký. Kiểm tra `/static/farm/app.js` trả JavaScript thật (không phải HTML).

## F. Bật khôi phục mật khẩu qua email

Local V11.1 in link reset ở console; không sử dụng hành vi đó trên Internet. Cloud profile mặc định chưa gửi email, cần cấu hình trước khi sử dụng chức năng quên mật khẩu. PythonAnywhere Free có giới hạn SMTP, tài liệu hỗ trợ Gmail: https://help.pythonanywhere.com/pages/SMTPForFreeUsers/ . Dùng tài khoản Gmail riêng, bật 2-Step Verification, tạo App Password nếu tài khoản cho phép. Chỉnh `~/farm360-data/production.env`, thay dòng EMAIL_BACKEND và bổ sung (không commit):

```env
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USE_TLS=true
EMAIL_HOST_USER=your-sender@gmail.com
EMAIL_HOST_PASSWORD=your-app-password-without-spaces
DEFAULT_FROM_EMAIL=your-sender@gmail.com
```

Reload app, gửi email thử tới địa chỉ do bạn kiểm soát, kiểm tra link bắt đầu bằng `https://<PUBLIC_HOST>/accounts/reset/`. Nếu Gmail không cho App Password hoặc SMTP bị hạn chế, cần dùng email provider phù hợp với host; không coi tính năng gửi email đã xác nhận khi chưa test thực tế.

## G. Cập nhật sau này

VS Code → Commit → Sync Changes. GitHub sẽ kích hoạt Cloudflare Builds để cập nhật Worker và static assets. **Cloudflare không tự cập nhật Django trên PythonAnywhere.** Để cập nhật phần Django, Bash console:

```bash
cd ~/Farm360
bash deploy/update-pythonanywhere.sh
```

Script sao lưu SQLite+media trước, pull fast-forward, cài requirements, migrate, check. Sau đó vào PythonAnywhere → Web → Reload. Nên cập nhật cả hai bên trong cùng một đợt, tránh frontend/backend lệch phiên bản. Không chạy seed mỗi lần deploy. Nếu muốn đổi nhánh, sửa lệnh trong update script. Đối với bản miễn phí, không cấu hình runner hoặc auto-pull ngoài chính sách hosting.

Sao lưu thủ công: trong virtualenv và `DJANGO_SETTINGS_MODULE=config.cloud_settings`, chạy `python manage.py backup_database --output ~/farm360-data/backups`. Tải ZIP backup về máy, kiểm tra bằng `python manage.py verify_backup /duong/dan/backup.zip` (xem --help nếu cần), sau đó dọn bản cũ để tránh quota 512MiB. Không xóa DB online, không commit backup. Trước khi thay đổi lớn hãy sao lưu. PythonAnywhere Web tab: gia hạn app trước khi hết hạn 1 tháng. Theo dõi disk quota và lỗi trên Web tab.

## H. Kiểm tra sau deploy (bắt buộc trước dữ liệu thật)

Dùng trang trại demo: đăng ký/đăng nhập/đổi mật khẩu; vai trò owner/manager/employee; tạo khu vực và đàn; chuyển cả đàn và một phần đàn; bán theo số lượng x đơn giá và tổng tiền; kiểm tra lịch sử đàn đã xuất hết; ghi hao hụt; nhập/xuất/kiểm kê kho; ghi thu chi; nháp/gửi duyệt/duyệt ngay/hủy theo quyền; nhật ký chăm sóc, công việc; tạo sự cố và mở ảnh; kéo thả sơ đồ; chấm công, tính lương; báo cáo Excel; đăng xuất và kiểm tra quyền truy cập. Kiểm tra DB không mất dữ liệu sau Reload và Worker redeploy. Test email riêng ở F. Không dùng bản này cho dữ liệu sản xuất cho đến khi hoàn tất các bài test này.

Lỗi 503 ngay khi mở: thiếu biến Worker. 502: origin không hoạt động hoặc sai URL. 403 từ origin: hostname/token không khớp hoặc cố truy cập trực tiếp. CSRF 403: PUBLIC_HOST khác địa chỉ đang truy cập; không tắt CSRF. 421: host không khớp. Lỗi CSS: kiểm tra static assets trong Wrangler; không upload DB/media vào thư mục static. Lỗi 500: xem PythonAnywhere Error log; kiểm tra migration, virtualenv, quyền ghi `~/farm360-data` và disk quota.

## Nguồn chính thức
- https://developers.cloudflare.com/workers/languages/python/packages/django/ (transaction limitation)
- https://developers.cloudflare.com/workers/ci-cd/builds/configuration/
- https://developers.cloudflare.com/workers/static-assets/routing/worker-script/
- https://help.pythonanywhere.com/pages/FreeAccountsFeatures
- https://help.pythonanywhere.com/pages/DeployExistingDjangoProject/
- https://help.pythonanywhere.com/pages/ExternalVCS/
