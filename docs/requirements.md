# Farm360 — yêu cầu và quyết định nghiệp vụ

Nguồn chính là báo cáo Word được cung cấp. Đã đọc toàn bộ văn bản, bảng và kiểm tra trực quan toàn bộ 27 ảnh nhúng. [Văn bản và bảng trích nguyên văn](./source-report.txt), [ảnh và sơ đồ gốc](./source-media/). Tệp đính kèm không bị thay đổi.

Có **71 yêu cầu chức năng (50 P1, 18 P2, 3 P3)** và **45 yêu cầu phi chức năng**. Cập nhật ngày 24/11/2026: 50 chức năng P1 đã triển khai và kiểm thử local. “Hoàn thành” trong bảng FR chỉ phạm vi ứng dụng local; không bao gồm chứng nhận hạ tầng, tải sản xuất hoặc khảo sát người dùng. Bằng chứng tại [kết quả kiểm thử](./testing.md). Kết quả khảo sát Chương I còn để trống, không suy diễn thành nghiên cứu đã được kiểm chứng.

## Quyền và phạm vi

Quyền hiệu lực = thành viên đang hoạt động tại trang trại + vai trò + khu vực/đối tượng + quyền nghiệp vụ + trạng thái bản ghi. Kiểm tra ở máy chủ đối với danh sách, URL chi tiết, khóa ngoại biểu mẫu, phê duyệt, báo cáo và xuất dữ liệu. Chuyển cơ sở phải đọc lại vai trò tại cơ sở mới.

| Nghiệp vụ | Owner | Manager | Employee |
|---|---|---|---|
| Tài khoản cá nhân | Xem/sửa chính mình | Xem/sửa chính mình | Xem/sửa chính mình |
| Trang trại/tài khoản/phân quyền | Quản trị | Xem phạm vi được giao | Xem trang trại giới hạn |
| Khu nuôi/danh mục/cấu hình | Tạo/sửa/ngừng sử dụng | Tạo/sửa khi được ủy quyền | Xem |
| Đàn/lứa, cá thể | Tạo/sửa/lưu trữ | Tạo/sửa trong phạm vi | Xem; tạo cá thể khi được cấp thêm quyền |
| Nhập/xuất/hao hụt/chuyển đàn | Tạo và xác nhận | Tạo và xác nhận trong phạm vi | Gửi đề xuất |
| Kết thúc lứa | Xác nhận | Chỉ khi được ủy quyền | Xem |
| Chăm sóc/thức ăn | Ghi nhận | Ghi nhận/kiểm tra | Ghi trong khu được giao |
| Nhập/xuất kho | Tạo và xác nhận | Tạo và xác nhận trong phạm vi | Đề xuất |
| Kiểm kê/điều chỉnh | Tạo và xác nhận | Điều chỉnh khi được ủy quyền | Ghi số đếm |
| Hồ sơ nhân viên | Quản lý | Xem nhân viên phụ trách | Xem cá nhân |
| Sự cố | Ghi nhận/xử lý/đóng | Ghi nhận/xử lý/đóng trong phạm vi | Báo cáo |
| Thu chi/mua bán | Tạo và xác nhận | Cần quyền tài chính riêng | Đề xuất, không đọc toàn bộ thu chi |
| Báo cáo sản xuất/kho | Xem/xuất | Xem/xuất trong phạm vi | Xem giới hạn, không xuất mặc định |
| Báo cáo tài chính | Xem/xuất | Cần quyền tài chính riêng | Không |
| Nhật ký hoạt động | Toàn trang trại | Phạm vi quản lý | Bản ghi cá nhân |
| Sao lưu/khôi phục | Thẩm quyền chủ trang trại | Không | Không |

Bảng tóm lược nguồn 2.20–2.23. Quyền (*) không mặc nhiên đi kèm Manager. Tạo/sửa/duyệt/xuất độc lập. Owner vẫn phải tuân thủ toàn vẹn dữ liệu.

## Quy trình và bất biến

1. Chăm sóc thông thường lưu trực tiếp và có lịch sử; không bắt mọi nhật ký qua duyệt.
2. Giao dịch đàn/kho/tài chính hỗ trợ Bản nháp, Chờ xác nhận, Yêu cầu bổ sung, Đã xác nhận, Từ chối, Đã hủy/điều chỉnh. Chỉ giao dịch được xác nhận tác động số chính thức.
3. Duyệt kiểm tra lại quyền, trạng thái, lượng hiện tại trong cùng transaction. Khóa/cập nhật có điều kiện và idempotency chống gửi trùng hoặc duyệt đồng thời.
4. Owner có thể tự tạo và xác nhận khi trực tiếp vận hành trang trại nhỏ (2.4.4).
5. Số đàn = đầu kỳ + nhập + chuyển đến − hao hụt − xuất − chuyển đi. Cá thể đã thuộc đàn không cộng thêm. Chuyển một phần giảm nguồn/tăng đích nguyên tử, giữ nguồn gốc.
6. Tồn = đầu kỳ + nhập − xuất + điều chỉnh tăng − điều chỉnh giảm, không âm. Kiểm kê lưu số hệ thống/số đếm/chênh lệch/lý do kể cả khớp; phát hiện tồn đã đổi sau kiểm đếm.
7. Cấp phát được duyệt giảm kho một lần. Nhật ký liên kết phiếu đó, tiêu thụ không vượt lượng cấp còn lại. Cấp 100 kg và dùng 70 kg khác nhau; nhật ký không sinh lần xuất thứ hai.
8. Tiền mua thức ăn vào kho và chi phí sản xuất theo tiêu thụ là hai chỉ số khác nhau; không cộng trùng. Chốt giá xuất tại duyệt, không đổi hồi tố do giá nhập mới.
9. Không sửa/xóa giao dịch đã duyệt. Điều chỉnh liên kết bản gốc, lý do, người duyệt, bản đảo chiều/điều chỉnh và dấu vết trước/sau; kiểm tra phụ thuộc.
10. Kết thúc lứa sau đối chiếu; danh mục đã dùng chuyển lưu trữ/ngừng hoạt động thay vì xóa phá lịch sử.
11. Sự cố khẩn cấp cảnh báo ngay, không có nghĩa hao hụt đã xác nhận.
12. Dashboard và báo cáo dùng cùng nguồn đã duyệt/cùng phạm vi; dữ liệu chờ duyệt tách riêng, hỗ trợ đối chiếu chi tiết.

## Mâu thuẫn và giả định

| Vấn đề | Quyết định |
|---|---|
| FR-CS10 ở bảng 2.6 là P3 nhưng đoạn sau bảng 2.13 nói P1 | Giữ P3 trong ma trận. Prompt xác định VN11–14 cấu hình hồ sơ P1, chỉ tiêu chăm sóc chuyên sâu CS10 P3. |
| Sơ đồ kế thừa vai trò có thể hiểu quá rộng | Ma trận chi tiết và phạm vi quyết định; Manager không tự có quyền tài chính/cấu hình. |
| Phương pháp giá kho chưa quy định | Đề nghị bình quân gia quyền liên hoàn, chốt giá xuất, tính chi phí theo tiêu thụ; phải ghi phương pháp thực tế khi bàn giao. |
| Kết thúc lứa còn số lượng | Đề nghị chỉ kết thúc khi số hiện tại bằng 0, không có giao dịch chờ. |
| Đổi kiểu trường có dữ liệu | Giữ khóa/phiên bản cũ; không chuyển kiểu mất dữ liệu; trường cốt lõi không tùy chỉnh bỏ ràng buộc. |
| Kho dùng chung chưa rõ phạm vi | Giao dịch gắn khu/đàn; quyền toàn kho phải được định nghĩa rõ, không tự mở rộng do area trống. |
| Thu chi khác lợi nhuận | Không gọi chênh lệch tiền là lợi nhuận đầy đủ nếu chưa phân bổ chi phí chung P2. |
| Hiệu năng/UX chưa đo | Không tuyên bố đạt 30 người đồng thời, 95% SLA, 80% người dùng hoặc 99% khả dụng nếu chưa kiểm chứng. |
| Sao lưu | Lệnh/quy trình local không đồng nghĩa lịch sao lưu hằng ngày đang vận hành; RPO/RTO cần đo riêng. |

## Sơ đồ đã đối chiếu

[Phân cấp chức năng](./source-media/image3.png), [use case tổng quát](./source-media/image4.png), các sơ đồ vai trò và module ảnh 5–15 khớp tám nhóm chức năng. Các sơ đồ hoạt động gồm:

- [Đăng ký](./source-media/image16.png), [cấu hình/tạo đàn](./source-media/image17.png): validation và giữ dữ liệu khi nhập lại.
- [Chuyển khu](./source-media/image18.png), [hao hụt](./source-media/image19.png): quyền/số lượng, cập nhật sau duyệt.
- [Xuất kho/tiêu thụ](./source-media/image20.png), [nhập kho](./source-media/image21.png): giảm tồn đúng một lần, lưu lô/chứng từ.
- [Kiểm kê](./source-media/image22.png), [công việc](./source-media/image23.png): biên bản cả khi khớp tồn; công việc P2 có phản hồi làm lại.
- [Sự cố](./source-media/image24.png), [thu chi](./source-media/image25.png): cảnh báo ngay, duyệt theo quyền.
- [Điều chỉnh](./source-media/image26.png), [báo cáo](./source-media/image27.png): giữ gốc, đảo chiều, quyền trước tổng hợp.

## Ma trận chức năng

Chỉ đánh dấu Hoàn thành khi giao diện, backend, database, quyền và các kiểm thử cần thiết có bằng chứng.

| Mã yêu cầu | Chức năng | Mức ưu tiên | Module triển khai | Trạng thái |
|---|---|---|---|---|
| FR-TK01 | Đăng ký tài khoản | P1 | Tài khoản, trang trại | Hoàn thành |
| FR-TK02 | Đăng nhập, đăng xuất | P1 | Tài khoản, trang trại | Hoàn thành |
| FR-TK03 | Quản lý tài khoản cá nhân | P1 | Tài khoản, trang trại | Hoàn thành |
| FR-TK04 | Quản lý thông tin trang trại | P1 | Tài khoản, trang trại | Hoàn thành |
| FR-TK05 | Quản lý nhiều trang trại | P2 | Tài khoản, trang trại | Đang làm |
| FR-TK06 | Quản lý khu vực sản xuất | P1 | Tài khoản, trang trại | Hoàn thành |
| FR-TK07 | Quản lý danh mục loài và giống | P1 | Tài khoản, trang trại | Hoàn thành |
| FR-TK08 | Quản lý tài khoản nhân sự | P1 | Tài khoản, trang trại | Hoàn thành |
| FR-TK09 | Gán vai trò và phạm vi sử dụng | P1 | Tài khoản, trang trại | Hoàn thành |
| FR-TK10 | Lưu lịch sử hoạt động | P1 | Tài khoản, trang trại | Hoàn thành |
| FR-VN01 | Quản lý đàn và lứa nuôi | P1 | Vật nuôi, cấu hình | Hoàn thành |
| FR-VN02 | Quản lý vật nuôi theo cá thể | P1 | Vật nuôi, cấu hình | Hoàn thành |
| FR-VN03 | Ghi nhận nhập đàn | P1 | Vật nuôi, cấu hình | Hoàn thành |
| FR-VN04 | Ghi nhận hao hụt | P1 | Vật nuôi, cấu hình | Hoàn thành |
| FR-VN05 | Chuyển khu nuôi | P1 | Vật nuôi, cấu hình | Hoàn thành |
| FR-VN06 | Tách đàn và nhập đàn | P2 | Vật nuôi, cấu hình | Chưa làm |
| FR-VN07 | Ghi nhận xuất đàn | P1 | Vật nuôi, cấu hình | Hoàn thành |
| FR-VN08 | Kết thúc lứa nuôi | P1 | Vật nuôi, cấu hình | Hoàn thành |
| FR-VN09 | Tra cứu lịch sử chăn nuôi | P1 | Vật nuôi, cấu hình | Hoàn thành |
| FR-VN10 | Kiểm tra tính hợp lệ của biến động | P1 | Vật nuôi, cấu hình | Hoàn thành |
| FR-CS01 | Nhật ký chăn nuôi | P1 | Chăm sóc | Hoàn thành |
| FR-CS02 | Theo dõi sử dụng thức ăn | P1 | Chăm sóc | Hoàn thành |
| FR-CS03 | Theo dõi sinh trưởng | P2 | Chăm sóc | Chưa làm |
| FR-CS04 | Theo dõi sinh sản | P2 | Chăm sóc | Chưa làm |
| FR-CS05 | Theo dõi tình trạng sức khỏe | P2 | Chăm sóc | Chưa làm |
| FR-CS06 | Quản lý thuốc và tiêm phòng | P2 | Chăm sóc | Chưa làm |
| FR-CS07 | Theo dõi môi trường nuôi | P2 | Chăm sóc | Chưa làm |
| FR-CS08 | Đính kèm hình ảnh và tài liệu | P2 | Chăm sóc | Chưa làm |
| FR-CS09 | Tra cứu lịch sử chăm sóc | P1 | Chăm sóc | Hoàn thành |
| FR-CS10 | Cấu hình các chỉ tiêu theo dõi và biểu mẫu chăm sóc theo mô hình nuôi | P3 | Chăm sóc | Đang làm |
| FR-KO01 | Quản lý danh mục vật tư | P1 | Kho | Hoàn thành |
| FR-KO02 | Quản lý nhà cung cấp | P2 | Kho | Chưa làm |
| FR-KO03 | Nhập kho | P1 | Kho | Hoàn thành |
| FR-KO04 | Xuất kho | P1 | Kho | Hoàn thành |
| FR-KO05 | Theo dõi vật tư sử dụng | P1 | Kho | Hoàn thành |
| FR-KO06 | Quản lý tồn kho | P1 | Kho | Hoàn thành |
| FR-KO07 | Kiểm kê và điều chỉnh tồn kho | P1 | Kho | Hoàn thành |
| FR-KO08 | Cảnh báo vật tư | P2 | Kho | Chưa làm |
| FR-KO09 | Tra cứu lịch sử kho | P1 | Kho | Hoàn thành |
| FR-NS01 | Quản lý hồ sơ nhân viên | P1 | Nhân sự, vận hành | Hoàn thành |
| FR-NS02 | Phân công khu vực phụ trách | P1 | Nhân sự, vận hành | Hoàn thành |
| FR-NS03 | Tạo và phân công nhiệm vụ | P2 | Nhân sự, vận hành | Chưa làm |
| FR-NS04 | Quản lý lịch công việc định kỳ | P2 | Nhân sự, vận hành | Chưa làm |
| FR-NS05 | Cập nhật tiến độ công việc | P2 | Nhân sự, vận hành | Chưa làm |
| FR-NS06 | Kiểm tra kết quả công việc | P2 | Nhân sự, vận hành | Chưa làm |
| FR-NS07 | Ghi nhận và xử lý sự cố | P1 | Nhân sự, vận hành | Hoàn thành |
| FR-NS08 | Quản lý ca làm việc | P3 | Nhân sự, vận hành | Chưa làm |
| FR-NS09 | Thống kê kết quả công việc | P3 | Nhân sự, vận hành | Chưa làm |
| FR-TC01 | Quản lý danh mục thu chi | P1 | Tài chính | Hoàn thành |
| FR-TC02 | Ghi nhận chi phí | P1 | Tài chính | Hoàn thành |
| FR-TC03 | Ghi nhận doanh thu | P1 | Tài chính | Hoàn thành |
| FR-TC04 | Quản lý giao dịch mua bán | P1 | Tài chính | Hoàn thành |
| FR-TC05 | Liên kết chi phí với sản xuất | P1 | Tài chính | Hoàn thành |
| FR-TC06 | Phân bổ chi phí chung | P2 | Tài chính | Chưa làm |
| FR-TC07 | Tính toán hiệu quả sản xuất | P2 | Tài chính | Chưa làm |
| FR-TC08 | Kiểm tra và xác nhận giao dịch | P1 | Tài chính | Hoàn thành |
| FR-TC09 | Tra cứu và thống kê thu chi | P1 | Tài chính | Hoàn thành |
| FR-TC10 | Lưu lịch sử điều chỉnh giao dịch | P1 | Tài chính | Hoàn thành |
| FR-BC01 | Trang tổng quan (Dashboard) | P1 | Báo cáo | Hoàn thành |
| FR-BC02 | Báo cáo tình hình chăn nuôi | P1 | Báo cáo | Hoàn thành |
| FR-BC03 | Báo cáo sử dụng thức ăn, vật tư | P1 | Báo cáo | Hoàn thành |
| FR-BC04 | Báo cáo tồn kho | P1 | Báo cáo | Hoàn thành |
| FR-BC05 | Báo cáo tài chính | P1 | Báo cáo | Hoàn thành |
| FR-BC06 | Cảnh báo và thông báo | P2 | Báo cáo | Chưa làm |
| FR-BC07 | Xuất báo cáo và dữ liệu | P1 | Báo cáo | Hoàn thành |
| FR-BC08 | So sánh kết quả sản xuất | P2 | Báo cáo | Chưa làm |
| FR-BC09 | Tìm kiếm và lọc báo cáo | P1 | Báo cáo | Hoàn thành |
| FR-VN11 | Lựa chọn phương thức quản lý vật nuôi | P1 | Vật nuôi, cấu hình | Hoàn thành |
| FR-VN12 | Phân loại vật nuôi và cung cấp biểu mẫu mặc định | P1 | Vật nuôi, cấu hình | Hoàn thành |
| FR-VN13 | Cấu hình thông tin theo mô hình chăn nuôi | P1 | Vật nuôi, cấu hình | Hoàn thành |
| FR-VN14 | Tùy chỉnh trường thông tin | P1 | Vật nuôi, cấu hình | Hoàn thành |

## Ma trận phi chức năng

Giữ nguyên mã, nội dung, ưu tiên của bảng 2.14–2.19. Những chỉ tiêu hạ tầng và đo lường chỉ được xác nhận sau kiểm chứng.

| Mã | Yêu cầu | Ưu tiên | Tiêu chí nguồn | Trạng thái |
|---|---|---|---|---|
| NFR-GD01 | Giao diện sử dụng tiếng Việt rõ ràng, thống nhất | P1 | Các chức năng chính, thông báo và hướng dẫn được trình bày bằng tiếng Việt; sử dụng thuật ngữ dễ hiểu. | Đã kiểm tra giao diện và thông báo local |
| NFR-GD02 | Tổ chức giao diện theo mục đích sử dụng | P1 | Các nhóm chức năng được sắp xếp rõ ràng; thông tin hiển thị phù hợp với vai trò và phạm vi truy cập. | Đã kiểm tra ba vai trò và phạm vi |
| NFR-GD03 | Thuận tiện khi sử dụng trên điện thoại | P1 | Các thao tác chính có thể thực hiện bằng cảm ứng; nút bấm, trường nhập liệu và văn bản đủ lớn để sử dụng thuận tiện. | Đã kiểm tra Edge giả lập 360–1440 px; cần thiết bị thật |
| NFR-GD04 | Đơn giản hóa thao tác nhập liệu | P1 | Biểu mẫu có nhãn rõ ràng, giá trị mặc định phù hợp và hạn chế yêu cầu nhập lại thông tin đã có. | Đã kiểm tra biểu mẫu, chọn đối tượng và giá trị mặc định |
| NFR-GD05 | Hiển thị thông báo và hướng dẫn xử lý lỗi | P1 | Khi nhập thiếu hoặc sai dữ liệu, hệ thống chỉ rõ trường cần sửa, nguyên nhân và cách khắc phục. | Đạt kiểm thử form/validation local |
| NFR-GD06 | Thống nhất cách trình bày thông tin | P1 | Ngày tháng, đơn vị đo, tiền tệ và trạng thái được hiển thị nhất quán trong toàn bộ hệ thống. | Đã rà soát ngày, đơn vị, tiền và trạng thái |
| NFR-GD07 | Bảo đảm khả năng học và sử dụng | P1 | Mục tiêu tối thiểu 80% người dùng thử nghiệm hoàn thành các tác vụ cơ bản sau một buổi hướng dẫn ngắn. | Chưa khảo sát 80% người dùng |
| NFR-HN01 | Tốc độ tải các trang chức năng chính | P1 | Trong điều kiện mạng ổn định, mục tiêu ít nhất 95% lượt mở các trang chính hoàn thành trong 3 giây. | Đạt smoke GET local: P95 1,652 giây; chưa chứng nhận production |
| NFR-HN02 | Tốc độ xử lý thao tác nhập liệu | P1 | Ít nhất 95% thao tác tạo, cập nhật hoặc lưu dữ liệu thông thường nhận được kết quả trong 2 giây. | Chưa đo P95 thao tác ghi đồng thời |
| NFR-HN03 | Tốc độ tạo báo cáo | P1 | Các báo cáo tổng hợp thông thường theo tháng hoặc năm được xử lý trong tối đa 10 giây với bộ dữ liệu kiểm thử quy định. | Báo cáo chạy local; chưa đo với dữ liệu quy mô mục tiêu |
| NFR-HN04 | Khả năng xử lý nhiều người dùng đồng thời | P1 | Mục tiêu hỗ trợ tối thiểu 30 người dùng đồng thời thực hiện các thao tác thông thường mà vẫn đáp ứng giới hạn thời gian phản hồi. | Đã thử 30 luồng GET; chưa thử 30 người đọc/ghi hỗn hợp |
| NFR-HN05 | Xử lý dữ liệu có quy mô lớn | P1 | Hỗ trợ quản lý đàn có số lượng lớn thông qua dữ liệu nhóm; sử dụng phân trang và lọc khi hiển thị danh sách. | Có số lượng nhóm, lọc và phân trang; chưa thử dữ liệu lớn |
| NFR-HN06 | Phản hồi trạng thái khi xử lý | P1 | Các thao tác mất thời gian cần có thông báo đang xử lý, hoàn thành hoặc thất bại để người dùng nhận biết kết quả. | Đã kiểm tra trạng thái gửi, thành công và lỗi |
| NFR-BM01 | Bảo vệ thông tin xác thực | P1 | Mật khẩu được lưu bằng thuật toán băm mật khẩu an toàn kèm muối; không lưu mật khẩu dạng văn bản thuần. | Đã kiểm tra Django password hashing và đăng nhập |
| NFR-BM02 | Bảo mật dữ liệu truyền tải | P1 | Các kết nối đăng nhập và trao đổi dữ liệu được thực hiện qua HTTPS với cấu hình TLS phù hợp. | Đã cấu hình production; chưa triển khai TLS thực |
| NFR-BM03 | Kiểm soát truy cập theo vai trò và phạm vi | P1 | Mọi thao tác đọc, ghi, sửa hoặc xuất dữ liệu phải được kiểm tra quyền ở phía máy chủ. | Đạt kiểm thử quyền backend |
| NFR-BM04 | Cô lập dữ liệu giữa các trang trại | P1 | Tài khoản không được truy cập dữ liệu của trang trại khác khi chưa được cấp quyền hợp lệ, kể cả khi thay đổi mã định danh trong yêu cầu gửi đến máy chủ. | Đạt kiểm thử ID/khóa ngoại khác trang trại |
| NFR-BM05 | Bảo vệ phiên đăng nhập | P1 | Quản lý phiên đăng nhập an toàn; phiên hết hạn sau thời gian không hoạt động phù hợp, đề xuất 30 phút với các tài khoản có quyền quản lý. | Có cookie an toàn và hết hạn sau 25–30 phút không hoạt động |
| NFR-BM06 | Phòng chống các hình thức tấn công phổ biến | P1 | Kiểm tra dữ liệu đầu vào và áp dụng biện pháp phòng chống truy vấn SQL độc hại, XSS, CSRF và truy cập trái phép. | Đã kiểm tra CSRF, validation, ORM, escape và quyền; chưa pentest |
| NFR-BM07 | Ghi nhận hoạt động quan trọng | P1 | Lưu thông tin người thực hiện, thời gian và nội dung thay đổi đối với các nghiệp vụ cần kiểm soát. | Đạt kiểm thử audit nghiệp vụ và điều chỉnh |
| NFR-BM08 | Bảo vệ dữ liệu nhạy cảm | P1 | Thông tin nhân sự, tài chính và dữ liệu kinh doanh chỉ được hiển thị hoặc xuất theo quyền được cấp. | Đạt kiểm thử chặn nhân sự/tài chính/xuất ngoài quyền |
| NFR-BM09 | Tăng cường xác thực tài khoản | P2 | Nghiên cứu bổ sung xác thực hai yếu tố đối với tài khoản chủ trang trại và các tài khoản có quyền cao. | Chưa làm 2FA (P2) |
| NFR-CX01 | Bảo đảm tính hợp lệ của dữ liệu | P1 | Kiểm tra kiểu dữ liệu, giá trị bắt buộc, phạm vi hợp lệ và các ràng buộc nghiệp vụ trước khi lưu. | Đạt kiểm thử model, form và service |
| NFR-CX02 | Bảo đảm tính nhất quán số lượng vật nuôi | P1 | Các giao dịch nhập, xuất, hao hụt và chuyển khu phải được tính toán thống nhất; không phát sinh số lượng âm trong nghiệp vụ thông thường. | Đạt kiểm thử số đàn, cá thể, chuyển khu và đảo phiếu |
| NFR-CX03 | Bảo đảm tính chính xác của tồn kho | P1 | Tồn kho được xác định từ các giao dịch hợp lệ; không để cùng một nghiệp vụ sử dụng vật tư làm giảm tồn kho nhiều lần. | Đạt kiểm thử tồn kho và tiêu thụ không trừ hai lần |
| NFR-CX04 | Bảo đảm tính toàn vẹn khi cập nhật dữ liệu | P1 | Các nghiệp vụ liên quan đến nhiều bản ghi phải được xử lý theo cơ chế giao dịch nhất quán; nếu một bước quan trọng thất bại, dữ liệu không được lưu ở trạng thái không hợp lệ. | Đạt kiểm thử rollback giao dịch local |
| NFR-CX05 | Hạn chế xung đột và trùng lặp dữ liệu | P1 | Có cơ chế kiểm soát khi nhiều người cùng cập nhật dữ liệu hoặc người dùng gửi lại một giao dịch đã thực hiện. | Đạt kiểm thử gửi/duyệt lặp; chưa thử cạnh tranh PostgreSQL |
| NFR-CX06 | Phân biệt dữ liệu chưa xác nhận và dữ liệu chính thức | P1 | Các báo cáo và chỉ tiêu tổng hợp phải sử dụng đúng trạng thái dữ liệu theo quy tắc nghiệp vụ. | Đạt kiểm thử trạng thái và báo cáo theo kỳ |
| NFR-CX07 | Bảo toàn dữ liệu và lịch sử thay đổi | P1 | Không cho phép việc chỉnh sửa biểu mẫu hoặc hủy giao dịch làm mất các dữ liệu lịch sử cần lưu trữ. | Đạt kiểm thử giữ dữ liệu trường ẩn và lịch sử phiếu |
| NFR-CX08 | Bảo đảm khả năng vận hành ổn định | P2 | Đề xuất mục tiêu mức sẵn sàng từ 99% theo tháng, không bao gồm thời gian bảo trì đã được thông báo; cần kiểm chứng với hạ tầng triển khai. | Chưa đo khả dụng theo tháng (P2) |
| NFR-MR01 | Tương thích với các trình duyệt phổ biến | P1 | Các chức năng chính hoạt động trên các phiên bản được hỗ trợ của Chrome, Edge, Firefox và Safari. | Đã thử Edge/Chromium; chưa Firefox/Safari |
| NFR-MR02 | Tương thích với nhiều kích thước màn hình | P1 | Giao diện thích ứng với máy tính và điện thoại; hỗ trợ màn hình có chiều rộng từ khoảng 360 px trở lên. | Đạt 5 kích thước: 360, 390, 768, 1024, 1440 px |
| NFR-MR03 | Không phụ thuộc vào hệ điều hành | P1 | Có thể truy cập bằng trình duyệt tương thích trên Windows, Android, iOS và các nền tảng thông dụng. | Đã thử Windows; chưa thiết bị Android/iOS |
| NFR-MR04 | Hỗ trợ mở rộng số lượng trang trại và người dùng | P1 | Cấu trúc hệ thống cho phép bổ sung trang trại, khu nuôi và tài khoản mà không làm thay đổi mô hình nghiệp vụ cốt lõi. | Có mô hình nhiều cơ sở/thành viên; đã kiểm tra cô lập |
| NFR-MR05 | Hỗ trợ mở rộng loại vật nuôi và biểu mẫu | P1 | Có thể bổ sung loài, giống, chỉ tiêu theo dõi và trường thông tin tùy chỉnh mà không cần sửa mã nguồn đối với các thao tác cấu hình đã được hỗ trợ. | Đạt kiểm thử loài/giống và trường tùy chỉnh |
| NFR-MR06 | Thuận tiện trong bảo trì và phát triển | P1 | Các nhóm chức năng được tổ chức thành những thành phần có trách nhiệm rõ ràng, hạn chế sự phụ thuộc không cần thiết. | Đã tách model, quyền, nghiệp vụ, form, view, báo cáo và tests |
| NFR-MR07 | Khả năng tích hợp và phát triển trong tương lai | P3 | Có định hướng hỗ trợ kết nối với các dịch vụ hoặc thiết bị bên ngoài thông qua giao diện tích hợp phù hợp khi cần. | Chưa có API tích hợp bên ngoài (P3) |
| NFR-LT01 | Lưu trữ dữ liệu có cấu trúc | P1 | Dữ liệu được tổ chức có quan hệ rõ ràng, hỗ trợ tìm kiếm và truy xuất theo trang trại, khu nuôi, đối tượng và thời gian. | Đạt kiểm thử quan hệ, lọc và truy xuất |
| NFR-LT02 | Lưu trữ lịch sử sản xuất | P1 | Duy trì hồ sơ các chu kỳ sản xuất đã kết thúc và lịch sử nghiệp vụ; đối với hồ sơ chăn nuôi thuộc phạm vi áp dụng, bảo đảm thời hạn lưu giữ tối thiểu theo quy định. | Lưu chu kỳ và lịch sử, không xóa phiếu duyệt; thời hạn vận hành cần chính sách riêng |
| NFR-LT03 | Sao lưu dữ liệu định kỳ | P1 | Đề xuất thực hiện sao lưu tự động ít nhất một lần mỗi ngày và theo dõi kết quả thực hiện sao lưu. | Có lệnh sao lưu; chưa cài lịch tự động hằng ngày |
| NFR-LT04 | Bảo vệ bản sao lưu | P1 | Bản sao lưu được lưu tại vị trí hoặc dịch vụ lưu trữ độc lập phù hợp, có kiểm soát truy cập và bảo vệ thông tin. | Chưa cấu hình lưu ngoài máy và mã hóa archive |
| NFR-LT05 | Giới hạn mất dữ liệu khi xảy ra sự cố | P1 | Đề xuất mục tiêu RPO không quá 24 giờ trong giai đoạn đầu, dựa trên phương án sao lưu được triển khai. | Chưa đo RPO trên hạ tầng vận hành |
| NFR-LT06 | Khả năng khôi phục hệ thống | P1 | Đề xuất mục tiêu RTO không quá 8 giờ đối với các sự cố thuộc phạm vi phương án khôi phục đã thiết kế. | Khôi phục bản sao local đạt; chưa đo RTO toàn hệ thống |
| NFR-LT07 | Kiểm tra khả năng phục hồi dữ liệu | P1 | Thực hiện thử nghiệm khôi phục định kỳ, đề xuất tối thiểu mỗi quý một lần, để kiểm tra tính đầy đủ và nhất quán của dữ liệu. | Đã diễn tập local 24/11/2026; chưa lập lịch mỗi quý |
| NFR-LT08 | Khả năng xuất và lưu giữ dữ liệu | P1 | Dữ liệu xuất phải đầy đủ trong phạm vi lựa chọn, có định dạng phù hợp và không làm thay đổi dữ liệu gốc. | Đạt xuất CSV UTF-8 theo phạm vi/lọc, có chống công thức |


## Bằng chứng và phần còn lại

| Nhóm FR P1 | Mã nguồn chính | Bằng chứng |
|---|---|---|
| TK01–04, TK06–10 | [Tài khoản và giao diện](../farm/views.py), [quyền](../farm/permissions.py) | [HTTP](../farm/tests/test_http.py), [phân quyền](../farm/tests/test_permissions.py) |
| VN01–05, VN07–14 | [Model](../farm/models.py), [nghiệp vụ](../farm/services.py), [form](../farm/forms.py) | [Model](../farm/tests/test_models.py), [nghiệp vụ](../farm/tests/test_services.py), [HTTP](../farm/tests/test_http.py) |
| CS01–02, CS09; KO01, KO03–07, KO09 | [Nghiệp vụ và tiêu thụ](../farm/services.py) | Kiểm thử lượng cấp phát, thực dùng, tồn kho, kiểm kê và điều chỉnh trong [services](../farm/tests/test_services.py) |
| NS01–02, NS07 | [Form nhân sự/sự cố](../farm/forms.py), [view ảnh có quyền](../farm/views.py) | [HTTP](../farm/tests/test_http.py), ảnh upload được chuyển JPEG và chặn truy cập ngoài khu |
| TC01–05, TC08–10 | [Nghiệp vụ tài chính](../farm/services.py), [báo cáo](../farm/views.py) | [Services](../farm/tests/test_services.py): nguồn giao dịch, chống ghi tiền trùng, giá vốn và đảo phiếu |
| BC01–05, BC07, BC09 | [Báo cáo kỳ](../farm/reporting.py), [dashboard/export](../farm/views.py) | [Báo cáo](../farm/tests/test_reporting.py), [HTTP](../farm/tests/test_http.py), [trình duyệt](./browser-results.json) |

TK05 (P2) đã có tạo/chuyển cơ sở và vai trò riêng theo cơ sở; chưa có dashboard hợp nhất nhiều cơ sở. CS10 (P3) có trường tùy chỉnh cho nhật ký cơ bản; chưa có bộ biểu mẫu chuyên sâu theo từng quy trình thú y/sinh sản/môi trường. Các FR P2/P3 khác còn “Chưa làm”; trường ghi chú và tên đối tác trên phiếu không được coi là thay thế module chuyên sâu.

Ngày bắt đầu lứa và số lượng ban đầu được giữ cố định sau khi tạo để bảo toàn báo cáo lịch sử. Khi lọc kỳ bao gồm ngày bắt đầu, số lượng ban đầu nằm ở cột “Nhập / ban đầu”; kỳ trước đó chưa có số lượng của lứa. Giao dịch không được ghi trước ngày bắt đầu đàn nguồn/đích. Ngày điều chỉnh không trước giao dịch gốc.

Logo WebP và slogan “Farm360 – Trọn trang trại, gọn trong tay.” do người dùng cung cấp ngày 24/11/2026, thay cho nhận diện ban đầu. Xem [thiết kế](./design.md).