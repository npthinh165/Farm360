# Farm360 V13.2 – Cải thiện khả năng đọc

Nâng cấp từ V13.1; giữ nguyên kiến trúc Worker + PythonAnywhere và toàn bộ nghiệp vụ.

## Thay đổi
- Công việc chăm sóc: bộ lọc có padding, bảng rộng, cột cách nhau, trạng thái có nhãn, cuộn ngang riêng trên điện thoại.
- Cỡ chữ mặc định 16px (trước đây desktop 15px). Thanh ở góc dưới trái điều chỉnh 90–140%, bước 5%, có nút đặt lại 100%. Sở thích lưu trong localStorage theo trình duyệt và tên miền, áp dụng cho màn hình đăng nhập, màn hình chính và form modal; modal không lặp lại thanh điều chỉnh. Thay đổi cỡ chữ chứ không zoom toàn bộ bố cục.
- Bảng thông thường, bảng chăm sóc, bảng chấm công và lương có vạch mờ phân cách hàng; giao diện thẻ trên điện thoại ngăn cách theo bản ghi.
- Tên mọi file Excel được đặt tiếng Việt có dấu, theo loại dữ liệu và ngày xuất DD-MM-YYYY. Ví dụ: `Sổ thu chi - 28-11-2026.xlsx`. Dùng Content-Disposition filename* UTF-8 chuẩn, Worker giữ nguyên header. Nội dung workbook không đổi.
- Cache bust cho stylesheet và script mới. Health endpoint báo version 13.2; Worker name vẫn farm360-v13-1 để giữ URL/cấu hình đang có.

## Cập nhật từ V13.1 đã triển khai
1. Sao lưu dữ liệu. Tải gói hotfix, giải nén vào đúng thư mục gốc chứa manage.py, cho phép ghi đè mã nguồn. Gói hotfix không có db.sqlite3, media, .env, .git hoặc node_modules.
2. VS Code: Source Control > Commit (ví dụ `Update Farm360 V13.2`) > Sync Changes. Cloudflare sẽ tự deploy nếu đã kết nối GitHub. Nếu chưa, sử dụng `npm run deploy` sau khi đăng nhập Wrangler, giữ nguyên tên Worker và biến/secrets. Không tạo Worker mới nếu đang nâng cấp.
3. PythonAnywhere > Consoles > Bash: chạy `bash ~/Farm360/deploy/update-pythonanywhere.sh` (giả định dùng đúng đường dẫn V13.1). Script sao lưu trước khi git pull, cài phụ thuộc, migrate và kiểm tra. Sau đó Web > Reload. Không chạy seed_demo trên DB đang dùng.
4. Ctrl+F5. Kiểm tra `/__farm360_health/` trả version 13.2, mở `/care/tasks/`, kéo thanh chữ, tải Excel. Không cần thay DB hoặc cấu hình secrets. Không có migration mới.

Nếu cài mới: xem HUONG_DAN_V13_1.md; các bước giống V13.1, nhưng health endpoint version 13.2. Giữ tên Worker nếu nâng cấp, có thể thay tên riêng nếu cài mới. Gói đầy đủ chứa DB demo local, không chép đè DB thật; không commit DB thật.

## Kiểm thử
- Django: 255/255 đạt (bao gồm 3 test mới, một test kiểm tra 23 URL xuất Excel và mở workbook bằng openpyxl). Sau thay đổi nhỏ cuối cùng thêm vùng cuộn ngang, chạy lại 3 test mới: 3/3 đạt.
- Worker Node: 8/8 đạt, bao gồm giữ nguyên Content-Disposition Unicode.
- Chromium: kiểm tra HTML Django thực tế với CSS/JS thật, 1366x900 và 390x844, kéo 100→140%, reset, mô phỏng lưu và nạp lại preference, padding và đường phân cách, cuộn ngang riêng trên mobile. Điều hướng mạng bị chặn bởi môi trường nên render bằng set_content và dùng mock localStorage; chưa kiểm thử trực tiếp localStorage trên origin thật hoặc trên Cloudflare/PythonAnywhere của người dùng.
- DB demo gốc V13.1 giữ nguyên từng byte, không đổi schema/migration.
