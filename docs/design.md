# Thiết kế Farm360

## Nguồn đã nghiên cứu

Đã giải nén `D:/Downloads/taste-skill-main.zip` riêng vào [reference/taste-skill-main](../reference/taste-skill-main/): 1.812 mục, 37.304.062 byte. Mọi đường dẫn đích được chuẩn hóa và kiểm tra nằm trong thư mục reference, không ghi đè tệp sẵn có. Không chạy trình cài đặt, hook hay script của ZIP.

Đây là **Taste Skill 2.5.1**, một bộ tài nguyên thiết kế website giới thiệu sản phẩm, không phải ứng dụng quản trị. Đã đọc [README](../reference/taste-skill-main/README.md), [SKILL.md](../reference/taste-skill-main/skills/taste-skill/SKILL.md), [system.md](../reference/taste-skill-main/skills/taste-skill/references/system.md), các phần responsive của [layout-v4.md](../reference/taste-skill-main/skills/taste-skill/references/layout-v4.md), các UI fragment dưới đây và [credits](../reference/taste-skill-main/examples/v2/CREDITS.md). Đã quan sát [coffee-questions.webp](../reference/taste-skill-main/examples/v2/coffee-questions.webp): canh biên đều, phân cấp chữ rõ, hàng thông tin có ranh giới tốt.

Báo cáo Word quyết định nghiệp vụ. Các quy tắc hero toàn màn hình, shader, hiệu ứng cuộn và form quảng cáo của ZIP không phù hợp với ứng dụng quản lý hằng ngày nên không áp dụng. Farm360 triển khai HTML/CSS/JS riêng với dữ liệu Django thật.

| Nguồn thực tế | Bài học | Áp dụng |
|---|---|---|
| [system.md](../reference/taste-skill-main/skills/taste-skill/references/system.md) | Một hệ token, thang khoảng cách 4/8/12/16/24/32, đường viền mảnh | CSS variables, nền sáng, xanh rừng cho hành động |
| [window HTML](../reference/taste-skill-main/skills/taste-skill/assets/ui/window/fragment.html), [CSS](../reference/taste-skill-main/skills/taste-skill/assets/ui/window/fragment.css) | Sidebar, tên/mô tả/trạng thái; container hẹp xếp mô tả dưới tên | Sidebar nghiệp vụ, bảng thành hàng dọc mobile có nhãn |
| [stat](../reference/taste-skill-main/skills/taste-skill/assets/ui/stat/fragment.html) | Khoảng thời gian, giá trị và biểu đồ có thứ bậc | Biểu đồ từ database, liên kết đối chiếu chi tiết |
| [checklist](../reference/taste-skill-main/skills/taste-skill/assets/ui/checklist/fragment.html) | Danh sách công việc gọn | Nhân viên ưu tiên công việc và ghi nhật ký |
| [notify](../reference/taste-skill-main/skills/taste-skill/assets/ui/notify/fragment.html) | Sự kiện, thời điểm và thao tác có ngữ cảnh | Hàng chờ xác nhận, lịch sử nghiệp vụ |
| [search](../reference/taste-skill-main/skills/taste-skill/assets/ui/search/fragment.html) | Tìm kiếm gần nội dung | GET filter theo module, giữ bộ lọc khi phân trang |
| [files CSS](../reference/taste-skill-main/skills/taste-skill/assets/ui/files/fragment.css) | Tên dài wrap trên phone | min-width:0, không cắt tên loài/vật tư/khu vực |
| [system Forms/Access](../reference/taste-skill-main/skills/taste-skill/references/system.md) | Label, lỗi dưới trường, focus rõ, tap 44px | Django Forms/CSRF, lỗi giữ dữ liệu, skip link, menu có trạng thái |

## Design system

Phong cách sổ điều hành hiện đại: nền #F5F7F3, trắng cho bề mặt, chữ #182D25, chữ phụ #5F6F65, xanh #245A3C, nền xanh nhạt #E9F1E8, viền #DCE4D9; cam dùng tiết chế cho việc cần chú ý. Font Segoe UI/system-ui hỗ trợ tiếng Việt, không cần CDN. Input 16px, nội dung 14–16px, tiêu đề 26–32px, tabular numerals. Khoảng cách 4/8/12/16/24/32px; control ≥44px; radius 6px và 10px. Không gradient, ảnh stock, hero lớn hoặc hiệu ứng trang trí.

Desktop: sidebar 232px, header gọn, bảng và danh sách có mục đích. Chủ trang trại ưu tiên tổng quan/tài chính theo quyền/phê duyệt. Quản lý ưu tiên khu vực, biến động, vật tư. Nhân viên ưu tiên công việc, ghi chăm sóc, báo hao hụt/sự cố và trạng thái báo cáo.

Danh sách có thao tác thêm, GET search/filter, tổng kết, bảng và phân trang. Chi tiết có định danh, khu nuôi, số lượng, hành động và lịch sử. Form một cột mobile, tối đa hai cột desktop, nhãn rõ, lỗi cụ thể, giữ dữ liệu nhập. Nút dùng động từ; mọi thao tác cần backend thật.

## Responsive và khả năng tiếp cận

Kiểm tra 360/390/768/1024/1440px. Dưới 900px menu drawer có Escape, backdrop và quản lý focus. Dưới 600px bảng trở thành nhãn–giá trị; thao tác chính không cần cuộn ngang. Chữ dài xuống dòng; trạng thái có chữ. Giữ focus bàn phím, skip link, aria-expanded, role=status/alert, reduced motion. Nút gửi ngăn bấm lặp, backend bảo vệ giao dịch lặp.

Đây là quyết định thiết kế, không phải kết quả kiểm thử. Gate marketing của ZIP không áp dụng; Farm360 kiểm thử riêng Django, phân quyền, dữ liệu thật và responsive.

## Giấy phép và giả định

[LICENSE](../reference/taste-skill-main/LICENSE): MIT, ©2026 Leonxlnx, giữ nguyên trong thư mục tham khảo. Ảnh có giấy phép riêng trong [CREDITS.md](../reference/taste-skill-main/examples/v2/CREDITS.md), bao gồm CC BY/CC BY-SA. Không nhúng script, font, ảnh hoặc logo thương hiệu từ ZIP. Nếu tái sử dụng đáng kể mã MIT phải giữ notice; ảnh cần xét giấy phép riêng.

Giả định: tiếng Việt, Asia/Ho_Chi_Minh, đơn vị theo danh mục; farm đang chọn là phạm vi dữ liệu; seed là dữ liệu thử được công bố; số liệu dashboard truy vấn database. Chức năng chưa có backend không xuất hiện như đã hoạt động.



## Nhận diện chính thức — 24/11/2026

Logo WebP do người dùng cung cấp đã được đưa vào ứng dụng tại [logo nguồn](../static/farm/logo.webp). Giữ nguyên nội dung ảnh; CSS bố trí biểu tượng và chữ gọn trên menu/thanh mobile, ảnh đầy đủ tại đăng nhập. Slogan chính thức: **Farm360 – Trọn trang trại, gọn trong tay.** Dùng xanh lá của logo, giữ màu cam 360 trong nhận diện; không đổi màu trạng thái nghiệp vụ gây khó phân biệt.
